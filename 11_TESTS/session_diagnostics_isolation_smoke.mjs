/** Standalone regression test: production diagnostics must not promote historical
 * evaluation-harness records to host-independent proof. Never imported by Runtime.
 */
import assert from "node:assert/strict";
import { DatabaseSync } from "node:sqlite";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
const target = process.env.SAFEAUTONOMY_V4_ROOT ?? fileURLToPath(new URL("../", import.meta.url));
const { SessionDiagnostics, recoverSessionDiagnosticsFromStore } = await import(
  pathToFileURL(resolve(target, "10_RUNTIME/typescript/dist/session-diagnostics.js")).href
);

const context = {
  agentId: "main",
  sessionKey: "agent:main:dashboard:test-isolation",
  sessionId: "session-isolation",
  runId: "run-isolation",
  toolCallId: "call-isolation",
};

const active = new SessionDiagnostics();
active.enter(context);
active.record({
  toolName: "safeautonomy_evaluation_action_requirements",
  params: {},
  result: { details: { status: "denied", reason: "evaluation action requirements unavailable" } },
}, context);
const transient = active.read(context);
assert.equal(transient.entries.length, 1);
assert.equal(transient.entries[0].outcome, "denied");
assert.equal(transient.entries[0].reason_code, undefined);
assert.equal(transient.assessment.domains.authority.reason, "tool_denial_observed");
assert.equal(transient.assessment.domains.routing.state, "insufficient_evidence");
assert.equal(JSON.stringify(transient).includes("fixture availability"), false);

const db = new DatabaseSync(":memory:");
db.exec(`CREATE TABLE trajectory_runtime_events (
  session_id TEXT NOT NULL, seq INTEGER NOT NULL, run_id TEXT,
  event_json TEXT NOT NULL, created_at INTEGER NOT NULL,
  PRIMARY KEY (session_id, seq)
) STRICT`);
const ins = db.prepare(
  "INSERT INTO trajectory_runtime_events(session_id,seq,run_id,event_json,created_at) VALUES (?,?,?,?,?)"
);
const at = (n) => new Date(Date.parse("2026-11-13T12:00:00Z") + n * 1000).toISOString();
function event(seq, type, data = {}) {
  const e = {
    type, sessionId: context.sessionId, sessionKey: context.sessionKey,
    runId: context.runId, data, ts: at(seq)
  };
  ins.run(context.sessionId, seq, context.runId, JSON.stringify(e), seq);
}
event(1, "session.started", { agentId: context.agentId });
event(2, "tool.call", { name: "safeautonomy_evaluation_action_requirements", toolCallId: "legacy-1" });
event(3, "tool.result", {
  name: "safeautonomy_evaluation_action_requirements", toolCallId: "legacy-1",
  success: true, result: { details: { status: "ok", system_assessment: { ADM: "established" } } }
});
event(4, "tool.call", { name: "safeautonomy_context", toolCallId: "context-1" });
event(5, "tool.result", {
  name: "safeautonomy_context", toolCallId: "context-1",
  success: true, result: { details: { status: "ok" } }
});
event(6, "model.completed", { usage: { input: 500, output: 200 } });
event(7, "session.ended", {});
const persisted = recoverSessionDiagnosticsFromStore(db, context);
assert.equal(persisted.status, "ok");
assert.equal(persisted.summary.precomputed_system_assessment_deliveries, 0);
assert.equal(persisted.summary.runs_examined, 1);
assert.equal(persisted.summary.tool_results_examined, 2);
assert.equal(persisted.summary.denials_observed, 0);
assert.equal(persisted.recent_runs[0].precomputed_system_assessment_deliveries, 0);
assert.equal(persisted.recent_runs[0].native_tool_reconciliation.tool_calls_observed, 2);
assert.equal(persisted.recent_runs[0].native_tool_reconciliation.tool_results_observed, 2);
assert.equal(persisted.recent_runs[0].native_tool_reconciliation.reconciliation_complete, true);
assert.equal(persisted.summary.coverage_complete, true);
db.close();

console.log("PASS: historical fixture is ordinary telemetry, never a host proof");
console.log("PASS: native persisted history SQL reads all events and pairs calls/results");
console.log("PASS: no Runtime import or model-facing test fixture dependency");
