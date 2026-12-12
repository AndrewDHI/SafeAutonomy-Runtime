/** Operator-only deterministic integrity receipt for all locally built TS files.
 * Never called from model tools. Parse-only syntax tests do NOT execute compiled JS.
 */
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import {lstatSync,readFileSync,readdirSync,writeFileSync,renameSync,unlinkSync} from "node:fs";
import {dirname,join,resolve} from "node:path";
import {fileURLToPath} from "node:url";
const root=resolve(dirname(fileURLToPath(import.meta.url)),"..");
const sourceDir=join(root,"src"),distDir=join(root,"dist");
const digest=p=>createHash("sha256").update(readFileSync(p)).digest("hex");
const regular=p=>{const s=lstatSync(p);if(!s.isFile()||s.isSymbolicLink())
  throw Error("not_a_regular_file:"+p);return s;};
const sources=readdirSync(sourceDir).filter(n=>n.endsWith(".ts")).sort();
if(!sources.length||sources.some(n=>!/^[a-z0-9-]+\.ts$/.test(n)))
  throw Error("invalid_source_names");
const js=sources.map(n=>n.replace(/\.ts$/,".js")).sort();
const declarations=sources.map(n=>n.replace(/\.ts$/,".d.ts")).sort();
const expected=[...js,...declarations].sort();
if(JSON.stringify(readdirSync(distDir).sort())!==JSON.stringify(expected))
  throw Error("compiled_source_dist_fileset_mismatch");
const files={};
for(const name of sources){const p=join(sourceDir,name);regular(p);files["src/"+name]=digest(p);}
for(const name of expected){const p=join(distDir,name);regular(p);files["dist/"+name]=digest(p);}
for(const rel of ["package.json","package-lock.json","tsconfig.json",
                   "openclaw.plugin.json","scripts/write-build-integrity-manifest.mjs"]){
  const p=join(root,rel);regular(p);files[rel]=digest(p);
}
const entrypoints={
  "python/bin/safeautonomy-runtime-v3":join(root,"../python/bin/safeautonomy-runtime-v3"),
  "tests/11_TESTS/run.sh":join(root,"../../11_TESTS/run.sh"),
};
for(const [rel,p] of Object.entries(entrypoints)){
  if(!(regular(p).mode&0o111))throw Error("entrypoint_not_executable:"+rel);
  files[rel]=digest(p);
}
for(const name of js){
  const result=spawnSync(process.execPath,["--check",join(distDir,name)],{
    timeout:20000,encoding:"utf8",maxBuffer:16384,
    env:{PATH:"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",NODE_OPTIONS:""},
  });
  if(result.status!==0||result.error)
    throw Error("syntax_invalid:"+name+":exit="+result.status+":signal="+result.signal+":"+String(result.error?.message??result.stderr??"").slice(0,240));
}
const manifest={
  schema:"safeautonomy-typescript-dist-integrity-v1",
  generated_by:"scripts/write-build-integrity-manifest.mjs",
  counts:{sources:sources.length,compiled_js:js.length,declarations:declarations.length},
  syntax:{method:"node --check",validated_js_count:js.length,status:"pass"},
  executable_entrypoints:Object.fromEntries(Object.keys(entrypoints).map(k=>[k,true])),
  files:Object.fromEntries(Object.entries(files).sort(([a],[b])=>a.localeCompare(b,"en"))),
};
const path=join(root,"build-integrity.json"),tmp=join(root,".build-integrity.pending-"+process.pid);
try{writeFileSync(tmp,JSON.stringify(manifest,null,2)+"\n",{flag:"wx",mode:0o600});
  renameSync(tmp,path);
}catch(e){try{unlinkSync(tmp);}catch{}throw e;}
console.log(JSON.stringify({status:"pass",source_count:sources.length,
  compiled_js:js.length,declarations:declarations.length,
  verified_files:Object.keys(files).length,syntax:"parse_only_pass"}));
