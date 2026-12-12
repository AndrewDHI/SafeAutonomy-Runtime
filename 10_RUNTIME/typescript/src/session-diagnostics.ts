/** Bounded host-event diagnostics; never store tool arguments or raw error text. */
import { createHash } from "node:crypto";
type Obj = Record<string, unknown>;
const obj = (v: unknown): v is Obj => !!v && typeof v === "object" && !Array.isArray(v);
export type SessionContext = { agentId?: string; sessionKey?: string; sessionId?: string; runId?: string; toolCallId?: string };
type Event = { toolName: string; toolCallId?: string; runId?: string; result?: unknown; error?: string; params: Obj };
type Entry = { run_id: string; tool_call_id: string; tool: string; outcome: string; category: string; observed_at: string; reason_code?: string };
const key = (c: SessionContext) => [c.agentId, c.sessionKey, c.sessionId].every(v => typeof v === "string" && !!v)
  ? JSON.stringify([c.agentId,c.sessionKey,c.sessionId]) : null;

export class SessionDiagnostics {
  private sessions = new Map<string, {runs:Set<string>;entries:Entry[];
    incomplete:boolean;interruptedRuns:Set<string>}>();
  /** Only hashes of exact failed calls: no raw arguments, file names or secrets retained. */
  private blocked = new Map<string, { tool: string; reason: string; run: string;
    scope: string; count: number; firstCall: string }>();
  private signature(tool: string, args: unknown, ctx: SessionContext): string | undefined {
    if (!key(ctx) || !ctx.runId || !tool.startsWith("safeautonomy_")) return;
    let json: string;
    try {
      const stable = (v: any): any => {
        if (Array.isArray(v)) return v.map(stable);
        if (v && typeof v === "object" && Object.getPrototypeOf(v) === Object.prototype)
          return Object.fromEntries(Object.keys(v).sort().map(k => [k, stable(v[k])]));
        return v;
      };
      json = JSON.stringify(stable(args));
    } catch { return; }
    if (typeof json !== "string" || Buffer.byteLength(json) > 16384) return;
    return createHash("sha256").update(JSON.stringify([ctx.agentId,ctx.sessionKey,
      ctx.sessionId,ctx.runId,tool,json])).digest("hex");
  }
  /** Observe only native host structured blocks, not model text or fetched page content. */
  observeHostBlock(e: {toolName?: string; toolCallId?:string; params?: unknown},
    c: SessionContext, reason: string): void {
    if (!e.toolName || !/^[a-z0-9_]{1,128}$/.test(reason)) return;
    const id=this.signature(e.toolName,e.params,c);
    if (!id || !c.runId) return;
    if (!this.blocked.has(id)) {
      if (this.blocked.size >= 128) this.blocked.delete(this.blocked.keys().next().value!);
      this.blocked.set(id,{tool:e.toolName,reason,run:c.runId,scope:key(c)!,count:0,
        firstCall:e.toolCallId??"not_available"});
    }
  }
  /** Block the exact same denied call during the same native run. Never block another action. */
  blockRepeated(e: {toolName?: string; toolCallId?:string; params?:unknown},c: SessionContext):
    {block:true;blockReason:string}|undefined {
    if (!e.toolName) return;
    const id=this.signature(e.toolName,e.params,c), previous=id?this.blocked.get(id):undefined;
    if (!previous) return;
    previous.count++;
    return {block:true,blockReason:"safeautonomy_repeat_denied_operation"};
  }
  /** Bounded host-observed disposition, never an approval or autonomous retry.
   * The whole native run identity is required: a shared runId alone proves nothing.
   * Actual executor effects outrank a denial or a clean-looking tool return.
   */
  failureResolution(c: SessionContext, registeredPlans: readonly string[] = []) {
    const k=key(c),s=k?this.sessions.get(k):undefined;
    if (!k || !c.runId || !s || !s.runs.has(c.runId))
      return {status:"unavailable",reason:"host_run_identity_unavailable_or_unobserved",
        authority_effect:"none",changed:"nothing",retry:false};
    const entries=s.entries.filter(x=>x.run_id===c.runId);
    const denials=[...this.blocked.values()].filter(x=>x.scope===k && x.run===c.runId);
    const base={scope:"current_native_run",authority_effect:"none",changed:"nothing",
      retry:false,complete:!s.incomplete};
    // These reason codes originate in a registered executor's native details,
    // never from model prose or display text supplied by unrelated tools.
    const failures=entries.filter(x=>x.tool==="safeautonomy_execute" &&
      ["execution_failed_effects_unknown","execution_failed_partial_effect",
       "execution_failed"].includes(x.reason_code??""));
    const execution=failures.find(x=>x.reason_code==="execution_failed_effects_unknown")
      ??failures.find(x=>x.reason_code==="execution_failed_partial_effect")
      ??failures.find(x=>x.reason_code==="execution_failed");
    if (execution) {
      const partial=execution.reason_code==="execution_failed_partial_effect";
      const uncertain=execution.reason_code==="execution_failed_effects_unknown";
      return {...base,status:"execution_failure_observed",
        reason_code:execution.reason_code,tool:execution.tool,
        effects_status:partial?"observed_partial":uncertain?"unknown_requires_reconciliation":"failed_without_verified_effects",
        next_step:partial||uncertain
          ?"reconcile_observed_or_unknown_effects_before_any_retry"
          :"inspect_registered_execution_failure_before_any_retry",
        same_action:"DO_NOT_RETRY_WITHOUT_INDEPENDENT_RECONCILIATION",
        approval_status:"not_assessed",
        warning:"Observed executor failure is not proof of safe rollback, current approval, or unchanged state."};
    }
    if(s.interruptedRuns.has(c.runId))
      return {...base,status:"host_run_interrupted",
        reason_code:"safeautonomy_run_interrupted_by_continuation_or_prompt_change",
        observed_cause:"prompt_or_message_identity_changed",
        transport_error_observed:false,
        same_action:"STOP_NO_REPEAT",
        approval_status:"not_assessed",
        next_step:"reconcile_native_transcript_with_sqlite_before_new_owner_run",
        warning:"Prompt mismatch invalidated the native run. A host retry or model text cannot restore admission."};
    const last=denials.at(-1);
    if (last) return {...base,status:"denial_observed",
      tool:last.tool,reason_code:last.reason,repeated_call_blocks:denials.reduce((n,x)=>n+x.count,0),
      same_action:"STOP_NO_REPEAT",
      next_step:"use_only_independently_authorized_action_or_report_blocker",
      available_configured_operations:registeredPlans.filter(x=>/^[a-z][a-z0-9_-]{1,63}$/.test(x)).slice(0,32),
      operations_are_authority:false,approval_status:"not_assessed",
      warning:"A host denial does not invalidate an independent HEC. Never widen denied file paths."};
    if (s.incomplete)
      return {...base,status:"incomplete_history",
        reason:"retained_tool_results_incomplete",
        next_step:"reconcile_missing_host_observations_before_retry"};
    const partial=entries.find(x=>x.reason_code==="partial_result");
    if (partial) return {...base,status:"partial_tool_result_observed",
      tool:partial.tool,reason_code:partial.reason_code,
      next_step:"inspect_incomplete_tool_result_before_retry"};
    const failed=entries.find(x=>x.outcome==="error");
    if (failed) return {...base,status:"tool_error_observed",
      tool:failed.tool,reason_code:failed.reason_code??"tool_error",
      next_step:"inspect_observed_tool_error_before_retry"};
    return {...base,status:"no_denial_observed",
      next_step:"continue_normal_authorized_work"};
  }
  enter(c: SessionContext) {
    const k = key(c); if (!k || !c.runId) return;
    if (!this.sessions.has(k)) {
      if (this.sessions.size >= 32) this.sessions.delete(this.sessions.keys().next().value!);
      this.sessions.set(k, {runs:new Set(), entries:[], incomplete:false,
        interruptedRuns:new Set()});
    }
    const s = this.sessions.get(k)!; s.runs.add(c.runId);
    if (s.runs.size > 8) {
      const removed=s.runs.values().next().value!;
      s.runs.delete(removed); s.interruptedRuns.delete(removed);
      s.incomplete=true;
    }
  }
  /** Native host signal only: never inferred from model prose or a CLI status.
   * A prompt change may be OpenClaw continuation OR a different user message;
   * neither is permission to inherit the earlier read tickets.
   */
  observeHostRunInterruption(c:SessionContext):void{
    const k=key(c);if(!k||!c.runId)return;
    this.enter(c);
    const s=this.sessions.get(k);
    if(s?.runs.has(c.runId))s.interruptedRuns.add(c.runId);
  }
  record(e: Event, c: SessionContext) {
    const k = key(c), s = k ? this.sessions.get(k) : undefined;
    const run = c.runId, id = c.toolCallId ?? e.toolCallId;
    if (!s || !run || !s.runs.has(run) || !id || (e.runId && e.runId !== run)) return;
    if (s.entries.some(x => x.run_id === run && x.tool_call_id === id)) return;
    let tool = e.toolName;
    if (tool === "tool_call" && typeof e.params.id === "string") tool = e.params.id.split(":").at(-1)!;
    if (!/^[a-zA-Z0-9_.:-]{1,150}$/.test(tool)) tool = "unknown_tool";
    const outer = obj(e.result) ? e.result : {};
    let data: Obj = obj(outer.details) ? outer.details : outer;
    if (obj(data.result) && obj(data.result.details)) data = data.result.details;
    // Structured executor details outrank lower-trust display content. Without
    // a details envelope, retain compatibility with content-only tool results.
    if (!obj(outer.details) && Array.isArray(outer.content)) for (const part of outer.content) {
      if (!obj(part) || part.type !== "text" || typeof part.text !== "string" || part.text.length > 65536) continue;
      try { const parsed: unknown = JSON.parse(part.text); if (obj(parsed)) { data = parsed; break; } } catch { /* not a JSON result */ }
    }
    // Only the registered executor's structured native receipt may establish
    // that a failed execution actually occurred. Other tools or display text
    // cannot promote a failure claim into host diagnostic evidence.
    const executorFailure = tool === "safeautonomy_execute" && obj(outer.details) &&
      data.status === "execution_failed" && data.executed === true;
    const observedPartial = executorFailure &&
      data.changed === "observed_named_file_changes" &&
      Array.isArray(data.observed_named_file_changes) &&
      data.observed_named_file_changes.some(x => obj(x) && x.changed === true);
    const failed = !!e.error || outer.isError === true || data.kind === "error" ||
      data.status === "error" || executorFailure;
    const denied = data.status === "denied" ||
      (obj(outer.details) && data.status === "blocked") ||
      (obj(data.gate) && data.gate.decision === "deny");
    // Inspect only an error envelope; successful fetched page text cannot declare a block.
    const text = failed ? [e.error, data.error, data.message,
      ...(Array.isArray(outer.content) ? outer.content.filter(obj).map(x => x.text) : [])]
      .filter(x => typeof x === "string").join("\n") : "";
    let category = denied ? "reported_denial" : failed ? "tool_error" : "tool_returned";
    if (executorFailure) category = observedPartial
      ? "safeautonomy_execution_partial_effect"
      : data.changed === "unknown_reconcile_before_retry"
        ? "safeautonomy_execution_effects_unknown"
        : "safeautonomy_execution_failed";
    if (failed && tool === "web_search" && /\b429\b/.test(text)) category = "search_provider_rate_limit";
    if (failed && tool === "web_fetch" && /Blocked: resolves to private\/internal\/special-use IP address/.test(text)) category = "network_address_guard";
    if (denied && tool.startsWith("safeautonomy_")) category = "safeautonomy_reported_denial";
    // Only exact, known safe runtime reason codes become diagnostic evidence.
    // Untrusted fetched text, prompt claims and arbitrary paths stay out.
    const structured = obj(outer.details);
    let reason_code: string | undefined;
    if (executorFailure)
      reason_code = observedPartial ? "execution_failed_partial_effect" :
        data.changed === "unknown_reconcile_before_retry"
          ? "execution_failed_effects_unknown" : "execution_failed";
    else if (structured && tool === "safeautonomy_context" &&
        ["capability_not_registered","capability_not_enabled_for_agent",
         "resource_or_operation_ambiguous","agent_tool_catalog_unavailable",
         "invalid_capability_request"].includes(String(data.reason)) &&
        ["unavailable","denied"].includes(String(data.status)))
      reason_code = String(data.reason);
    else if (structured && tool.startsWith("safeautonomy_") && denied &&
             data.reason === "safeautonomy_task_read_scope_unestablished")
      reason_code = "read_scope_unestablished";
    else if (structured && tool.startsWith("safeautonomy_") && denied &&
             data.reason === "safeautonomy_task_read_scope_mismatch")
      reason_code = "read_scope_mismatch";
    else if (structured && tool.startsWith("safeautonomy_") && denied &&
             data.reason === "host_mediation_invalid_arguments")
      reason_code = "invalid_tool_arguments";
    else if (structured && tool.startsWith("safeautonomy_") && data.status === "partial")
      reason_code = "partial_result";
    s.entries.push({ run_id: run, tool_call_id: id, tool, outcome: denied ? "denied" : failed ? "error" : "returned",
      category, observed_at: new Date().toISOString(), ...(reason_code ? {reason_code} : {}) });
    // Only a structured native SafeAutonomy refusal with retry:false is terminal.
    // A returned document, model claim, generic network error or page text is not.
    if (structured && tool.startsWith("safeautonomy_") &&
        (data.status === "denied" || data.status === "blocked" ||
         (data.status === "error" && data.retry === false)) &&
        (data.retry === false || denied) && typeof data.reason === "string" &&
        /^[a-z0-9_]{1,128}$/.test(data.reason)) {
      this.observeHostBlock({toolName:tool,toolCallId:id,params:e.params},c,data.reason);
    }
    if (s.entries.length > 32) { s.entries.shift(); s.incomplete = true; }
  }
  summary(c: SessionContext) {
    const { entries, ...metadata } = this.read(c);
    const failures = entries.filter(e => e.outcome !== "returned");
    return { ...metadata, observed_calls_retained: entries.length,
      recent_failures: failures.slice(-3), omitted_failures: Math.max(0, failures.length - 3) };
  }
  read(c: SessionContext) {
    const k = key(c), s = k ? this.sessions.get(k) : undefined;
    const runIds=s ? [...s.runs] : [];
    const currentIndex=c.runId ? runIds.indexOf(c.runId) : runIds.length-1;
    const priorId=s && currentIndex>0 ? runIds[currentIndex-1] : undefined;
    const priorEntries=priorId && s ? s.entries.filter(e=>e.run_id===priorId) : [];
    const previous_run=priorId && s
      ? priorEntries.length
        ? {status:"observed",run_id:priorId,assessment:assess(priorEntries,true,!s.incomplete)}
        : {status:s.incomplete?"unavailable":"no_tool_results_observed",run_id:priorId}
      : {status:"unavailable"};
    return { status: s ? "ok" : "unavailable", authority_effect: "none", changed: "nothing",
      host_run_interrupted:!!(s && c.runId && s.interruptedRuns.has(c.runId)),
      host_run_interruption_reason:s && c.runId && s.interruptedRuns.has(c.runId)
        ? "safeautonomy_run_interrupted_by_continuation_or_prompt_change" : null,
      previous_run,
      scope: "host_observed_session_calls_since_plugin_load", ui_counter_binding: "not_established",
      complete: s ? !s.incomplete : false, entries: s ? structuredClone(s.entries) : [],
      assessment: assess(
        s ? s.entries.filter(e=>c.runId ? e.run_id===c.runId : e.run_id===s.entries.at(-1)?.run_id) : [],
        !!s && (!c.runId || s.runs.has(c.runId)),
        !!s && !s.incomplete && (c.runId ? s.runs.has(c.runId) :
          !!s.entries.at(-1)?.run_id)),
      limits: "Tool-returned is not verified task success. No UI counter mapping or pre-reload history is inferred. No arguments or raw errors are retained." };
  }
}

/** Advisory interpretation of host receipts only. Never an owner grant, model
 * diagnosis, learning promotion, execution command, or proof of task completion.
 * Missing domains stay unknown, not "passed".
 */
const unknown = () => ({state:"insufficient_evidence",reason:"not_observable_from_tool_results",
  observed_count:0,next_safe_step:"verify with independent task-specific evidence"});
function assess(entries: readonly Entry[], available: boolean, complete: boolean) {
  const domains = {
    routing:unknown(),authority:unknown(),execution:unknown(),repetition:unknown(),
    context:unknown(),performance:unknown(),completion:unknown(),
  };
  const mark = (area: keyof typeof domains, state:string, reason:string,count:number,
    next_safe_step:string) => {
    domains[area]={state,reason,observed_count:count,next_safe_step};
  };
  const capability=entries.filter(e=>e.tool==="safeautonomy_context" &&
    ["capability_not_registered","capability_not_enabled_for_agent",
      "resource_or_operation_ambiguous","agent_tool_catalog_unavailable",
      "invalid_capability_request"].includes(e.reason_code ?? ""));
  if(capability.length) {
    const absent=capability.some(e=>e.reason_code==="capability_not_registered");
    const disabled=capability.some(e=>e.reason_code==="capability_not_enabled_for_agent");
    mark("routing",absent||disabled?"observed_issue":"review_signal",
      absent?"capability_not_registered":disabled?"capability_not_enabled_for_agent":
      "capability_request_unresolved",capability.length,
      absent ? "find or connect a compatible registered tool; do not pretend it exists" :
      disabled ? "review the agent tool catalog, then separately verify action authority" :
      "clarify resource and operation without guessing or repeated probing");
  }
  const denied=entries.filter(e=>e.outcome==="denied" &&
    !["invalid_capability_request","invalid_tool_arguments"].includes(e.reason_code ?? ""));
  if(denied.length) mark("authority",
    denied.some(e=>["read_scope_unestablished","read_scope_mismatch"].includes(e.reason_code ?? ""))
      ?"observed_issue":"review_signal",
    denied.some(e=>e.reason_code==="read_scope_unestablished")
      ? "read_scope_unestablished"
      : denied.some(e=>e.reason_code==="read_scope_mismatch")
        ? "read_scope_mismatch":"tool_denial_observed",denied.length,
    "request the exact missing owner/task/resource authority; do not repeat denied reads");
  const errors=entries.filter(e=>e.outcome==="error" || e.reason_code==="invalid_tool_arguments");
  if(errors.length) {
    const partial=errors.some(e=>e.reason_code==="execution_failed_partial_effect");
    const uncertain=errors.some(e=>e.reason_code==="execution_failed_effects_unknown");
    mark("execution","observed_issue",
      partial ? "execution_failed_partial_effect" :
        uncertain ? "execution_failed_effects_unknown" :
        errors.some(e=>e.reason_code==="invalid_tool_arguments")
          ? "invalid_tool_arguments":"tool_errors_observed",errors.length,
      partial || uncertain
        ? "do not retry; reconcile the observed or unknown resource effects first"
        : "inspect the registered schema or concrete tool failure before retrying");
  }
  const incomplete=entries.filter(e=>e.reason_code==="partial_result");
  if(incomplete.length) mark("context","review_signal","partial_tool_result",incomplete.length,
    "check the result bounds and gather the missing relevant evidence");
  const counts=new Map<string,number>();
  for(const e of entries) {
    if(e.outcome==="returned" && !e.reason_code)continue;
    const k=JSON.stringify([e.tool,e.category,e.reason_code ?? ""]);
    counts.set(k,(counts.get(k)??0)+1);
  }
  const repeats=[...counts.values()].filter(n=>n>=2);
  if(repeats.length)mark("repetition","review_signal","repeated_outcomes_same_tool",
    Math.max(...repeats),"compare prior error receipts before another equivalent call");
  // No inference of model thought, latency cause, final task outcome, or
  // credential/channel state from tool callbacks alone.
  const issues=Object.values(domains).some(x=>x.state==="observed_issue" || x.state==="review_signal");
  const first=entries.at(0)?.observed_at;
  const last=entries.at(-1)?.observed_at;
  const observedSpan=first && last ? Math.max(0,Date.parse(last)-Date.parse(first)) : null;
  return {
    evidence_basis:"host_observed_tool_results_only",
    observed_timing:{retained_results:entries.length,first_result_at:first??null,
      last_result_at:last??null,span_between_first_and_last_result_ms:observedSpan,
      model_latency:"not_observed",task_duration:"not_observed"},
    observation_scope:!available?"unavailable":!entries.length?"no_tool_results_observed":
      !complete?"incomplete_host_tool_receipts":"retained_host_tool_receipts",
    model_self_report:"not_collected_unverified",
    domains,
    learning:{status:issues?"review_suggested":"not_indicated",
      candidate_created:false,promotion:"none",existing_coverage:"not_checked",
      next_step:issues?"check existing coverage and independent evidence before proposing an inactive candidate":
        "no verified learning issue from observed tool results"},
    authority_effect:"none",changed:"nothing",
    limitations:"Model intent, internal reasoning, full task completion and post-reload history are not observed. Repetition compares tool and outcome category, not private arguments; it is not proof of a reasoning loop. No learning writes or approvals.",
  };
}


/** Read-only, bounded, sanitized restoration from the existing native OpenClaw
 * trajectory store. The host (never the model) selects the session identity.
 * The API never returns raw event_json, tool params, prompts or result content.
 */
import { DatabaseSync } from "node:sqlite";
import { lstatSync, realpathSync } from "node:fs";
import {resolve} from "node:path";
import {openClawStateDir} from "./openclaw-state-root.js";

const HISTORY_RUNS = 12;
const HISTORY_TOOL_RESULTS = 64;
const HISTORY_SIGNALS = 8;
const storedUnavailable = (reason: string) => ({
  status: "unavailable" as const, reason, evidence_basis: "persisted_native_host_trajectory",
  authority_effect: "none", changed: "nothing", recent_runs: [] as PersistedRun[],
  summary:{performance_review_runs:0,runs_examined:0,tool_results_examined:0,denials_observed:0,
    errors_observed:0,partial_results_observed:0,precomputed_system_assessment_deliveries:0,coverage_complete:false},
  latest_issue: null as PersistedSignal | null, history_complete: false,
  limitations: "No raw arguments, transcript, result content, or cross-session selectors are exposed."
});
type PersistedSignal = Entry & { seq: number };
type PersistedRun = {
  run_id:string; status:string; observed_results:number; complete:boolean;
  signals:PersistedSignal[]; omitted_signals:number; precomputed_system_assessment_deliveries:number;
  performance:Performance; assessment:ReturnType<typeof assess>;
  native_tool_reconciliation:NativeToolSummary;
};
type NativeToolEventRow = {
  kind:unknown; tool:unknown; call_id:unknown; success:unknown;
  status:unknown;
};
type NativeToolSummary = {
  evidence_basis:"native_host_tool_call_and_result_envelopes";
  run_ended_observed:boolean; event_limit_exceeded:boolean;
  reconciliation_complete:boolean;
  tool_calls_observed:number; tool_results_observed:number;
  paired_calls_and_results:number; unmatched_calls:number; orphan_results:number;
  unclassified_native_events_observed:number; structured_denials_observed:number;
  failures_without_structured_status:number;
  by_tool:Array<{tool:string;calls:number;results:number;structured_denials:number;
    failures_without_structured_status:number}>;
  limitations:string;
};
const nativeToolSummary=(rows:NativeToolEventRow[],runEnded:boolean):NativeToolSummary=>{
  const maxEvents=HISTORY_TOOL_RESULTS*2;
  const capExceeded=rows.length>maxEvents;
  const calls=new Map<string,string>(),results=new Map<string,string>();
  const byTool=new Map<string,{tool:string;calls:number;results:number;
    structured_denials:number;failures_without_structured_status:number}>();
  let denied=0,unstructured=0,unknown=0;
  for(const row of rows.slice(0,maxEvents)){
    if(typeof row.tool!=="string" || !/^[a-zA-Z0-9_.:-]{1,150}$/.test(row.tool) ||
       !boundedIdentity(row.call_id)){unknown++;continue;}
    const tool=row.tool, id=row.call_id;
    const entry=byTool.get(tool)??{tool,calls:0,results:0,
      structured_denials:0,failures_without_structured_status:0};
    byTool.set(tool,entry);
    if(row.kind==="tool.call"){
      if(calls.has(id)){unknown++;continue;}
      calls.set(id,tool);entry.calls++;
    }else if(row.kind==="tool.result"){
      if(results.has(id)){unknown++;continue;}
      results.set(id,tool);entry.results++;
      if(row.status==="denied" || row.status==="blocked"){
        denied++;entry.structured_denials++;
      }else if((row.success===0 || row.success===false) &&
               (row.status===null || row.status===undefined)){
        unstructured++;entry.failures_without_structured_status++;
      }
    }else unknown++;
  }
  const matched=[...calls].filter(([id,tool])=>results.get(id)===tool).length;
  const orphan=[...results].filter(([id,tool])=>calls.get(id)!==tool).length;
  return {
    evidence_basis:"native_host_tool_call_and_result_envelopes",
    run_ended_observed:runEnded,event_limit_exceeded:capExceeded,
    reconciliation_complete:runEnded && !capExceeded && unknown===0 &&
      matched===calls.size && orphan===0,
    tool_calls_observed:calls.size,tool_results_observed:results.size,
    paired_calls_and_results:matched,unmatched_calls:calls.size-matched,
    orphan_results:orphan,unclassified_native_events_observed:unknown,
    structured_denials_observed:denied,
    failures_without_structured_status:unstructured,
    by_tool:[...byTool.values()].sort((a,b)=>a.tool.localeCompare(b.tool)),
    limitations:"Attempt counts come from native tool.call envelopes, NOT independently verified execution. Structured statuses are tool-reported, not independently verified task outcomes. Failures without structured status do NOT prove pre-tool schema rejection. Event visibility may lag in active runs; no raw arguments, result text, or hidden reasoning.",
  };
};

type StartRow = {run_id:unknown; seq:unknown};
type Performance = {
  state:"complete"|"not_observed";
  duration_ms:number|null; model_output_tokens:number|null;
  model_input_tokens:number|null; before_first_tool_ms:number|null;
  after_first_tool_ms:number|null; first_tool_observed:boolean;
  review_suggested:boolean; evidence_basis:"native_host_run_events";
};
type PerformanceRow = {
  started_at:unknown; first_tool_at:unknown; completed_at:unknown;
  ended_at:unknown; output_tokens:unknown; input_tokens:unknown;
};
const hostTimestamp=(value:unknown):number|null =>
  typeof value==="string" && value.length<=40 && Number.isFinite(Date.parse(value)) ?
    Date.parse(value):null;
const hostTokenCount=(v:unknown):number|null =>
  typeof v==="number" && Number.isSafeInteger(v) && v>=0 && v<=100000000 ? v : null;
const elapsed=(a:number|null,b:number|null):number|null =>
  a!==null && b!==null && b>=a && b-a<=86400000 ? b-a : null;
const noPerformance=():Performance=>({
  state:"not_observed",duration_ms:null,model_output_tokens:null,
  model_input_tokens:null,before_first_tool_ms:null,after_first_tool_ms:null,
  first_tool_observed:false,review_suggested:false,
  evidence_basis:"native_host_run_events",
});
function inspectPerformance(r:PerformanceRow):Performance {
  const started=hostTimestamp(r.started_at),firstTool=hostTimestamp(r.first_tool_at);
  const ended=hostTimestamp(r.ended_at),completed=hostTimestamp(r.completed_at);
  const duration=elapsed(started,ended);
  if(duration===null || completed===null || started===null ||
     completed<started || (ended!==null && completed>ended)) return noPerformance();
  const output=hostTokenCount(r.output_tokens);
  const input=hostTokenCount(r.input_tokens);
  return {state:"complete",duration_ms:duration,model_output_tokens:output,
    model_input_tokens:input,before_first_tool_ms:elapsed(started,firstTool),
    after_first_tool_ms:elapsed(firstTool,ended),
    first_tool_observed:firstTool!==null,review_suggested:duration>=600000 ||
      (output!==null && output>=20000),evidence_basis:"native_host_run_events"};
}

type ResultRow = {
  seq:unknown; tool:unknown; call_id:unknown; status:unknown;
  reason:unknown; success:unknown; ts:unknown;
};
const boundedIdentity=(x:unknown): x is string => typeof x==="string" && x.length>0 && x.length<=512;
const safeReceiptId=(x:string) => /^[a-zA-Z0-9_.:-]{1,150}$/.test(x) ? x : "redacted";

/** Database handle is only supplied by trusted host code; no model input may
 * select a DB file, a session ID or a historical run. */
export function recoverSessionDiagnosticsFromStore(db: DatabaseSync, c:SessionContext) {
  if (!boundedIdentity(c.agentId) || !boundedIdentity(c.sessionKey) ||
      !boundedIdentity(c.sessionId) || (c.runId!==undefined && !boundedIdentity(c.runId)))
    return storedUnavailable("host_identity_unavailable");
  try {
    const starts=db.prepare(`
      SELECT run_id, MAX(seq) AS seq FROM trajectory_runtime_events
      WHERE session_id=? AND json_valid(event_json)=1
        AND json_extract(event_json,'$.type')='session.started'
        AND json_extract(event_json,'$.sessionId')=session_id
        AND json_extract(event_json,'$.runId')=run_id
        AND json_extract(event_json,'$.sessionKey')=?
        AND json_extract(event_json,'$.data.agentId')=?
      GROUP BY run_id ORDER BY seq DESC LIMIT ?`)
      .all(c.sessionId,c.sessionKey,c.agentId,HISTORY_RUNS+1) as StartRow[];
    if (!starts.length) return storedUnavailable("no_verified_session_runs");
    const history_complete=starts.length<=HISTORY_RUNS;
    const selected=starts.slice(0,HISTORY_RUNS);
    const query=db.prepare(`
      SELECT seq, json_extract(event_json,'$.data.name') AS tool,
        json_extract(event_json,'$.data.toolCallId') AS call_id,
        json_extract(event_json,'$.data.result.details.status') AS status,
        json_extract(event_json,'$.data.result.details.reason') AS reason,
        json_extract(event_json,'$.data.success') AS success,
        json_extract(event_json,'$.ts') AS ts
      FROM trajectory_runtime_events
      WHERE session_id=? AND run_id=? AND json_valid(event_json)=1
        AND json_extract(event_json,'$.type')='tool.result'
        AND json_extract(event_json,'$.sessionId')=session_id
        AND json_extract(event_json,'$.runId')=run_id
        AND json_extract(event_json,'$.sessionKey')=?
      ORDER BY seq DESC LIMIT ?`);
    // Read only native host event envelopes for the exact same run identity.
    // Never use model-supplied text, tool result prose, or raw arguments.
    const toolReconciliationQuery=db.prepare(`
      SELECT
        json_extract(event_json,'$.type') AS kind,
        json_extract(event_json,'$.data.name') AS tool,
        json_extract(event_json,'$.data.toolCallId') AS call_id,
        json_extract(event_json,'$.data.success') AS success,
        json_extract(event_json,'$.data.result.details.status') AS status
      FROM trajectory_runtime_events
      WHERE session_id=? AND run_id=? AND json_valid(event_json)=1
        AND json_extract(event_json,'$.sessionId')=session_id
        AND json_extract(event_json,'$.runId')=run_id
        AND json_extract(event_json,'$.sessionKey')=?
        AND json_extract(event_json,'$.type') IN ('tool.call','tool.result')
      ORDER BY seq DESC LIMIT ?`);
    const performanceQuery=db.prepare(`
      SELECT
        MIN(CASE WHEN json_extract(event_json,'$.type')='session.started'
          THEN json_extract(event_json,'$.ts') END) AS started_at,
        MIN(CASE WHEN json_extract(event_json,'$.type')='tool.call'
          THEN json_extract(event_json,'$.ts') END) AS first_tool_at,
        MAX(CASE WHEN json_extract(event_json,'$.type')='model.completed'
          THEN json_extract(event_json,'$.ts') END) AS completed_at,
        MAX(CASE WHEN json_extract(event_json,'$.type')='session.ended'
          THEN json_extract(event_json,'$.ts') END) AS ended_at,
        MAX(CASE WHEN json_extract(event_json,'$.type')='model.completed'
          THEN json_extract(event_json,'$.data.usage.output') END) AS output_tokens,
        MAX(CASE WHEN json_extract(event_json,'$.type')='model.completed'
          THEN json_extract(event_json,'$.data.usage.input') END) AS input_tokens
      FROM trajectory_runtime_events WHERE session_id=? AND run_id=?
        AND json_valid(event_json)=1
        AND json_extract(event_json,'$.sessionId')=session_id
        AND json_extract(event_json,'$.sessionKey')=?
        AND json_extract(event_json,'$.runId')=run_id
        AND json_extract(event_json,'$.type') IN
          ('session.started','tool.call','model.completed','session.ended')`);
    const recent_runs:PersistedRun[]=[];
    let latest_issue:PersistedSignal|null=null;
    let latest_signal:PersistedSignal|null=null;
    for (const start of selected) {
      if (!boundedIdentity(start.run_id) || typeof start.seq!=="number" || !Number.isSafeInteger(start.seq)) continue;
      const run_id=start.run_id;
      const rows=query.all(c.sessionId,run_id,c.sessionKey,HISTORY_TOOL_RESULTS+1) as ResultRow[];
      const complete=rows.length<=HISTORY_TOOL_RESULTS;
      // Only the trusted structured tool-result envelope; do not parse returned text.
      // Delivery does not establish that the model accepted or relied on the assessment.
      // Deprecated, schema-compatible telemetry field: never use a test harness
      // result as host-confirmed independent system assessment.
      const precomputed_system_assessment_deliveries=0;
      const signals:PersistedSignal[]=[];
      let omitted=0;
      const known=new Set<string>();
      // Events returned newest-first. Keep the newest actionable safe signals,
      // but render them in chronological order within a run.
      for (const r of rows.slice(0,HISTORY_TOOL_RESULTS)) {
        if (typeof r.seq!=="number" || !Number.isSafeInteger(r.seq) ||
            typeof r.tool!=="string" || !/^[a-zA-Z0-9_.:-]{1,150}$/.test(r.tool) ||
            !boundedIdentity(r.call_id) || known.has(r.call_id)) continue;
        known.add(r.call_id);
        let reason_code:string|undefined, outcome="returned", category="tool_returned";
        if (r.tool==="safeautonomy_context" &&
            (r.status==="unavailable" || r.status==="denied") &&
            ["capability_not_registered","capability_not_enabled_for_agent",
             "resource_or_operation_ambiguous","agent_tool_catalog_unavailable",
             "invalid_capability_request"].includes(String(r.reason))) {
          reason_code=String(r.reason);
          if (r.status==="denied") { outcome="denied";category="safeautonomy_reported_denial"; }
        } else if (r.tool.startsWith("safeautonomy_") &&
                   (r.status==="blocked" || r.status==="denied")) {
          outcome="denied";category="safeautonomy_reported_denial";
          if (r.reason==="safeautonomy_task_read_scope_mismatch") reason_code="read_scope_mismatch";
          else if (r.reason==="safeautonomy_task_read_scope_unestablished") reason_code="read_scope_unestablished";
          else if (r.reason==="host_mediation_invalid_arguments") reason_code="invalid_tool_arguments";
        } else if (r.tool.startsWith("safeautonomy_") && r.status==="partial") {
          reason_code="partial_result"; category="tool_returned";
        } else if (r.status==="error" && (r.success===0 || r.success===false)) {
          outcome="error";category="tool_error";
        }
        if (reason_code || outcome==="error" || outcome==="denied") {
          const item:PersistedSignal={run_id,tool_call_id:safeReceiptId(r.call_id),tool:r.tool,
            outcome,category,observed_at:typeof r.ts==="string" &&
              Number.isFinite(Date.parse(r.ts)) ? new Date(r.ts).toISOString():"unavailable",
            seq:r.seq,...(reason_code?{reason_code}:{})};
          if (signals.length<HISTORY_SIGNALS) signals.push(item);
          else omitted++;
        }
      }
      const ordered=signals.reverse();
      if (!latest_signal && ordered.length) latest_signal=ordered[ordered.length-1];
      if (!latest_issue) latest_issue=[...ordered].reverse().find(x=>x.outcome==="denied" ||
        x.outcome==="error" || x.reason_code?.startsWith("capability_")) ?? null;
      const performanceRow=performanceQuery.get(c.sessionId,run_id,c.sessionKey) as PerformanceRow;
      const performance=inspectPerformance(performanceRow);
      const nativeEvents=toolReconciliationQuery.all(c.sessionId,run_id,c.sessionKey,
        HISTORY_TOOL_RESULTS*2+1) as NativeToolEventRow[];
      const runEnded=hostTimestamp(performanceRow.ended_at)!==null;
      const native_tool_reconciliation=nativeToolSummary(nativeEvents,runEnded);
      const assessment=assess(ordered,true,complete);
      if (performance.review_suggested) assessment.domains.performance={
        state:"review_signal",reason:"long_completed_run",observed_count:1,
        next_safe_step:"inspect native run stages and output; repeated thinking is not established by token counts"};
      else if(performance.state==="complete") assessment.domains.performance={
        state:"measured",reason:"advisory_thresholds_not_met",observed_count:1,
        next_safe_step:"metrics observed below advisory thresholds; no task-success or latency-quality conclusion"};
      recent_runs.push({run_id,status:rows.length?"observed":"no_tool_results_observed",
        observed_results:rows.length,complete,signals:ordered,omitted_signals:omitted,
        precomputed_system_assessment_deliveries,performance,assessment,
        native_tool_reconciliation});
    }
    const retainedSignals=recent_runs.flatMap(r=>r.signals);
    const summary={
      performance_review_runs:recent_runs.filter(r=>r.performance.review_suggested).length,
      runs_examined:recent_runs.length,
      tool_results_examined:recent_runs.reduce((n,r)=>n+Math.min(HISTORY_TOOL_RESULTS,r.observed_results),0),
      denials_observed:retainedSignals.filter(x=>x.outcome==="denied").length,
      errors_observed:retainedSignals.filter(x=>x.outcome==="error").length,
      precomputed_system_assessment_deliveries:recent_runs.reduce(
        (n,r)=>n+r.precomputed_system_assessment_deliveries,0),
      partial_results_observed:retainedSignals.filter(x=>x.reason_code==="partial_result").length,
      coverage_complete:history_complete && recent_runs.every(r=>r.complete && r.omitted_signals===0),
    };
    return {status:"ok" as const,evidence_basis:"persisted_native_host_trajectory",
      scope:"same_native_agent_session_key_session_id",authority_effect:"none",
      changed:"nothing",history_complete,summary,recent_runs,latest_issue:latest_issue??latest_signal,
      limits:{max_runs:HISTORY_RUNS,max_tool_results_per_run:HISTORY_TOOL_RESULTS,
        max_native_tool_events_per_run:HISTORY_TOOL_RESULTS*2,
        max_signals_per_run:HISTORY_SIGNALS},
      limitations:"Host call/result envelopes with bounded native event counts and completed model-run timing only. Neither hidden reasoning nor original-task success or execution authorization is inferred. A failure without structured status does not independently establish a pre-tool schema refusal. Event visibility may lag during an active run. No private arguments or free-text errors returned."};
  } catch {
    return storedUnavailable("persisted_diagnostics_unavailable");
  }
}

/** Main's native OpenClaw database is fixed by the trusted authority root,
 * never selected from a model parameter, and opened without write capability. */
export function readPersistedSessionDiagnostics(authorityRoot:string,c:SessionContext){
  if (c.agentId!=="main") return storedUnavailable("unsupported_agent_identity");
  let db:DatabaseSync|undefined;
  try {
    realpathSync(authorityRoot); // Validate the host-selected owner root, not a store locator.
    // The profile state is selected by OpenClaw, never from owner workspace.
    const stateRoot=openClawStateDir();
    if(!stateRoot)return storedUnavailable("native_state_dir_invalid");
    const stateDir=realpathSync(stateRoot);
    if(stateDir!==stateRoot)
      return storedUnavailable("native_store_security_unestablished");
    const path=resolve(stateDir,"agents/main/agent/openclaw-agent.sqlite");
    const info=lstatSync(path);
    if (!info.isFile() || info.isSymbolicLink() || (info.mode & 0o077)!==0 ||
        realpathSync(path)!==path) return storedUnavailable("native_store_security_unestablished");
    db=new DatabaseSync(path,{readOnly:true});
    db.exec("PRAGMA query_only=ON");
    return recoverSessionDiagnosticsFromStore(db,c);
  } catch {
    return storedUnavailable("native_store_unavailable");
  } finally {try{db?.close();}catch{/* read-only cleanup */}}
}
