import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { join } from 'node:path';
const root = fileURLToPath(new URL('../', import.meta.url));
const modulePath = join(root, '10_RUNTIME/typescript/dist/host-mediation.js');
const { hostMediationDecision, mediatedRegistrationApi } = await import(pathToFileURL(modulePath).href);
const main = { agentId: 'main', toolName: 'exec', sessionKey: 'agent:main:dashboard:smoke', sessionId: 'smoke' };
const decide = (event, context = main) => hostMediationDecision(event, context);
const js = {toolName:'exec',toolKind:'code_mode_exec',toolInputKind:'javascript',params:{code:'return 1'}};
assert.equal(decide(js), undefined, 'host-marked JS control must be allowed');
for (const rejected of [
  {toolName:'exec',params:{command:'pwd'}},
  {toolName:'exec',toolKind:'code_mode_exec',params:{code:'return 1'}},
  {toolName:'exec',toolKind:'code_mode_exec',toolInputKind:'shell',params:{command:'pwd'}},
  {toolName:'exec',toolKind:'shell_exec',toolInputKind:'javascript',params:{code:'return 1'}},
]) assert.equal(decide(rejected)?.blockReason, 'tool_adapter_unavailable');
assert.equal(decide(js, {...main, agentId:'other'})?.blockReason, 'host_mediation_identity_unavailable');
assert.equal(decide(js, {...main, toolKind:'shell_exec'})?.blockReason, 'tool_adapter_unavailable');
assert.equal(decide({toolName:'wait',params:{runId:'run-1'}},{...main,toolName:'wait'}),undefined);
for(const params of [{}, {runId:''}, {runId:'run-1', extra:true}])
  assert.equal(decide({toolName:'wait',params},{...main,toolName:'wait'})?.blockReason,'tool_adapter_unavailable');
assert.equal(decide({toolName:'safeautonomy_context'},{...main,toolName:'safeautonomy_context'}),undefined);
assert.equal(decide({toolName:'safeautonomy_execute'},{...main,toolName:'safeautonomy_execute'}),undefined);
assert.equal(decide({toolName:'unknown'},{...main,toolName:'unknown'})?.blockReason,'tool_adapter_unavailable');
const registered = new Map();
const api = {registerTool(definition, options) {
  assert.equal(typeof definition, 'function');
  registered.set(options.name,definition({agentId:'main',sessionKey:main.sessionKey,sessionId:main.sessionId}));
}};
const wrapped = mediatedRegistrationApi(api, 'safeautonomy-runtime');
for(const name of ['safeautonomy_normative_claim','safeautonomy_context','safeautonomy_read','safeautonomy_files','safeautonomy_execute']){
  wrapped.registerTool(()=>({name,parameters:{type:'object',additionalProperties:false},catalogMode:'direct-only',execute:async()=>({status:'ok'})}),{name});
}
assert.equal(registered.get('safeautonomy_normative_claim').catalogMode,undefined);
for(const name of ['safeautonomy_context','safeautonomy_read','safeautonomy_files','safeautonomy_execute'])
  assert.equal(registered.get(name).catalogMode,'direct-only');
console.log('CODE_MODE_HOST_MEDIATION_SMOKE PASS: bounded JS control, shell denied, one analytics catalog tool');

// Diagnostic snapshot exposes booleans only and must never create authority.
const {ReadTaskBinding}=await import(pathToFileURL(join(root,'10_RUNTIME/typescript/dist/read-task-binding.js')).href);
for (const owner of [false,true]) {
  const binding=new ReadTaskBinding();
  const run={agentId:'main',runId:'catalog-admission-smoke',sessionKey:'agent:main:dashboard:catalog-admission-smoke',sessionId:'catalog-admission-smoke'};
  const text='Canonical plan read only';
  binding.beforeAgentRun({prompt:text,senderIsOwner:owner},run);
  binding.beforePromptBuild({currentUserMessage:text},run,true);
  const initial=binding.admittedCanonicalRun(run);
  const details=binding.inspectCanonicalRunAdmission(run);
  assert.equal(details.owner_verified,owner);
  assert.equal(details.canonical_ready,true);
  assert.equal(details.prompt_hashes_match,true);
  assert.equal(initial,owner);
  assert.equal(binding.admittedCanonicalRun(run),initial,'read-only inspection does not grant scope');
  assert.equal(details.interrupted_by_prompt_mismatch,false);
  assert.deepEqual(Object.keys(details).sort(),['admission_present','canonical_ready','identity_present','interrupted_by_prompt_mismatch','invalid','observed_prompt_present','original_prompt_present','owner_verified','prompt_hashes_match'].sort());
}
console.log('NATIVE_CONTEXT_ADMISSION_DIAGNOSTICS PASS: boolean-only inspection, no authority effect');

// A Gateway RPC-originated turn without host owner evidence and without a
// verified observed user message must remain denied, even when core is ready.
{
  const binding = new ReadTaskBinding();
  const run = {agentId:'main',runId:'nonowner-rpc',sessionKey:'agent:main:dashboard:nonowner-rpc',sessionId:'nonowner-rpc'};
  binding.beforeAgentRun({prompt:'context plan',senderIsOwner:false},run);
  binding.beforePromptBuild({},run,true);
  const detail = binding.inspectCanonicalRunAdmission(run);
  assert.equal(detail.owner_verified,false);
  assert.equal(detail.canonical_ready,true);
  assert.equal(detail.observed_prompt_present,false);
  assert.equal(binding.admittedCanonicalRun(run),false);
}
console.log('UNTRUSTED_RPC_ORIGIN_REGRESSION PASS: no owner/no observed prompt is denied');
