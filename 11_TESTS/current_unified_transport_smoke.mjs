/** F09: active v4 transport and native run binding, NOT retired page classes.
 * Simulated native scopes only; no Gateway/model calls, no writes or execution.
 */
import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import {join} from "node:path";
import {fileURLToPath,pathToFileURL} from "node:url";
import {realpathSync} from "node:fs";
const root=realpathSync(process.env.SAFEAUTONOMY_V4_ROOT??
  fileURLToPath(new URL("../",import.meta.url)));
const dist=join(root,"10_RUNTIME/typescript/dist");
const {UnifiedVerifiedNextCall}=await import(
  pathToFileURL(join(dist,"verified-next-call.js")).href);
const {NativeContextPageRuns}=await import(
  pathToFileURL(join(dist,"context-pages.js")).href);
const digest=text=>createHash("sha256").update(text).digest("hex");

// NativeContextPageRuns is ACTIVE in index.ts; the legacy VerifiedContextPages is not.
const runs=new NativeContextPageRuns();
const run={workspaceDir:root,sessionKey:"agent:main:dashboard:f09",
  sessionId:"f09-session",runId:"f09-original"};
assert.equal(runs.scope(run).runId,undefined);
runs.begin(run);
assert.equal(runs.scope(run).runId,run.runId);
assert.equal(runs.scope({...run,sessionKey:"other"}).runId,undefined);
assert.equal(runs.scope({...run,sessionId:"other"}).runId,undefined);
assert.equal(runs.scope({...run,workspaceDir:"other"}).runId,undefined);
const newRun={...run,runId:"f09-other"};
runs.begin(newRun);
runs.end(run); // stale agent_end must not revoke new native run identity
assert.equal(runs.scope(newRun).runId,newRun.runId);
runs.end(newRun);
assert.equal(runs.scope(newRun).runId,undefined);
runs.begin(run);

const transport=new UnifiedVerifiedNextCall();
const scope=runs.scope(run);
const text="🚑 Каноническая проверка.\n".repeat(3900);
const packet={mode:"emergency",selector:"emergency_safety_decision",
 text,sourceRevisionSha256:digest("all registered owner files"),
 policySha256:digest("READ_PATH_POLICY")};
const extraction=page=>{
  assert.ok(Buffer.byteLength(page.text,"utf8")<=31600);
  assert.equal(page.text.includes("host_execution_authority=false"),true);
  const match=page.text.match(/\nBEGIN CANONICAL CONTENT PAGE\n([\s\S]*)\nEND CANONICAL CONTENT PAGE$/);
  assert.ok(match);
  assert.equal(digest(match[1]),page.pageSha256);
  return match[1];
};
let result=transport.begin(scope,packet);
assert.equal(result.kind,"page");
assert.ok(result.page.total>=3);
let reassembled="",count=0,firstCursor;
while(result.kind==="page" || result.kind==="single"){
  const page=result.page;
  reassembled+=extraction(page);
  assert.equal(page.packetSha256,digest(text));
  count++;
  if(page.canonicalDeliveryComplete)break;
  const cursor=page.nextCall;
  assert.equal(typeof cursor,"string");
  if(!firstCursor)firstCursor=cursor;
  const cross=transport.next({...scope,runId:"other-run"},cursor,packet);
  assert.equal(cross.kind,"denied");
  assert.equal(cross.reason,"next_call_no_active_native_packet");
  result=transport.next(scope,cursor,packet);
  assert.equal(result.kind,"page");
  assert.ok(count<20);
}
assert.equal(reassembled,text);
assert.equal(result.page.canonicalDeliveryComplete,true);
assert.equal(result.page.nextCall,undefined);
assert.equal(transport.next(scope,firstCursor,packet).reason,
 "next_call_no_active_native_packet");

function began(){const r=transport.begin(scope,packet);assert.equal(r.kind,"page");return r;}
{
 const start=began();
 assert.equal(transport.next(scope,"invalid-cursor",packet).reason,
  "next_call_cursor_mismatch_or_replay");
 assert.equal(transport.next(scope,start.page.nextCall,packet).reason,
  "next_call_no_active_native_packet");
}
{
 const start=began();
 assert.equal(transport.next(scope,start.page.nextCall,
  {...packet,sourceRevisionSha256:digest("changed owner")}).reason,
  "next_call_source_or_owner_revision_changed");
}
{
 const start=began();
 assert.equal(transport.next(scope,start.page.nextCall,
  {...packet,policySha256:digest("changed policy")}).reason,
  "next_call_source_or_owner_revision_changed");
}
{
 const start=began();
 assert.equal(transport.next(scope,start.page.nextCall,
  {...packet,text:text+"extra"}).reason,"next_call_source_or_owner_revision_changed");
}
assert.equal(transport.begin({...scope,runId:""},packet).reason,
 "next_call_native_identity_unavailable");
assert.equal(transport.begin(scope,{...packet,sourceRevisionSha256:"fake"}).reason,
 "next_call_source_revision_unverified");

console.log("CURRENT_UNIFIED_TRANSPORT PASS: live NEXT_CALL verified pagination, replay/cross-run/owner-policy drift denied; native run fence current and stale lifecycle isolated");
