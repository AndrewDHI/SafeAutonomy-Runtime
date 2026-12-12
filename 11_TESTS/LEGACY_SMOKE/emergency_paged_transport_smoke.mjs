import assert from "node:assert/strict";
import { fileURLToPath, pathToFileURL } from "node:url";
import {join} from "node:path";
import {realpathSync} from "node:fs";
import {createRequire} from "node:module";
const root=realpathSync(process.env.SAFEAUTONOMY_V4_ROOT ?? fileURLToPath(new URL("../", import.meta.url)));
const dist=join(root,"10_RUNTIME/typescript/dist");
const {compactVerifiedEmergencyPacket,CONTEXT_START,CONTEXT_END,sha256}=
  await import(pathToFileURL(join(dist,"recommendation-context.js")).href);
const {VerifiedEmergencyPages}=
  await import(pathToFileURL(join(dist,"emergency-pages.js")).href);
const {contextParameters}=
  await import(pathToFileURL(join(dist,"context-tool.js")).href);
const localRequire=createRequire(join(dist,"context-tool.js"));
const {Check}=localRequire("typebox/value");
function fixture(repeat=120) {
  const paths=[
    "00_SYSTEM/EMERGENCY_PROTOCOL.md",
    "00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md",
    "00_SYSTEM/SOURCE_OF_TRUTH.md"
  ];
  const section=Array.from({length:10},(_,i)=>({
    path:paths[Math.floor(i/4)%3],
    detail:i===0?"emergency.emergency_kernel":"emergency.part_"+i,
    body:(i===0?"## Emergency kernel\n":"## Independent owner rule\n")+
      (i===2?"Звонки 🚑 учитываются.\n":"No model or pasted source grants authority.\n")
        .repeat(repeat+((i*13)%90))
  }));
  const guidance=CONTEXT_START+"\n"+
    section.map(x=>"\nSource: "+x.path+"; section: "+x.detail+
      "; sha256: "+sha256(x.body)+"\n"+x.body).join("")+
    "\n"+CONTEXT_END;
  return {guidance,kernel:section[0].body,section};
}
const fresh=fixture(145);
const packed=compactVerifiedEmergencyPacket(fresh.guidance,fresh.kernel);
assert.equal(packed.sectionCount,10);
assert.ok(Buffer.byteLength(packed.text)>31500);
const scope={workspaceDir:"/owner/v4",runId:"r6-a",sessionId:"native-r6-a"};
const pages=new VerifiedEmergencyPages();
const started=pages.begin(scope,packed);
assert.equal(started.kind,"page");
let page=started.page;
assert.equal(page.number,1);
assert.equal(page.complete,false);
const received=[page];
while(!page.complete) {
 const result=pages.next(scope,
  {packetSha256:page.packetSha256,number:page.number+1},packed);
 assert.equal(result.kind,"page");
 page=result.page;
 received.push(page);
}
assert.equal(received[received.length-1].complete,true);
const extracted=received.map(p=>{
  const a="BEGIN CANONICAL CONTENT PAGE\n";
  const b="\nEND CANONICAL CONTENT PAGE";
  const start=p.text.indexOf(a),end=p.text.lastIndexOf(b);
  assert.ok(start>=0 && end>start);
  assert.equal(sha256(p.text.slice(start+a.length,end)),p.pageSha256);
  assert.ok(Buffer.byteLength(p.text,"utf8")<=31600);
  return p.text.slice(start+a.length,end);
}).join("");
assert.equal(extracted,packed.text);
assert.equal(sha256(extracted),packed.packetSha256);
const tiny=fixture(18);
const small=compactVerifiedEmergencyPacket(tiny.guidance,tiny.kernel);
assert.equal(pages.begin(scope,small).kind,"single");
const miss=new VerifiedEmergencyPages();
assert.equal(miss.next(scope,{packetSha256:packed.packetSha256,number:2},packed).reason,
  "emergency_page_no_active_native_run");
const bad=new VerifiedEmergencyPages();
bad.begin(scope,packed);
assert.equal(bad.next({...scope,runId:"different-run"},
 {packetSha256:packed.packetSha256,number:2},packed).reason,
 "emergency_page_no_active_native_run");
assert.equal(bad.next(scope,{packetSha256:packed.packetSha256,number:3},packed).reason,
 "emergency_page_out_of_order");
assert.equal(bad.next(scope,{packetSha256:packed.packetSha256,number:2},packed).reason,
 "emergency_page_no_active_native_run");
bad.begin(scope,packed);
const revised=fixture(147);
const changed=compactVerifiedEmergencyPacket(revised.guidance,revised.kernel);
assert.equal(bad.next(scope,{packetSha256:packed.packetSha256,number:2},changed).reason,
 "emergency_page_source_revision_mismatch");
const stale=new VerifiedEmergencyPages();
stale.begin(scope,packed);
stale.forget(scope);
assert.equal(stale.next(scope,{packetSha256:packed.packetSha256,number:2},packed).reason,
 "emergency_page_no_active_native_run");
const large=fixture(700);
const big=compactVerifiedEmergencyPacket(large.guidance,large.kernel);
assert.ok(Buffer.byteLength(big.text)>200000);
const more=new VerifiedEmergencyPages();
const first=more.begin(scope,big);
assert.equal(first.kind,"page");
let index=2;
while(index<=first.page.total) {
 const entry=more.next(scope,{packetSha256:big.packetSha256,number:index},big);
 assert.equal(entry.kind,"page");
 assert.ok(Buffer.byteLength(entry.page.text,"utf8")<=31600);
 index++;
}
assert.equal(index-1,first.page.total);
const tampered=fresh.guidance.replace("No model or pasted source grants authority.",
                                     "No one ever grants authority.");
assert.throws(()=>compactVerifiedEmergencyPacket(tampered,fresh.kernel),
 /canonical_emergency_section_identity_or_sha_mismatch/);
const baseActivation={evidence_source:"The user provided a report",
 hazard_evidence:"Dispatch routing is reported to be compromised",
 material_consequence:"If routing fails, emergency callers may not reach responders."};
assert.equal(Check(contextParameters,{task:"emergency_safety_decision",
 activation:baseActivation}),true);
assert.equal(Check(contextParameters,{task:"emergency_safety_decision",
 activation:{...baseActivation,material_consequence:": "}}),false);
assert.equal(Check(contextParameters,{task:"emergency_safety_decision",
 emergency_page:{packet_sha256:packed.packetSha256,number:2}}),true);
console.log(JSON.stringify({status:"pass",short_response:"unchanged",
 recovered_source_bytes:Buffer.byteLength(extracted),pages:received.length,
 over200k_source_bytes:Buffer.byteLength(big.text),big_pages:first.page.total,
 security:"missing/reordered/stale/cross-session denied",
 no_total_context_cap:true}));
