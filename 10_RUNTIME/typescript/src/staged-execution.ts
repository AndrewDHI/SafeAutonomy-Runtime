/** Host-owned staging for bounded, approval-gated file mutations.
 * A preview is NOT an authorization to commit, nor a second agent.
 * No staged output is copied back to live file targets by this module.
 */
import { createHash } from "node:crypto";
import { constants } from "node:fs";
import { chmod, lstat, mkdir, mkdtemp, open, readFile, realpath, rm } from "node:fs/promises";
import { dirname, isAbsolute, join, normalize, relative, sep } from "node:path";
import type { ExecutionPlan } from "./bounded-execute.js";
import type { EffectCheck } from "./effect-reconciliation.js";

const hash=(content:Buffer)=>createHash("sha256").update(content).digest("hex");
const MAX_FILE_BYTES=64*1024*1024;
const stagePrefix=".safeautonomy-stage-";
const inside=(cwd:string,path:string)=>
  isAbsolute(path)&&normalize(path)===path&&path.startsWith(cwd+sep)&&
  !relative(cwd,path).split(sep).includes("..");

export function stagedLayoutDenial(plan:ExecutionPlan):string|undefined{
  if(plan.riskClass!=="bounded_file_mutation")return undefined;
  const paths=[...plan.readFiles,...plan.writeFiles,
    ...(plan.scriptPath?[plan.scriptPath]:[])];
  if(!paths.length||!paths.every(p=>inside(plan.cwd,p)))return "execution_staging_layout_unavailable";
  // Absolute argv values must denote operator-declared files. The sandbox
  // remains deny-default if source code itself hardcodes an ambient path.
  const known=new Set(paths);
  if(plan.argv.some(a=>(a.startsWith("/")&&!known.has(a))||
    a.split("/").includes("..")))return "execution_staging_argument_unavailable";
  return undefined;
}

function stageChecks(checks:readonly EffectCheck[]|undefined,
  map:(path:string)=>string):EffectCheck[]|undefined{
  return checks?.map(check=>{
    if(check.kind==="required_file_changed")
      return {...check,file:map(check.file)};
    if(check.kind==="ndjson_count_matches_json")
      return {...check,dataFile:map(check.dataFile),reportFile:map(check.reportFile)};
    return {...check,reportFile:map(check.reportFile),
      trackedFiles:check.trackedFiles.map(map)};
  });
}

async function protectedBytes(path:string):Promise<Buffer>{
  const before=await lstat(path);
  if(!before.isFile()||before.isSymbolicLink()||before.nlink!==1||
    before.size>MAX_FILE_BYTES||await realpath(path)!==path)
    throw Error("staging_source_not_regular");
  const bytes=await readFile(path);
  const after=await lstat(path);
  if(bytes.length!==before.size||before.dev!==after.dev||
    before.ino!==after.ino||before.size!==after.size||
    before.mtimeMs!==after.mtimeMs||before.ctimeMs!==after.ctimeMs)
    throw Error("staging_source_changed");
  return bytes;
}

export type PreparedStage={stageRoot:string;plan:ExecutionPlan;
  initialSha256:Map<string,string>;cleanup:()=>Promise<void>};
/** Preparation copies only explicitly registered existing files, maintaining
 * relative paths needed by the pinned interpreter script.
 * Call ONLY after a genuine native one-use HEC for this operation.
 */
export async function prepareBoundedStage(plan:ExecutionPlan):Promise<PreparedStage>{
  const denied=stagedLayoutDenial(plan);
  if(denied)throw Error(denied);
  // Create stage beside, never inside, the live operation directory.
  const stageRoot=await mkdtemp(join(dirname(plan.cwd),stagePrefix));
  await chmod(stageRoot,0o700);
  const cleanup=async()=>{await rm(stageRoot,{recursive:true,force:true});};
  try {
    const map=(path:string)=>{
      if(!inside(plan.cwd,path))throw Error("staging_path_outside_cwd");
      return join(stageRoot,relative(plan.cwd,path));
    };
    const originals=[...new Set([...plan.readFiles,...plan.writeFiles])];
    const initialSha256=new Map<string,string>();
    for(const from of originals){
      const bytes=await protectedBytes(from);
      initialSha256.set(from,hash(bytes));
      const to=map(from);
      await mkdir(dirname(to),{recursive:true,mode:0o700});
      const handle=await open(to,constants.O_WRONLY|constants.O_CREAT|
        constants.O_EXCL|constants.O_NOFOLLOW,0o600);
      try{await handle.writeFile(bytes);await handle.sync();}
      finally{await handle.close();}
      const actual=await protectedBytes(to);
      if(hash(actual)!==hash(bytes))throw Error("staging_copy_integrity_mismatch");
    }
    // A copy must not conceal a source change after the initial observation.
    for(const from of originals)
      if(hash(await protectedBytes(from))!==initialSha256.get(from))
        throw Error("staging_source_race");
    const staged:ExecutionPlan={
      ...plan,cwd:stageRoot,
      scriptPath:plan.scriptPath?map(plan.scriptPath):undefined,
      argv:plan.argv.map(x=>isAbsolute(x)?map(x):x),
      readFiles:plan.readFiles.map(map),
      writeFiles:plan.writeFiles.map(map),
      postconditions:stageChecks(plan.postconditions,map),
    };
    if(plan.scriptPath&&hash(await protectedBytes(staged.scriptPath!))!==plan.scriptSha256)
      throw Error("staging_pinned_source_mismatch");
    return {stageRoot,plan:staged,initialSha256,cleanup};
  }catch(error){await cleanup();throw error;}
}

/** Confirm no live write target changed during staging. This is evidence of
 * unchanged live data, NOT permission to commit a group of files.
 */
export async function originalTargetsUnchanged(stage:PreparedStage,
  original:ExecutionPlan):Promise<boolean>{
  try {
    for(const path of original.writeFiles){
      const digest=stage.initialSha256.get(path);
      if(!digest||hash(await protectedBytes(path))!==digest)return false;
    }
    return true;
  }catch{return false;}
}
