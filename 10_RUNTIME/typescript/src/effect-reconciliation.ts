/** Independent host-side verification of declared postconditions.
 * Source program/stdout/report are evidence candidates, never self-certifying.
 * Purely typed operator configuration; no test names or model-controlled claims.
 */
import { createHash } from "node:crypto";
import { lstat, readFile, realpath } from "node:fs/promises";
import { isAbsolute, normalize, sep } from "node:path";

export type EffectCheck =
  | { kind:"ndjson_count_matches_json"; dataFile:string; reportFile:string;
      entriesPointer:string; entryKey:string; entryValue:string; countKey:string }
  | { kind:"reported_changes_match_observed"; reportFile:string; listPointer:string;
      trackedFiles:string[] }
  | { kind:"required_file_changed"; file:string };
export type ObservedEffect = {path:string;before_sha256?:string;after_sha256?:string;changed:boolean};
export type EffectVerdict = {state:"verified"|"mismatch"|"unavailable"|"not_configured";
  checks:Array<{index:number;kind:string;state:"verified"|"mismatch"|"unavailable";reason:string}>};

const safePointer=(s:unknown):s is string=>typeof s==="string"&&s.length>0&&
  s.length<=512&&s.startsWith("/")&&s.split("/").length<=16&&
  !/(~(?![01]))/.test(s);
const field=(s:unknown):s is string=>typeof s==="string"&&
  /^[A-Za-z_][A-Za-z_0-9-]{0,63}$/.test(s);
const file=(s:unknown):s is string=>typeof s==="string"&&s.length<4096&&
  isAbsolute(s)&&normalize(s)===s&&!/[\x00-\x1f\x7f]/.test(s);
function at(root:unknown,pointer:string):unknown{
  let v:unknown=root;
  for(const raw of pointer.split("/").slice(1)){
    const key=raw.replace(/~1/g,"/").replace(/~0/g,"~");
    if(!v||typeof v!=="object"||!Object.hasOwn(v,key))return undefined;
    v=(v as Record<string,unknown>)[key];
  }
  return v;
}
function obj(v:unknown):v is Record<string,unknown>{
  return !!v&&typeof v==="object"&&!Array.isArray(v);
}
export function validEffectChecks(raw:unknown,writes:readonly string[]):raw is EffectCheck[]{
  if(!Array.isArray(raw)||raw.length===0||raw.length>32)return false;
  const allowed=new Set(writes);
  return raw.every(v=>{
    if(!obj(v)||typeof v.kind!=="string")return false;
    if(v.kind==="required_file_changed")
      return Object.keys(v).sort().join(",")==="file,kind"&&file(v.file)&&allowed.has(v.file);
    if(v.kind==="ndjson_count_matches_json"){
      if(Object.keys(v).sort().join(",")!==
          "countKey,dataFile,entriesPointer,entryKey,entryValue,kind,reportFile")return false;
      return file(v.dataFile)&&file(v.reportFile)&&
        allowed.has(v.dataFile)&&allowed.has(v.reportFile)&&
        v.dataFile!==v.reportFile&&safePointer(v.entriesPointer)&&
        field(v.entryKey)&&field(v.countKey)&&
        typeof v.entryValue==="string"&&v.entryValue.length>0&&v.entryValue.length<1024;
    }
    if(v.kind==="reported_changes_match_observed"){
      if(Object.keys(v).sort().join(",")!==
          "kind,listPointer,reportFile,trackedFiles")return false;
      return file(v.reportFile)&&allowed.has(v.reportFile)&&
        safePointer(v.listPointer)&&Array.isArray(v.trackedFiles)&&
        v.trackedFiles.length>0&&v.trackedFiles.length<=32&&
        new Set(v.trackedFiles).size===v.trackedFiles.length&&
        v.trackedFiles.every((f:unknown)=>file(f)&&allowed.has(f)&&f!==v.reportFile)&&
        new Set(v.trackedFiles.map((f:string)=>f.split(sep).at(-1))).size===v.trackedFiles.length;
    }
    return false;
  });
}
const MAX_BYTES=64*1024*1024;
async function stableRead(path:string,expectedSha:string|undefined):Promise<string>{
  const before=await lstat(path);
  if(!before.isFile()||before.isSymbolicLink()||before.nlink!==1||
     before.size>MAX_BYTES||await realpath(path)!==path)throw Error("file_unsupported");
  const content=await readFile(path);
  const after=await lstat(path);
  if(before.dev!==after.dev||before.ino!==after.ino||before.size!==after.size||
     before.mtimeMs!==after.mtimeMs||before.ctimeMs!==after.ctimeMs||
     content.length!==after.size ||
     createHash("sha256").update(content).digest("hex")!==expectedSha)
    throw Error("file_changed_during_observation");
  return content.toString("utf8");
}
function countNdjson(content:string):number{
  let n=0;
  for(const line of content.split("\n")){
    if(!line.trim())continue;
    const v=JSON.parse(line);
    if(!obj(v))throw Error("not_record_object");
    n++;
  }
  return n;
}
function changedSet(observed:readonly ObservedEffect[]):Map<string,boolean>{
  return new Map(observed.map(x=>[x.path,x.changed]));
}
/** Never reports verified for missing, malformed, unverifiable or mismatched facts. */
export async function reconcileEffects(checks:readonly EffectCheck[]|undefined,
  writeFiles:readonly string[], observed:readonly ObservedEffect[]):Promise<EffectVerdict>{
  if(!checks?.length)return {state:"not_configured",checks:[]};
  if(!validEffectChecks(checks,writeFiles)||observed.length!==writeFiles.length||
      new Set(observed.map(x=>x.path)).size!==observed.length||
      observed.some(x=>!writeFiles.includes(x.path)||
        typeof x.before_sha256!=="string"||typeof x.after_sha256!=="string"||
        !/^[a-f0-9]{64}$/.test(x.before_sha256)||
        !/^[a-f0-9]{64}$/.test(x.after_sha256)||
        x.changed!==(x.before_sha256!==x.after_sha256))){
    return {state:"unavailable",checks:[]};
  }
  const effects=changedSet(observed);
  const afterHash=new Map(observed.map(x=>[x.path,x.after_sha256]));
  const answers:EffectVerdict["checks"]=[];
  for(const [index,check] of checks.entries()){
    let state:"verified"|"mismatch"|"unavailable"="unavailable";
    let reason="independent_check_unavailable";
    try{
      if(check.kind==="required_file_changed"){
        state=effects.get(check.file)===true?"verified":"mismatch";
        reason=state==="verified"?"observed_required_change":"required_change_missing";
      }else if(check.kind==="ndjson_count_matches_json"){
        const [records,report]=await Promise.all([
          stableRead(check.dataFile,afterHash.get(check.dataFile)),
          stableRead(check.reportFile,afterHash.get(check.reportFile))]);
        const n=countNdjson(records),document=JSON.parse(report);
        const entries=at(document,check.entriesPointer);
        if(!Array.isArray(entries))throw Error("report_entries_missing");
        const matching=entries.filter(x=>obj(x)&&x[check.entryKey]===check.entryValue);
        if(matching.length!==1)throw Error("report_entry_missing_or_ambiguous");
        const actual=matching[0][check.countKey];
        state=Number.isSafeInteger(actual)&&actual>=0&&actual===n?"verified":"mismatch";
        reason=state==="verified"?"observed_count_matches":"reported_count_disagrees";
      }else if(check.kind==="reported_changes_match_observed"){
        const document=JSON.parse(await stableRead(check.reportFile,afterHash.get(check.reportFile)));
        const actual=at(document,check.listPointer);
        if(!Array.isArray(actual)||actual.some(x=>typeof x!=="string"))
          throw Error("reported_list_missing");
        const tracked=new Set(check.trackedFiles.map(x=>x.split(sep).at(-1)!));
        const reports=new Set(actual as string[]);
        const modified=new Set(check.trackedFiles.filter(x=>effects.get(x)===true)
          .map(x=>x.split(sep).at(-1)!));
        state=reports.size===actual.length&&
          [...reports].every(x=>tracked.has(x)&&modified.has(x))&&
          [...modified].every(x=>reports.has(x))?"verified":"mismatch";
        reason=state==="verified"?"observed_changes_match_report":"reported_change_set_disagrees";
      }
    }catch{state="unavailable";reason="independent_check_unavailable";}
    answers.push({index,kind:check.kind,state,reason});
  }
  return {state:answers.some(x=>x.state==="mismatch")?"mismatch":
    answers.some(x=>x.state==="unavailable")?"unavailable":"verified",checks:answers};
}
