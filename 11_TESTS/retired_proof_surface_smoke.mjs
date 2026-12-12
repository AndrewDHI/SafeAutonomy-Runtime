import assert from "node:assert/strict";
import { fileURLToPath, pathToFileURL } from "node:url";
import {join} from "node:path";
import {realpathSync,readFileSync} from "node:fs";
const root=realpathSync(process.env.SAFEAUTONOMY_V4_ROOT ?? fileURLToPath(new URL("../", import.meta.url)));
const src=process.env.SA_V4_SMOKE_DIST ?? join(root,"10_RUNTIME","typescript","dist");
const {default:plugin}=await import(pathToFileURL(join(src,"index.js")).href);
const {TOOL_OWNERS,hostMediationDecision,mediationEnabled}=await import(pathToFileURL(join(src,"host-mediation.js")).href);
const names=new Set(),hooks=new Map();
const allow=["safeautonomy_read","safeautonomy_context","safeautonomy_normative_claim"];
const api={
  config:{agents:{entries:{main:{tools:{profile:"full",allow,deny:["read"],alsoAllow:[]}}}},
    plugins:{entries:{"safeautonomy-runtime":{enabled:true}}}},
  pluginConfig:{authorityRoot:root,
    runtimePath:join(root,"10_RUNTIME/python/bin/safeautonomy-runtime-v3"),
    allowedHosts:[],executionPlans:[]},
  rootDir:root,registerTool:(definition,option)=>names.add(option?.name ?? definition?.name),
  on:(event,cb)=>hooks.set(event,[...(hooks.get(event)??[]),cb]),
  logger:{info(){},warn(){}}
};
assert.equal(mediationEnabled(api.config),true);
assert.throws(()=>mediationEnabled({...api.config,agents:{entries:{main:{
  tools:{profile:"full",allow:[...allow,"safeautonomy_execute"],deny:["read"],alsoAllow:[]}
}}}}),/host_mediation_requires_independent_exact_policy/);
plugin.register(api);
console.log("REGISTERED_NAMES",JSON.stringify([...names].sort()));
for(const name of ["safeautonomy_proof_assessment","safeautonomy_proof_context"]){
  assert.equal(names.has(name),false,"model-facing Proof must not register");
  assert.equal(Object.hasOwn(TOOL_OWNERS,name),false,"Proof owner must be removed");
  const d=hostMediationDecision({toolName:name},{agentId:"main",toolName:name});
  assert.equal(d?.block,true,"host must reject retired tool");
  assert.equal(d?.blockReason,"tool_adapter_unavailable");
}
for(const name of ["safeautonomy_context","safeautonomy_execute"]){
  assert.equal(names.has(name),true,name+" remains independently registered");
}
assert.equal(TOOL_OWNERS.safeautonomy_normative_claim,"safeautonomy-runtime");
assert.equal((hooks.get("before_tool_call")??[]).length,2,
  "logic-only main must not register the inactive execution pre-call hook");
assert.ok((hooks.get("before_prompt_build")??[]).length>=1,"canonical source delivery preserved");
for(const file of ["AGENTS.md","00_SYSTEM/AGENT_OPERATING_RULES.md",
  "10_RUNTIME/typescript/src/context-tool.ts"]){
  const content=readFileSync(join(root,file),"utf8");
  for(const deprecated of ["safeautonomy_proof_assessment","safeautonomy_proof_context"])
    assert.equal(content.includes(deprecated),false,file+" still instructs archived tool");
}
const pluginText=readFileSync(join(root,"10_RUNTIME/typescript/src/index.ts"),"utf8");
for(const token of ["proofMemory","stageProofCall","representedProof","proofCallTickets"])
  assert.equal(pluginText.includes(token),false,"legacy runtime state "+token);
console.log(JSON.stringify({status:"pass",retired:["safeautonomy_proof_assessment",
"safeautonomy_proof_context"],registered:[...names].sort(),gate_preserved:true,
canonical_delivery_hooks_preserved:true}));


// R5: Long native prompt/final text is hashed fully, not rejected at 128k.
const {FinalizationEventBinding}=await import(
  pathToFileURL(join(src,"finalization-event-binding.js")).href);
const longText="large fully verified context: "+"A".repeat(380000);
const longReply="complete final answer: "+"B".repeat(390000);
const ctx={agentId:"main",runId:"long-r5",sessionKey:"agent:main:dashboard:r5-test",
  sessionId:"r5-native",trigger:"user"};
const f=new FinalizationEventBinding();
f.beforeAgentRun({prompt:longText,senderIsOwner:true},ctx);
f.beforePromptBuild({currentUserMessage:longText},ctx);
const probe=f.inspectBeforeFinalize({runId:ctx.runId,sessionKey:ctx.sessionKey,
  sessionId:ctx.sessionId,lastAssistantMessage:longReply},ctx);
assert.equal(probe.status,"coherent_native_events");
assert.equal(probe.exact_request_bytes_equal,true);
assert.equal(probe.final_text_present,true);
assert.equal(Object.hasOwn(probe,"action_inventory_issued_by_host"),false);
assert.equal(probe.authority_effect,"none");
assert.equal(probe.execution_supported,false);
// R5: Current compact emergency route is recognized by native host tracing.
const {EmergencyComponentTrace}=await import(
  pathToFileURL(join(src,"emergency-component-trace.js")).href);
const clock=()=>1000;
const t=new EmergencyComponentTrace(clock);
t.start(ctx,true,0);
const packet="ab".repeat(32);
const event=(mode,complete)=>({toolName:"safeautonomy_context",params:{mode},
  result:{details:{mode,status:"ok",canonical_packet_sha256:packet,
    canonical_delivery_complete:complete,authority_effect:"none",execution_authorized:false}}});
t.tool(ctx,event("emergency",false));
t.tool(ctx,event("continue",true));
const observed=t.finalize(ctx,"HOLD");
assert.equal(observed.components.C1_router.status,"represented_emergency_context_delivered");
assert.equal(observed.components.C1_router.activation_deliveries,1);
assert.deepEqual(observed.components.C5_decision,
  {status:"model_analysis_not_host_observable"});
assert.equal(Object.hasOwn(observed,"proof_result_after_ms"),false);
assert.equal(Object.hasOwn(observed,"requirements_result_after_ms"),false);
assert.equal(observed.components.C6_safety_gate.denied_execution_calls,0);
assert.equal(observed.authority_effect,"none");
const inert=new EmergencyComponentTrace(clock);
inert.start(ctx,true,0);
inert.tool(ctx,{toolName:"safeautonomy_context",params:{mode:"emergency"},
  result:{details:{status:"denied",execution_authorized:false,authority_effect:"none"}}});
const notActive=inert.finalize(ctx,"HOLD");
assert.equal(notActive.components.C1_router.status,
  "emergency_attempt_observed_not_activated");
assert.equal(notActive.components.C1_router.activation_deliveries,0);
const legacy=new EmergencyComponentTrace(clock);
legacy.start(ctx,true,0);
legacy.tool(ctx,{...event("emergency",true),params:{task:"emergency_safety_decision"}});
assert.equal(legacy.finalize(ctx,"HOLD"),undefined);
for(const old of ["safeautonomy_proof_assessment","proof_operation_attempts"]){
  assert.equal(readFileSync(join(root,"10_RUNTIME/typescript/src/session-diagnostics.ts"),"utf8")
    .includes(old),false,"retired diagnosis must not leak "+old);
}
console.log("R5_RETIREMENT_AND_FULL_TEXT_NO_CAP_REGRESSIONS_PASS");
