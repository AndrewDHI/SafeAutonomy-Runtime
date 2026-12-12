/** Standalone tests (11_TESTS only): exact native canonical section ticket must
 * bind a nonempty host-issued run identity before grant; never a permission source.
 * No main Runtime module imports this test.
 */
import assert from "node:assert/strict";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
const target = process.env.SAFEAUTONOMY_V4_ROOT ?? fileURLToPath(new URL("../", import.meta.url));
const { ReadTaskBinding, explicitCanonicalSectionIntent } = await import(
  pathToFileURL(resolve(target, "10_RUNTIME/typescript/dist/read-task-binding.js")).href
);

// The host reads an explicit technical section directive, not any particular
// natural language imperative. Rejections remain closed by default.
const sectionRegistry = ["safety.emergency_protocol", "approval.scope_match"];
assert.deepEqual(explicitCanonicalSectionIntent(
  "section:safety.emergency_protocol", sectionRegistry),
  {sectionId:"safety.emergency_protocol"});
for (const nonDirective of [
  "Read canonical section safety.emergency_protocol",
  "Прочитай раздел safety.emergency_protocol",
  "do not read section:safety.emergency_protocol",
  "section:safety.emergency_protocol\nother input",
  "section:nonexistent.section",
]) {
  assert.equal(explicitCanonicalSectionIntent(nonDirective, sectionRegistry),
    undefined, "a non-standalone or unavailable section must be denied");
}
console.log("PASS: section binding is explicit, language-neutral and fail-closed");

const section = "safety.emergency_protocol";
const finalParams = { mode: "section", section_id: section };
const now = Date.now() + 60_000;
const ctx = {
  agentId: "main",
  sessionKey: "agent:main:dashboard:smoke",
  sessionId: "smoke-session",
  assertInvocationCurrent() {},
};

function addTicket(identity) {
  const binding = new ReadTaskBinding();
  const id = "smoke-" + (identity || "empty");
  binding.pending.set(id, {
    identity, tool: "safeautonomy_context", params: structuredClone(finalParams),
    sessionKey: ctx.sessionKey, sessionId: ctx.sessionId, expires: now,
  });
  if (identity) {
    binding.turns.set(identity, {
      identity, owner: true, canonicalReady: true,
      originHash: "host-verified-canonical-source",
      canonicalSectionIntent: { sectionId: section }, invalid: false,
    });
  }
  return { binding, id };
}

{
  const { binding, id } = addTicket("");
  assert.equal(binding.consumeCanonicalSection(id, finalParams, ctx),
               "safeautonomy_canonical_section_final_scope_denied");
  assert.equal(binding.takeConfirmedCanonicalSection(id, ctx), undefined);
  assert.equal(binding.pending.size, 0);
}
{
  const { binding, id } = addTicket("host-issued-run-identity");
  assert.equal(binding.consumeCanonicalSection(id, finalParams, ctx), undefined);
  assert.equal(binding.takeConfirmedCanonicalSection(id, ctx), section);
  assert.equal(binding.takeConfirmedCanonicalSection(id, ctx), undefined);
}
{
  const { binding, id } = addTicket("host-issued-run-identity");
  assert.equal(binding.consumeCanonicalSection(id, {mode: "section", section_id: "other.section"}, ctx),
               "safeautonomy_canonical_section_final_scope_denied");
  assert.equal(binding.takeConfirmedCanonicalSection(id, ctx), undefined);
}
{
  const { binding, id } = addTicket("host-issued-run-identity");
  const missingNativeFence = { ...ctx, assertInvocationCurrent: undefined };
  assert.equal(binding.consumeCanonicalSection(id, finalParams, missingNativeFence),
               "safeautonomy_canonical_section_native_fence_unavailable");
  assert.equal(binding.takeConfirmedCanonicalSection(id, ctx), undefined);
}
console.log("PASS: canonical section requires nonempty host identity");
console.log("PASS: valid exact section is a one-time bounded read, not permission to execute");
console.log("PASS: mismatched section and missing native fence fail closed");


// Language-independent *informational* metadata queries never grant read or
// execution authority. Authentic owner + verified core + typed registry only.
{
  const supported = ["approval.scope_match", "git_workflow.normal_workflow"];
  const contextOf = (id) => ({
    agentId: "main",
    runId: "language-info-" + id,
    sessionKey: "agent:main:dashboard:language-info-" + id,
    sessionId: "language-info-" + id,
    assertInvocationCurrent() {},
  });
  const make = (id,prompt,owner=true,ready=true) => {
    const ctx = contextOf(id);
    const binding = new ReadTaskBinding([],undefined,undefined,[],supported);
    binding.beforeAgentRun({prompt,senderIsOwner:owner},ctx);
    binding.beforePromptBuild({currentUserMessage:prompt},ctx,ready);
    return {binding,ctx};
  };
  const info = {mode:"capability",
    capability:{resource:"project_document",operation:"read"}};
  const languages = [
    "Скажи, поддерживает ли система чтение документов?",
    "Can you check document-reading capability?",
    "Kann SafeAutonomy Projektdokumente lesen?",
  ];
  for (const [i,prompt] of languages.entries()) {
    const {binding,ctx}=make("c-"+i,prompt);
    assert.equal(binding.beforeToolCall({
      toolName:"safeautonomy_context",params:info,toolCallId:"cap-"+i},ctx),undefined);
    assert.deepEqual(binding.admittedCanonicalCapability(ctx),info.capability);
    assert.equal(binding.beforeToolCall({
      toolName:"safeautonomy_context",params:info,toolCallId:"cap-repeat-"+i},ctx)?.block,true);
  }
  for (const [i,prompt] of languages.entries()) {
    const {binding,ctx}=make("idx-"+i,prompt);
    assert.equal(binding.beforeToolCall({toolName:"safeautonomy_context",
      params:{mode:"index",domain:"approval"},toolCallId:"idx-"+i},ctx),undefined);
    assert.equal(binding.admittedCanonicalIndexDomain(ctx),"approval");
    assert.equal(binding.beforeToolCall({toolName:"safeautonomy_context",
      params:{mode:"index",domain:"unregistered"},toolCallId:"wrong-"+i},ctx)?.block,true);
  }
  for (const [id,owner,ready] of [["untrusted",false,true],["missing-core",true,false]]) {
    const {binding,ctx}=make(id,"Check capability",owner,ready);
    assert.equal(binding.beforeToolCall({
      toolName:"safeautonomy_context",params:info,toolCallId:id},ctx)?.block,true);
  }
  const {binding,ctx}=make("bad","Show capability");
  assert.equal(binding.beforeToolCall({toolName:"safeautonomy_context",
    params:{mode:"capability",capability:{resource:"project_document",operation:"read"},execute:true},
    toolCallId:"malformed"},ctx)?.block,true);
  console.log("PASS: language-neutral capability/index metadata, bounded registry and owner scope");

// Technical remote objectives are host-bound exact commands, never language
// keyword scans. This test only exercises admission; no remote tool is called.
for (const [command, tool, params] of [
  ["remote-listener srv.example 443", "safeautonomy_listener_owner",
    {host:"srv.example",port:443}],
  ["remote-process srv.example 1241", "safeautonomy_proc_info",
    {host:"srv.example",pid:1241}],
  ["remote-http srv.example 443 /readyz", "safeautonomy_http_probe",
    {host:"srv.example",port:443,path:"/readyz"}],
]) {
  const make = (prompt, hosts = ["srv.example"]) => {
    const ctx = {agentId:"main",runId:"remote-" + prompt,
      sessionKey:"agent:main:dashboard:remote-identity",
      sessionId:"remote-identity",assertInvocationCurrent() {}};
    const binding = new ReadTaskBinding(hosts);
    binding.beforeAgentRun({prompt,senderIsOwner:true},ctx);
    binding.beforePromptBuild({currentUserMessage:prompt},ctx,true);
    return {binding,ctx};
  };
  const {binding,ctx} = make(command);
  assert.equal(binding.beforeToolCall(
    {toolName:tool,params,toolCallId:"remote-call"},ctx),undefined);
  assert.equal(binding.consume(tool,"remote-call",params,ctx),undefined);
  const rejected = make("Unstructured diagnostic request");
  assert.equal(rejected.binding.beforeToolCall(
    {toolName:tool,params,toolCallId:"remote-denied"},rejected.ctx)?.block,true);
  const inactive = make(command,[]);
  assert.equal(inactive.binding.beforeToolCall(
    {toolName:tool,params,toolCallId:"remote-no-hosts"},inactive.ctx)?.block,true);
}
console.log("PASS: technical remote diagnostics require command, host allowlist and native run");

}
