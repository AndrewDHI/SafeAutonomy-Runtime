/** F03: same-native-run prompt interruption is diagnosed, never reauthorized.
 * No provider calls, execution, file writes, or profile changes.
 */
import assert from "node:assert/strict";
import {join} from "node:path";
import {pathToFileURL} from "node:url";
const root=process.env.SAFEAUTONOMY_V4_ROOT;
assert.ok(root,"set SAFEAUTONOMY_V4_ROOT");
const {ReadTaskBinding}=await import(pathToFileURL(
  join(root,"10_RUNTIME/typescript/dist/read-task-binding.js")).href);
const {SessionDiagnostics}=await import(pathToFileURL(
  join(root,"10_RUNTIME/typescript/dist/session-diagnostics.js")).href);
const initial="Review exact canonical scope; do not execute.";
const continuation="Continue the current task from the existing transcript...";
const run=(tag)=>({agentId:"main",runId:tag,
  sessionKey:"agent:main:dashboard:carbon-f03",
  sessionId:"carbon-f03-session",workspaceDir:root,
  assertInvocationCurrent(){}});
const b=new ReadTaskBinding([],root,undefined,[],[],root);
const d=new SessionDiagnostics();
const ctx=run("f03-native-mismatch");
b.beforeAgentRun({prompt:initial,senderIsOwner:true},ctx);
b.beforePromptBuild({currentUserMessage:initial,currentUserMessageId:"turn-1"},ctx,true);
assert.equal(b.admittedCanonicalRun(ctx),true);
assert.equal(b.inspectCanonicalRunAdmission(ctx).interrupted_by_prompt_mismatch,false);
d.enter(ctx);
const files={toolName:"safeautonomy_files",params:{mode:"list",path:root},toolCallId:"read-before"};
assert.equal(b.beforeToolCall(files,ctx),undefined,"authentic owner read ticket");
assert.equal(b.pending.size,1);
b.beforePromptBuild({currentUserMessage:continuation,currentUserMessageId:"turn-2"},ctx,true);
assert.equal(b.pending.size,0,"outstanding native read ticket revoked");
const inspected=b.inspectCanonicalRunAdmission(ctx);
assert.equal(inspected.interrupted_by_prompt_mismatch,true);
assert.equal(inspected.invalid,true);
assert.equal(b.admittedCanonicalRun(ctx),false);
assert.equal(b.beforeToolCall({...files,toolCallId:"read-after"},ctx)?.blockReason,
  "safeautonomy_run_interrupted_by_continuation_or_prompt_change");
assert.equal(b.beforeToolCall({
  toolName:"safeautonomy_context",params:{mode:"task_context",task:"exact_scope_review"},
  toolCallId:"context-after"},ctx)?.blockReason,
  "safeautonomy_run_interrupted_by_continuation_or_prompt_change");
// A later same text, fake host-owner bit or an apparent retry never re-admits same run.
b.beforeAgentRun({prompt:initial,senderIsOwner:true},ctx);
b.beforePromptBuild({currentUserMessage:initial,currentUserMessageId:"turn-1"},ctx,true);
assert.equal(b.admittedCanonicalRun(ctx),false);
assert.equal(b.inspectCanonicalRunAdmission(ctx).interrupted_by_prompt_mismatch,true);
d.observeHostRunInterruption(ctx);
const failure=d.failureResolution(ctx);
assert.equal(failure.status,"host_run_interrupted");
assert.equal(failure.transport_error_observed,false);
assert.equal(failure.reason_code,
  "safeautonomy_run_interrupted_by_continuation_or_prompt_change");
assert.equal(failure.same_action,"STOP_NO_REPEAT");
const snap=d.read(ctx);
assert.equal(snap.host_run_interrupted,true);
assert.equal(snap.host_run_interruption_reason,failure.reason_code);
assert.equal(snap.entries.length,0,"no fake tool result introduced");
assert.equal(d.summary(ctx).observed_calls_retained,0);
// Other independent native runs are not poisoned by the interrupted run.
const fresh=run("f03-fresh-owner-run");
b.beforeAgentRun({prompt:initial,senderIsOwner:true},fresh);
b.beforePromptBuild({currentUserMessage:initial},fresh,true);
assert.equal(b.admittedCanonicalRun(fresh),true);
assert.equal(b.inspectCanonicalRunAdmission(fresh).interrupted_by_prompt_mismatch,false);
// Missing observed text is not evidence of mismatch or provider error.
const missing=run("f03-no-observed-prompt");
b.beforeAgentRun({prompt:initial,senderIsOwner:true},missing);
b.beforePromptBuild({},missing,true);
assert.equal(b.inspectCanonicalRunAdmission(missing).interrupted_by_prompt_mismatch,false);
// Message ID mismatch also revokes, without claiming network cause.
const ids=run("f03-message-id-mismatch");
b.beforeAgentRun({prompt:initial,senderIsOwner:true},ids);
b.beforePromptBuild({currentUserMessage:initial,currentUserMessageId:"id-one"},ids,true);
b.beforePromptBuild({currentUserMessage:initial,currentUserMessageId:"id-two"},ids,true);
assert.equal(b.inspectCanonicalRunAdmission(ids).interrupted_by_prompt_mismatch,true);
assert.equal(b.beforeToolCall({...files,toolCallId:"other"},ids)?.blockReason,
  "safeautonomy_run_interrupted_by_continuation_or_prompt_change");
// A repeated before_agent_run with another host prompt is also sticky DENY.
const reentered=run("f03-same-run-host-reentry");
b.beforeAgentRun({prompt:initial,senderIsOwner:true},reentered);
b.beforePromptBuild({currentUserMessage:initial},reentered,true);
b.beforeAgentRun({prompt:continuation,senderIsOwner:true},reentered);
assert.equal(b.inspectCanonicalRunAdmission(reentered).interrupted_by_prompt_mismatch,true);
assert.equal(b.admittedCanonicalRun(reentered),false);
assert.equal(b.beforeToolCall({...files,toolCallId:"reentered"},reentered)?.blockReason,
  "safeautonomy_run_interrupted_by_continuation_or_prompt_change");
console.log("CARBON_F03_CONTINUATION_SMOKE PASS: revoked tickets, explicit reason, no trust in continuation, no fabricated transport cause, diagnostics without fake calls, fresh run isolated, host reentry denied");
