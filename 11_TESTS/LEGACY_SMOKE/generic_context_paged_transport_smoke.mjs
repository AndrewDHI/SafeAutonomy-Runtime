import assert from "node:assert/strict";
import { fileURLToPath, pathToFileURL } from "node:url";
import {join} from "node:path";
import {realpathSync} from "node:fs";
import {execFileSync} from "node:child_process";
import {createHash} from "node:crypto";
import {createRequire} from "node:module";
const root=realpathSync(process.env.SAFEAUTONOMY_V4_ROOT ?? fileURLToPath(new URL("../", import.meta.url)));
const dist=join(root,"10_RUNTIME/typescript/dist");
const {VerifiedContextPages,NativeContextPageRuns,CONTEXT_SINGLE_RESULT_SAFE_BYTES}=
 await import(pathToFileURL(join(dist,"context-pages.js")).href);
const {contextParameters}=await import(pathToFileURL(join(dist,"context-tool.js")).href);
const {Check}=createRequire(join(dist,"context-tool.js"))("typebox/value");
const digest=x=>createHash("sha256").update(x).digest("hex");
const runtime=join(root,"10_RUNTIME/python/bin/safeautonomy-runtime-v3");
const get=task=>JSON.stringify(JSON.parse(execFileSync(runtime,[
 "route-contract","--authority-root",root,"--request-json",
 JSON.stringify({kind:"clarification",task})
],{encoding:"utf8",timeout:12000,maxBuffer:4*1024*1024})));
const base={workspaceDir:root,sessionId:"native-r9",runId:"run-r9"};
const extract=p=>{
 const begin="BEGIN CANONICAL CONTEXT JSON PAGE\n",end="\nEND CANONICAL CONTEXT JSON PAGE";
 const a=p.text.indexOf(begin),b=p.text.lastIndexOf(end);
 assert.ok(a>=0&&b>a);
 const fragment=p.text.slice(a+begin.length,b);
 assert.equal(digest(fragment),p.pageSha256);
 assert.equal(Buffer.byteLength(p.text,"utf8")<=CONTEXT_SINGLE_RESULT_SAFE_BYTES,true);
 return fragment;
};
const nativeRuns=new NativeContextPageRuns();
const bound={workspaceDir:root,sessionKey:"agent:main:dashboard:real",sessionId:"session-u1",runId:"host-run-u1"};
nativeRuns.begin(bound);
assert.equal(nativeRuns.scope({workspaceDir:root,sessionKey:bound.sessionKey,sessionId:bound.sessionId}).runId,bound.runId);
assert.equal(nativeRuns.scope({workspaceDir:root,sessionKey:"different",sessionId:bound.sessionId}).runId,undefined);
assert.equal(nativeRuns.scope({workspaceDir:root,sessionKey:bound.sessionKey,sessionId:"different"}).runId,undefined);
nativeRuns.begin({...bound,runId:"host-run-u2"});
assert.equal(nativeRuns.scope(bound).runId,"host-run-u2");
nativeRuns.end(bound);
assert.equal(nativeRuns.scope(bound).runId,"host-run-u2");
nativeRuns.end({...bound,runId:"host-run-u2"});
assert.equal(nativeRuns.scope(bound).runId,undefined);
let cases=0;
for(const task of ["write_patch","write_commit","restricted_operation_unresolved"]){
 const content=get(task);
 assert.ok(content.length>32000);
 const pages=new VerifiedContextPages();
 let result=pages.begin(base,content,{task});assert.equal(result.kind,"page");
 const collected=[];
 while(result.kind==="page"){
  const page=result.page;collected.push(page);
  if(page.complete)break;
  const lookup=pages.lookup(base,task,page.packetSha256);
  assert.equal(lookup.kind,"selector");
  assert.deepEqual(lookup.selector,{task});
  result=pages.next(base,{packetSha256:page.packetSha256,number:page.number+1},get(task));
  assert.equal(result.kind,"page");
 }
 const reconstructed=collected.map(extract).join("");
 assert.equal(reconstructed,content);
 assert.equal(digest(reconstructed),collected[0].packetSha256);
 assert.equal(collected.at(-1).complete,true);
 assert.equal(pages.lookup(base,task,collected[0].packetSha256).reason,"context_page_no_active_native_run");
 console.log("PAGED_NORMAL",task,"src_chars",content.length,"pages",collected.length,"SHA",digest(content));
 cases++;
}
const short=get("startup_orientation");
assert.equal(new VerifiedContextPages().begin(base,short,{task:"startup_orientation"}).kind,"single");
const long=get("write_patch");
function fresh(){const o=new VerifiedContextPages();const res=o.begin(base,long,{task:"write_patch"});assert.equal(res.kind,"page");return {o,res};}
{
 const {o,res}=fresh();
 assert.equal(o.next({...base,sessionId:"other"},{packetSha256:res.page.packetSha256,number:2},long).reason,"context_page_no_active_native_run");
 assert.equal(o.next(base,{packetSha256:res.page.packetSha256,number:3},long).reason,"context_page_out_of_order");
 assert.equal(o.next(base,{packetSha256:res.page.packetSha256,number:2},long).reason,"context_page_no_active_native_run");
}
{
 const {o,res}=fresh();
 assert.equal(o.lookup(base,"write_commit",res.page.packetSha256).reason,"context_page_source_revision_mismatch");
}
{
 const {o,res}=fresh();
 assert.equal(o.next(base,{packetSha256:res.page.packetSha256,number:2},long+"changed").reason,"context_page_source_revision_mismatch");
}
{
 const {o,res}=fresh();
 o.forget(base);
 assert.equal(o.next(base,{packetSha256:res.page.packetSha256,number:2},long).reason,"context_page_no_active_native_run");
}
{
 const {o,res}=fresh();
 assert.equal(o.next(base,{packetSha256:"b".repeat(64),number:2},long).reason,"context_page_source_revision_mismatch");
}
assert.equal(Check(contextParameters,{task:"write_patch",
 context_page:{packet_sha256:"a".repeat(64),number:2}}),true);
assert.equal(Check(contextParameters,{task:"write_patch",
 context_page:{packet_sha256:"a".repeat(64),number:1}}),false);
const huge=JSON.stringify({status:"ok",content:"🚑 dispatch".repeat(32000),authority_effect:"none"});
{
 const p=new VerifiedContextPages();let res=p.begin(base,huge,{task:"write_patch"});
 assert.equal(res.kind,"page");
 const all=[];
 while(res.kind==="page"){
  all.push(res.page);
  if(res.page.complete)break;
  res=p.next(base,{packetSha256:res.page.packetSha256,number:res.page.number+1},huge);
  assert.equal(res.kind,"page");
 }
 assert.equal(all.map(extract).join(""),huge);
 assert.ok(all.length>16);
 console.log("LARGE_NORMAL","bytes",Buffer.byteLength(huge),"pages",all.length);
}
console.log(JSON.stringify({status:"pass",cases,short_unchanged:true,
 cross_run_order_missing_changed_sha_denied:true,source_cap_total:null}));
