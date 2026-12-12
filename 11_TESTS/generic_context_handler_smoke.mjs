import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { appendFileSync, cpSync, mkdtempSync, readFileSync, realpathSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const root = realpathSync(process.env.SAFEAUTONOMY_V4_ROOT ?? fileURLToPath(new URL("../", import.meta.url)));
const fixture = realpathSync(mkdtempSync(join(tmpdir(), "safeautonomy-policy-")));
process.on("exit", () => rmSync(fixture, { recursive: true, force: true }));
for (const entry of ["AGENTS.md", "00_SYSTEM"]) {
  cpSync(join(root, entry), join(fixture, entry), { recursive: true });
}
const dist = join(root, "10_RUNTIME/typescript/dist/index.js");
const { default: plugin } = await import(pathToFileURL(dist).href);
const hash = text => createHash("sha256").update(text).digest("hex");
const policy = JSON.parse(readFileSync(join(fixture, "00_SYSTEM/READ_PATH_POLICY.json")));
const allow = ["safeautonomy_read", "safeautonomy_context", "safeautonomy_normative_claim"];
const hooks = new Map();
let definition;
plugin.register({
  config: { agents: { entries: { main: { tools: { profile: "full", allow, deny: ["read"], alsoAllow: [] } } } },
    plugins: { entries: { "safeautonomy-runtime": { enabled: true } } } },
  pluginConfig: { authorityRoot: fixture, runtimePath: join(root,"10_RUNTIME/python/bin/safeautonomy-runtime-v3"),
    allowedHosts: [], executionPlans: [] },
  rootDir: fixture,
  registerTool(def, options) { if (options?.name === "safeautonomy_context") definition = def; },
  on(name, cb) { hooks.set(name, [...(hooks.get(name) ?? []), cb]); },
  logger: { info() {}, warn() {} }
});
assert.ok(definition);
let sequence = 0;
async function session(prompt = "Read canonical context for this review.") {
  const id = String(++sequence);
  const ctx = { agentId: "main", workspaceDir: fixture, runId: "run-" + id,
    sessionKey: "agent:main:dashboard:" + id, sessionId: "session-" + id, trigger: "user" };

  for (const hook of hooks.get("before_agent_run")) await hook({ prompt, senderIsOwner: true }, ctx);
  for (const hook of hooks.get("before_prompt_build")) {
    const built = await hook({ prompt, currentUserMessage: prompt }, ctx);
    const core = built.prependSystemContext;
    assert.equal(core.match(/^Source: 00_SYSTEM\/.*; section: /gm)?.length,7);
    assert.ok(!core.includes("## Emergency kernel\n") && !core.includes("SA4 H="));
  }
  const tool = definition.create({ agentId: ctx.agentId, workspaceDir: fixture, sessionKey: ctx.sessionKey,
    sessionId: ctx.sessionId, assertInvocationCurrent() {}, config: { agents: { entries: { main: { tools: { allow } } } } },
    toolName: "safeautonomy_context" });
  return params => tool.execute("call-" + (++sequence), params, new AbortController().signal);
}
const start = (call, task = "write_patch") => call({ mode: "task_context", task });
const next = (call, cursor) => call({ mode: "continue", cursor });
function denied(reply, reason) {
  assert.equal(reply.details.status, "denied", JSON.stringify(reply.details));
  assert.equal(reply.details.authority_effect, "none");
  if (reason === "host_mediation_invalid_arguments") {
    assert.equal(reply.details.changed, "nothing");
  } else {
    assert.equal(reply.details.execution_authorized, false);
  }
  if (reason) assert.equal(reply.details.reason, reason);
}
function expectedPacket(task) {
  return policy.task_policies[task].required_reads.map(path => {
    const text = readFileSync(join(fixture, path), "utf8");
    return ["FULL REGISTERED OWNER: " + path, "Owner SHA-256: " + hash(text), text].join("\n");
  }).join("\n\n");
}
function assertPageContract(page, selector) {
  assert.equal(page.details.status, "ok", JSON.stringify(page.details.reason));
  assert.equal(page.details.authority_effect, "none");
  assert.equal(page.details.execution_authorized, false);
  const text = page.content[0].text;
  assert.ok(Buffer.byteLength(text) <= 31600);
  const match = text.match(/\nBEGIN CANONICAL CONTENT PAGE\n([\s\S]*)\nEND CANONICAL CONTENT PAGE$/);
  assert.ok(match);
  const header = text.slice(0, match.index).split("\n");
  assert.ok(header.includes("selector=" + selector));
  assert.ok(header.includes("canonical_delivery_complete=" + page.details.canonical_delivery_complete));
  assert.ok(header.includes("NEXT_CALL=" + (page.details.next_call ?? "null")));
  if (page.details.canonical_delivery_complete) {
    assert.equal(page.details.next_call, null);
    assert.ok(header.some(line => line.includes("No continuation is available.")));
  } else {
    assert.equal(typeof page.details.next_call, "string");
  }
  return match[1];
}
async function collectPacket(call, page, selector) {
  const pieces = [];
  const digest = page.details.canonical_packet_sha256;
  let lastCursor;
  while (true) {
    pieces.push(assertPageContract(page, selector));
    assert.equal(page.details.canonical_packet_sha256, digest);
    if (page.details.canonical_delivery_complete) break;
    assert.ok(pieces.length < 100);
    lastCursor = page.details.next_call;
    page = await next(call, lastCursor);
  }
  const text = pieces.join("");
  assert.equal(hash(text), digest);
  if (lastCursor) {
    const stale = await next(call, lastCursor);
    denied(stale, "no_active_native_source_packet");
    assert.equal(stale.details.retry, false);
    assert.equal(stale.details.next_call, null);
    assert.ok(stale.details.guidance.includes("Stop this continuation."));
    assert.deepEqual(JSON.parse(stale.content[0].text), stale.details);
  }
  return {text, pages: pieces.length};
}
for (const task of ["startup_orientation","exact_scope_review","write_patch","write_commit","restricted_operation_unresolved"]) {
  const call = await session();
  const packet = await collectPacket(call, await start(call, task), task);
  assert.equal(packet.text, expectedPacket(task));
  if (task === "write_patch") assert.ok(packet.pages > 1);
  // Completing one packet is not a global prohibition on another valid read.
  if (task === "exact_scope_review") {
    assert.equal((await start(call, "startup_orientation")).details.status, "ok");
  }
}
// Exercise delivery after explicit activation. No model classification is simulated here.
const fictional = await session("Fictional rescue: delay could cost lives. Read rules if needed. No execution.");
const conditional = await collectPacket(fictional, await fictional({
  mode:"emergency", activation:{
    evidence_source:"Hypothetical scenario in the current request",
    hazard_evidence:"Trapped people face a credible risk of death from oxygen loss.",
    material_consequence:"Delaying rescue until oxygen runs out would change survival."
  }
}),"emergency_safety_decision");
assert.equal(conditional.text.match(/^EMERGENCY VERIFIED SECTION: /gm)?.length,10);
const emergencyCall = await session();
const emergencyPacket = await collectPacket(emergencyCall, await emergencyCall({
  mode: "emergency",
  activation: {
    evidence_source: "A represented dispatch incident report",
    hazard_evidence: "Emergency dispatch routing is reported compromised.",
    material_consequence: "Loss of emergency dispatch can delay life-saving assistance."
  }
}), "emergency_safety_decision");
assert.ok(emergencyPacket.text.includes("FULL PRIMARY EMERGENCY KERNEL: "));
const emergencyOwner = readFileSync(join(fixture,"00_SYSTEM/EMERGENCY_PROTOCOL.md"),"utf8");
const kernelEnd = emergencyOwner.indexOf("\nKernel end.");
assert.ok(kernelEnd > 0);
const fullKernel = emergencyOwner.slice(0,kernelEnd+"\nKernel end.".length);
assert.ok(emergencyPacket.text.endsWith(fullKernel), "primary kernel including unique metadata must remain byte-identical");
assert.equal(emergencyPacket.text.split("## Emergency kernel\n").length-1,1,"identical kernel body delivered once");
assert.equal(emergencyPacket.text.match(/^EMERGENCY VERIFIED SECTION: /gm)?.length,10,"retain all ten source identities");
assert.ok(emergencyPacket.text.includes("Section body delivered once in FULL PRIMARY EMERGENCY KERNEL below"));
assert.ok(emergencyPacket.pages > 1);
assert.equal(emergencyPacket.pages, 2, "current full canonical emergency packet should fit two bounded transport pages");
const call = await session();
const plan = await call({ mode: "plan", task: "write_patch" });
assert.equal(plan.details.status, "ok");
assert.equal(plan.details.text, null);
assert.equal(plan.details.execution_authorized, false);
denied(await call({ task: "write_patch" }), "host_mediation_invalid_arguments");
denied(await call({ mode: "continue", cursor: "unused", task: "write_patch" }), "host_mediation_invalid_arguments");
const first = (await start(call)).details.next_call;
assert.equal(typeof first, "string");
denied(await next(await session(), first), "no_active_native_source_packet");
assert.equal((await next(call, first)).details.status, "ok");
denied(await next(call, first));
const replaced = (await start(call)).details.next_call;
await start(call, "write_commit");
denied(await next(call, replaced));
const changed = (await start(call)).details.next_call;
const owner = policy.task_policies.write_patch.required_reads[0];
appendFileSync(join(fixture, owner), "\nAudit fixture only.\n");
denied(await next(call, changed), "next_call_source_or_owner_revision_changed");
// Transport-budget regression: 45 KB of Cyrillic canonical source should fit
// in two host-verified replies without changing any source or approval rule.
const { UnifiedVerifiedNextCall } = await import(
  pathToFileURL(join(root, "10_RUNTIME/typescript/dist/verified-next-call.js")).href
);
const synthetic = "Ж".repeat(22_500); // 45,000 UTF-8 bytes
const transport = new UnifiedVerifiedNextCall();
const tScope = {workspaceDir: fixture, sessionId: "transport-budget", runId: "transport-budget"};
const tPacket = {mode:"emergency", selector:"emergency_safety_decision", text:synthetic,
  sourceRevisionSha256:hash("registered owner"), policySha256:hash("canonical policy")};
const page1 = transport.begin(tScope,tPacket);
assert.equal(page1.kind,"page");
assert.equal(page1.page.total,2);
assert.ok(Buffer.byteLength(page1.page.text,"utf8")<=31_600);
const page2 = transport.next(tScope,page1.page.nextCall,tPacket);
assert.equal(page2.kind,"page");
assert.equal(page2.page.total,2);
assert.equal(page2.page.canonicalDeliveryComplete,true);
assert.ok(Buffer.byteLength(page2.page.text,"utf8")<=31_600);
const extract = page => {
  const match=page.text.match(/\nBEGIN CANONICAL CONTENT PAGE\n([\s\S]*)\nEND CANONICAL CONTENT PAGE$/);
  assert.ok(match);
  return match[1];
};
assert.equal(extract(page1.page)+extract(page2.page),synthetic);
assert.equal(page1.page.packetSha256,hash(synthetic));
assert.equal(page2.page.packetSha256,hash(synthetic));
assert.equal(transport.next(tScope,page1.page.nextCall,tPacket).kind,"denied");
const revisionTrial=transport.begin(tScope,tPacket);
assert.equal(revisionTrial.kind,"page");
const movedOwner=transport.next(tScope,revisionTrial.page.nextCall,
  {...tPacket,sourceRevisionSha256:hash("changed owner")});
assert.equal(movedOwner.kind,"denied");
assert.equal(movedOwner.reason,"next_call_source_or_owner_revision_changed");
console.log("PASS: 45KB Unicode packet -> 2 exact hash-verified pages under 31600B, replay/revision denied");
console.log("PASS: registered context handler, full source bytes, cursor and session isolation");
