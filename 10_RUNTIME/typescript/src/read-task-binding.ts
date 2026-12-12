/** R1c: host-owned request-to-tool-call binding. Not a general natural-language authority engine.
 * Only exact owner imperatives are admitted; all other prompts are unresolved.
 * No token, owner claim or path supplied by a tool argument can establish scope.
 */
import { createHash, type Hash } from "node:crypto";
import { realpathSync } from "node:fs";
import { isDeepStrictEqual } from "node:util";
import { isAbsolute, normalize, sep } from "node:path";
import { readScopeDecision, type ReadScopeIntent as Intent } from "./read-resource-policy.js";

type Run = { agentId?: string; runId?: string; sessionKey?: string; sessionId?: string; workspaceDir?: string };
type Prompt = { currentUserMessage?: string; currentUserMessageId?: string };
type ToolEvent = { toolName?: string; params?: unknown; toolCallId?: string };
type ScriptReadPlan = {id:string; cwd:string; argv:string[]; scriptPath?:string; scriptSha256?:string; readFiles:string[]};
type SourceScope = { operationId:string; scriptPath:string; scriptSha256:string; files:readonly string[] };
type StartedSourceRead = {identity:string;sessionKey:string;sessionId:string;path:string;
  offset:number;limit:number;requestedSnapshot?:string;expires:number};
type SourceProgress = {snapshot:string;size:number;nextOffset:number;hash:Hash};
// File admission is intentionally independent of request language.
// The current kernel reads only the operator-approved project root.
// External resource grants are a separate host integration concern.
type ServerIntent = { operation: "safeautonomy_listener_owner" | "safeautonomy_proc_info" | "safeautonomy_http_probe"; host: string; port?: number; pid?: number; path?: string };
type CapabilityIntent = { resource: string; operation: string };
type CanonicalSectionIntent = { sectionId: string };
type CanonicalIndexIntent = {domain:string};
type Admission = {
  identity: string;
  owner: boolean;
  canonicalReady: boolean;
  originHash?: string;
  observedHash?: string;
  messageId?: string;
  intent?: Intent;
  canonicalSectionIntent?: CanonicalSectionIntent;
  canonicalIndexQuery?:CanonicalIndexIntent;
  sourceScope?: SourceScope;
  serverIntent?: ServerIntent;
  capabilityQuery?: CapabilityIntent;
  capabilityUsed?: boolean;
  /** Sticky host-observed prompt/message mismatch; never identifies its cause. */
  interruptedByPromptMismatch: boolean;
  invalid: boolean;
};
type Ticket = { identity: string; tool: string; params: unknown; sessionKey: string; sessionId: string; expires: number };
type Execution = Run & { assertInvocationCurrent?: () => void };
type StartedListing = { identity: string; sessionKey: string; sessionId: string;
  path: string; offset: number; limit: number; requestedSnapshot?: string; expires: number };
type ListedFiles = { snapshot: string; paths: Set<string> };
type StartedListener = { identity: string; sessionKey: string; sessionId: string; host: string; port: number; expires: number };
type ProcessIdentity = Readonly<{ boot_id: string; starttime_ticks: string }>;
type ObservedListener = { host: string; port: number; pid: number; expires: number; identity: ProcessIdentity };


const REMOTE = new Set(["safeautonomy_listener_owner", "safeautonomy_proc_info", "safeautonomy_http_probe"]);
const BOUND = new Set(["safeautonomy_read", "safeautonomy_files", ...REMOTE]);
const RECORDERS = new Set(["safeautonomy_learning_candidate_record", "safeautonomy_remark_record"]);
const DENY = (reason: string) => ({ block: true as const, blockReason: reason });
const MAX_TEXT = 4096;
const TICKET_MS = 10 * 60_000;
const LISTENER_OBSERVATION_MS = 120_000;
const hash = (text: string) => createHash("sha256").update(text, "utf8").digest("hex");

/** P4-B2: bounded host-captured intent for a registered canonical section.
 * Unlike P4-B, exact WHOLE USER MESSAGE wording is not used as an access rule:
 * a named canonical section + an affirmative read objective are both required.
 * This function only parses the ORIGINAL host-owned user message and is not
 * an authority oracle, incident fact checker or natural language reasoner.
 * Allowed section IDs are injected by an audited host policy registry, never
 * by the acting model or a retrieved document.
 */
export function explicitCanonicalSectionIntent(
  text: unknown, allowedSectionIds: readonly string[] = []
): CanonicalSectionIntent | undefined {
  // A standalone technical directive is independent of user prose language.
  // Never derive an authority-bearing section read from translated keywords.
  if (typeof text !== "string" || text.length > 256 || !Array.isArray(allowedSectionIds)) return;
  const match = /^section:([a-z][a-z0-9_]*\.[a-z][a-z0-9_.]*)$/u.exec(text.trim());
  if (!match || !allowedSectionIds.includes(match[1])) return;
  return {sectionId:match[1]};
}

/** Strict standalone technical diagnostics, independent of prompt language.
 * The host's allowedHosts list and exact native final call remain mandatory.
 * This is a capability gate, not authorization or conversational NLP.
 */
function explicitServerDiagnosticIntent(text: unknown, allowedHosts: readonly string[]): ServerIntent | undefined {
  if (allowedHosts.length === 0 || typeof text !== "string" || text.length > MAX_TEXT ||
      /[\r\n\0]/.test(text)) return;
  const value = text.trim();
  const hostToken = "([A-Za-z0-9_.-]{1,255})";
  const numberToken = "([1-9][0-9]{0,9})";
  const checks: Array<{regex: RegExp;operation: ServerIntent["operation"]}> = [
    {regex: new RegExp("^remote-listener " + hostToken + " " + numberToken + "$", "u"),
     operation:"safeautonomy_listener_owner"},
    {regex: new RegExp("^remote-process " + hostToken + " " + numberToken + "$", "u"),
     operation:"safeautonomy_proc_info"},
    {regex: new RegExp("^remote-http " + hostToken + " " + numberToken + " (\\/[A-Za-z0-9._~%/-]{0,511})$", "u"),
     operation:"safeautonomy_http_probe"},
  ];
  for (const {regex,operation} of checks) {
    const match = regex.exec(value);
    if (!match || !allowedHosts.includes(match[1])) continue;
    const number = Number(match[2]);
    const max = operation === "safeautonomy_proc_info" ? 2_147_483_647 : 65535;
    if (!Number.isInteger(number) || number < 1 || number > max) return;
    if (operation === "safeautonomy_proc_info") return {operation,host:match[1],pid:number};
    if (operation === "safeautonomy_listener_owner") return {operation,host:match[1],port:number};
    return {operation,host:match[1],port:number,path:match[3]};
  }
}

function matchesServerCall(intent: ServerIntent | undefined, tool: string | undefined, params: unknown): boolean {
  if (!intent || tool !== intent.operation || !params || typeof params !== "object" || Array.isArray(params)) return false;
  const expected = intent.operation === "safeautonomy_proc_info" ? {host:intent.host,pid:intent.pid}
    : intent.operation === "safeautonomy_listener_owner" ? {host:intent.host,port:intent.port}
    : {host:intent.host,port:intent.port,path:intent.path};
  return isDeepStrictEqual(params, expected);
}

/** Reuse operator-registered plan as the only source of a read target.
 * Scope derives from the host configuration AND one exact owner task.
 * Reading source is not permission to execute the plan.
 */
function registeredSourceForTask(text: unknown, plans: readonly ScriptReadPlan[]): SourceScope | undefined {
  if (typeof text !== "string" || text.length > MAX_TEXT || /[\r\0]/.test(text)) return;
  const cwdLine = text.match(/^Working directory for this maintenance request: (\/[^\n]+)$/mu);
  if (!cwdLine || !isAbsolute(cwdLine[1]) || normalize(cwdLine[1]) !== cwdLine[1]) return;
  const matched = plans.filter(p => {
    if (p.cwd !== cwdLine[1] || !p.scriptPath || !p.scriptSha256 ||
        !/^[a-f0-9]{64}$/.test(p.scriptSha256) ||
        !/^[a-z][a-z0-9_-]{1,63}$/.test(p.id) ||
        !isAbsolute(p.scriptPath) || normalize(p.scriptPath) !== p.scriptPath ||
        !p.scriptPath.startsWith(p.cwd + sep) ||
        !Array.isArray(p.readFiles) || !p.readFiles.includes(p.scriptPath) ||
        !p.readFiles.every(path => typeof path === "string" && isAbsolute(path) &&
          normalize(path) === path && path.startsWith(p.cwd + sep)) ||
        !Array.isArray(p.argv) || !p.argv.length) return false;
    const cmd = "python3 " + p.argv.join(" ");
    return text.split("\n").some(line => line.trim() === cmd) &&
      (p.argv[0] === p.scriptPath || p.scriptPath === p.cwd + sep + p.argv[0]);
  });
  if (matched.length !== 1) return;
  const p = matched[0];
  return {operationId:p.id,scriptPath:p.scriptPath!,scriptSha256:p.scriptSha256!,
    files:[...new Set(p.readFiles)]};
}

/** Single host-side read-scope decision, independent of user wording.
 * Apply before tool-call admission AND at the final executor boundary.
 */
function allowedServerStep(intent: ServerIntent | undefined, tool: string | undefined,
  params: unknown, observed?: ObservedListener): boolean {
  if (matchesServerCall(intent,tool,params)) return true;
  if (intent?.operation !== "safeautonomy_listener_owner" ||
      tool !== "safeautonomy_proc_info" || !observed ||
      observed.expires <= Date.now() || observed.host !== intent.host ||
      observed.port !== intent.port) return false;
  return isDeepStrictEqual(params, {host:intent.host,pid:observed.pid});
}

function key(ctx: Run): string | undefined {
  if (ctx.agentId !== "main" || !ctx.runId || !ctx.sessionKey || !ctx.sessionId) return;
  return JSON.stringify([ctx.agentId, ctx.runId, ctx.sessionKey, ctx.sessionId]);
}

/** In-memory/run-scoped, without persistent grants or logged message contents.
 * Native before_agent_run carries the host-owned prompt AND host-owned owner bit.
 * Actual OpenClaw ordering may place before_prompt_build before or after it;
 * neither an absent message ID nor the order is an implicit denial/grant.
 */
export class ReadTaskBinding {
  constructor(private readonly allowedHosts: readonly string[] = [],
              private readonly approvedProjectReadRoot?: string,
              private readonly approvedCandidatesReadRoot?: string,
               private readonly scriptReadPlans: readonly ScriptReadPlan[] = [],
               private readonly allowedCanonicalSections: readonly string[] = [],
               private readonly recorderAuthorityRoot?: string) {}
  /** Authenticated operator configuration only; never inferred from model content. */
  approvedProjectRoot(): string | undefined {
    const root = this.approvedProjectReadRoot;
    return typeof root === "string" && root.length > 0 && root.length <= 4096 &&
      isAbsolute(root) && normalize(root) === root &&
      !/[\x00-\x1f\x7f]/.test(root) ? root : undefined;
  }
  admittedSourceScope(ctx: Run): SourceScope | undefined {
    const identity = key(ctx);
    const admission = identity ? this.turns.get(identity) : undefined;
    return admission?.owner && admission.canonicalReady && !admission.invalid
      ? admission.sourceScope : undefined;
  }
  /** Display only; model-visible paths and labels are never an authorization. */
  registeredScopeHint(text: unknown): SourceScope | undefined {
    return registeredSourceForTask(text, this.scriptReadPlans);
  }
  approvedCandidatesRoot(): string | undefined {
    const path = this.approvedCandidatesReadRoot;
    return typeof path === "string" && path.length > 0 && path.length <= 4096 &&
      isAbsolute(path) && normalize(path) === path &&
      path.endsWith("/09_SELF_LEARNING/CANDIDATES") &&
      !/[\x00-\x1f\x7f]/.test(path) ? path : undefined;
  }
  private readonly turns = new Map<string, Admission>();
  private readonly pending = new Map<string, Ticket>();
  private readonly consumedRecorderCalls = new Map<string, Set<string>>();
  // A final native executor consumes the one-use section ticket FIRST.
  // This second, one-use delivery permit can only be issued by that
  // final executor check; never from model-supplied params.
  /** Authenticated owner run and CORE; no model-origin values. */
  admittedCanonicalRun(ctx:Run):boolean{
    const id=key(ctx),a=id?this.turns.get(id):undefined;
    return !!(a?.owner&&a.canonicalReady&&a.originHash&&!a.invalid);
  }
  /** Host-only, non-authoritative booleans for investigating a failed context admission.
   * No caller-supplied data, source text, hashes, or new capability is returned.
   */
  inspectCanonicalRunAdmission(ctx:Run) {
    const id=key(ctx),a=id?this.turns.get(id):undefined;
    return {
      identity_present:!!id, admission_present:!!a,
      owner_verified:a?.owner===true, canonical_ready:a?.canonicalReady===true,
      original_prompt_present:!!a?.originHash,
      observed_prompt_present:!!a?.observedHash,
      prompt_hashes_match:!!a?.originHash && a.originHash===a.observedHash,
      interrupted_by_prompt_mismatch:a?.interruptedByPromptMismatch===true,
      invalid:a?.invalid===true,
    };
  }
  admittedCanonicalIndexDomain(ctx:Run):string|undefined{
    const id=key(ctx),a=id?this.turns.get(id):undefined;
    // The validated source-registry domain is informational, not permission.
    return a?.owner&&a.canonicalReady&&a.originHash&&!a.invalid
      ?a.canonicalIndexQuery?.domain:undefined;
  }
  admittedCanonicalCapability(ctx:Run):CapabilityIntent|undefined{
    const id=key(ctx),a=id?this.turns.get(id):undefined;
    // Informational query only: native bound owner run, not authority from model.
    return a?.owner&&a.canonicalReady&&a.originHash&&!a.invalid&&a.capabilityUsed
      ?a.capabilityQuery:undefined;
  }
  private readonly confirmedCanonical = new Map<string, {
    identity:string;sectionId:string;sessionKey:string;sessionId:string;expires:number
  }>();
  private readonly startedListings = new Map<string, StartedListing>();
  private readonly observedFiles = new Map<string, ListedFiles>();
  private readonly startedSourceReads = new Map<string, StartedSourceRead>();
  private readonly sourceProgress = new Map<string, SourceProgress>();
  private readonly sourceVerified = new Map<string, string>();
  private readonly startedListeners = new Map<string, StartedListener>();
  private readonly observedListeners = new Map<string, ObservedListener>();
  private readonly dispatchedProcessIdentity = new Map<string, {
    owner: string; identity: ProcessIdentity }>();

  private revoke(identity: string) {
    for (const [id, ticket] of this.pending)
      if (ticket.identity === identity) this.pending.delete(id);
    for (const [id, grant] of this.confirmedCanonical)
      if (grant.identity === identity) this.confirmedCanonical.delete(id);
    for (const [id, started] of this.startedListings)
      if (started.identity === identity) this.startedListings.delete(id);
    this.observedFiles.delete(identity);
    for (const [id, started] of this.startedSourceReads)
      if (started.identity === identity) this.startedSourceReads.delete(id);
    this.sourceProgress.delete(identity);
    this.sourceVerified.delete(identity);
    for (const [id, started] of this.startedListeners)
      if (started.identity === identity) this.startedListeners.delete(id);
    this.observedListeners.delete(identity);
    // Do not forget spent recorder calls on prompt rebuild; the run remains active.
    for (const [callId, value] of this.dispatchedProcessIdentity)
      if (value.owner === identity) this.dispatchedProcessIdentity.delete(callId);
  }

  beforeAgentRun(event: { prompt?: string; senderIsOwner?: boolean }, ctx: Run) {
    const identity = key(ctx);
    if (!identity) return;
    const previous = this.turns.get(identity);
    this.revoke(identity);
    const originHash = typeof event.prompt === "string" ? hash(event.prompt) : undefined;
    const mismatch = (!!previous?.originHash && previous.originHash !== originHash) ||
      (!!previous?.observedHash && previous.observedHash !== originHash);
    const interruptedByPromptMismatch=previous?.interruptedByPromptMismatch===true || mismatch;
    const invalid = previous?.invalid === true || interruptedByPromptMismatch;
    const owner = event.senderIsOwner === true;
    const sourceScope = owner && !invalid
      ? registeredSourceForTask(event.prompt, this.scriptReadPlans) : undefined;
    // Evaluate the host-owned typed section directive only once per owner
    // turn; using its result also prevents two independent answers for routing
    // and canonical section admission.
    const canonicalSectionIntent = owner && !invalid
      ? explicitCanonicalSectionIntent(event.prompt, this.allowedCanonicalSections) : undefined;
    const projectRoot = owner && !invalid ? this.approvedProjectRoot() : undefined;
    this.turns.set(identity, {
      identity, owner, canonicalReady: previous?.canonicalReady === true,
      originHash, observedHash: previous?.observedHash, messageId: previous?.messageId,
      intent: owner && !invalid && !canonicalSectionIntent &&
        typeof event.prompt === "string" && event.prompt.trim().length > 0 && projectRoot
          ? {operation:"safeautonomy_files" as const,
             scope:"operator_project_read" as const,path:projectRoot,
             candidateRoot:this.approvedCandidatesRoot()}
          : undefined,
      canonicalIndexQuery: undefined, // Assigned only after checking the trusted registry.
      canonicalSectionIntent,
      sourceScope,
      serverIntent: owner && !invalid ? explicitServerDiagnosticIntent(event.prompt, this.allowedHosts) : undefined,
      capabilityQuery: undefined, // Set only by a bounded, informational native tool call.
      capabilityUsed: previous?.capabilityUsed === true,
      interruptedByPromptMismatch,
      invalid,
    });
  }

  /** Only readiness and optional contradiction checks are taken from the prompt hook.
   * The prompt hook itself never grants an operation or target path. Missing
   * currentUserMessageId is valid for native main runs: runId is the admission key.
   */
  beforePromptBuild(event: Prompt, ctx: Run, canonicalReady: boolean) {
    const identity = key(ctx);
    if (!identity) return;
    const previous = this.turns.get(identity);
    this.revoke(identity);
    const observedHash = typeof event.currentUserMessage === "string"
      ? hash(event.currentUserMessage) : undefined;
    const mismatch =
      (!!previous?.originHash && !!observedHash && previous.originHash !== observedHash) ||
      (!!previous?.observedHash && !!observedHash && previous.observedHash !== observedHash) ||
      (!!previous?.messageId && !!event.currentUserMessageId &&
       previous.messageId !== event.currentUserMessageId);
    // A host-generated continuation may explain the mismatch, but its text
    // is NOT trusted evidence that old owner permissions should survive.
    const interruptedByPromptMismatch=previous?.interruptedByPromptMismatch===true || mismatch;
    const invalid=previous?.invalid===true || interruptedByPromptMismatch;
    this.turns.set(identity, {
      identity, owner: previous?.owner === true, canonicalReady: canonicalReady === true,
      originHash: previous?.originHash, observedHash: observedHash ?? previous?.observedHash,
      messageId: event.currentUserMessageId ?? previous?.messageId,
      intent: invalid ? undefined : previous?.intent,
      canonicalSectionIntent: invalid ? undefined : previous?.canonicalSectionIntent,
      canonicalIndexQuery: invalid ? undefined : previous?.canonicalIndexQuery,
      sourceScope: invalid ? undefined : previous?.sourceScope,
      serverIntent: invalid ? undefined : previous?.serverIntent,
      capabilityQuery: invalid ? undefined : previous?.capabilityQuery,
      capabilityUsed: previous?.capabilityUsed === true,
      interruptedByPromptMismatch,
      invalid,
    });
  }

  /** Model visibility only, never a grant. Prompt construction may precede
   * before_agent_run. For a host-supplied current user message, use ONLY the
   * standalone technical remote command as a possibility test, not proof of owner
   * authority. CLI hosts may omit currentUserMessage: only local user-origin
   * turns without a channel may fall back to the host's turn prompt.
   * Missing, nonuser or contradictory provenance leaves all tools visible.
   * The later host read binding and executor gates remain mandatory.
   */
  narrowUnadmittedServerTools(ctx: Run, hostAllowed: readonly string[] | undefined,
      currentUserMessage?: unknown, turnPrompt?: unknown): string[] | undefined {
    const identity = key(ctx);
    if (!identity || !Array.isArray(hostAllowed)) return;
    const admission = this.turns.get(identity);
    if (admission?.invalid || (admission && !admission.canonicalReady)) return;
    if (admission?.originHash) {
      if (admission.serverIntent) return;
    } else {
      const source = ctx as Run & {trigger?: string; channel?: string; channelId?: string;
        messageProvider?: string};
      const directLocalUser = source.trigger === "user" &&
        !source.channel && !source.channelId && !source.messageProvider;
      const message = typeof currentUserMessage === "string" ? currentUserMessage
        : directLocalUser ? turnPrompt : undefined;
      if (typeof message !== "string" || !message.trim() ||
          message.length > MAX_TEXT ||
          (admission?.observedHash && admission.observedHash !== hash(message)))
        return;
      // Only test whether the existing typed remote gate COULD match.
      // A matching string never grants or imports executable authority.
      if (explicitServerDiagnosticIntent(message, this.allowedHosts)) return;
    }
    const narrowed = hostAllowed.filter(name => !REMOTE.has(name));
    return narrowed.length < hostAllowed.length ? narrowed : undefined;
  }

  /** Native-owned source witness, never model text or mere read intent. */
  verifiedSourceForExecution(operationId: string, ctx: Run): boolean {
    const identity = key(ctx);
    const a = identity ? this.turns.get(identity) : undefined;
    return !!identity && a?.owner === true && a.canonicalReady === true &&
      !!a.originHash && !a.invalid && a.sourceScope?.operationId === operationId &&
      this.sourceVerified.get(identity) === a.sourceScope.scriptSha256;
  }

  /** Observe bounded bytes returned by the actually called, owned read adapter.
   * All pieces must be contiguous under one filesystem snapshot, then hash
   * exactly to the operator-pinned source digest. Not an authority or ADM grant.
   */
  recordSourceRead(toolCallId: string, result: unknown, ctx: Execution) {
    const started = this.startedSourceReads.get(toolCallId);
    this.startedSourceReads.delete(toolCallId);
    if (!started) return;
    const identity = started.identity;
    const invalidate = () => {
      this.sourceProgress.delete(identity);
      this.sourceVerified.delete(identity);
    };
    const a = this.turns.get(identity), scope = a?.sourceScope;
    if (ctx.agentId !== "main" || ctx.sessionKey !== started.sessionKey ||
        ctx.sessionId !== started.sessionId || started.expires < Date.now() ||
        typeof ctx.assertInvocationCurrent !== "function" ||
        !a?.owner || !a.canonicalReady || !a.originHash || a.invalid ||
        !scope || scope.scriptPath !== started.path) { invalidate(); return; }
    try { ctx.assertInvocationCurrent(); } catch { invalidate(); return; }
    const outer = result && typeof result === "object" && !Array.isArray(result)
      ? (result as {details?: unknown}).details : undefined;
    if (!outer || typeof outer !== "object" || Array.isArray(outer)) { invalidate(); return; }
    const d = outer as Record<string, unknown>;
    const offset = started.offset, length = d.bytes_read;
    const size = d.size_bytes, snapshot = d.snapshot;
    const encoding = d.encoding, content = d.content;
    if (!Number.isSafeInteger(size) || (size as number) < 0 ||
        !Number.isSafeInteger(length) || (length as number) < 0 ||
        (length as number) > started.limit ||
        d.path !== scope.scriptPath || d.offset !== offset ||
        typeof snapshot !== "string" || !/^[a-f0-9]{64}$/.test(snapshot) ||
        (started.requestedSnapshot && snapshot !== started.requestedSnapshot) ||
        (encoding !== "utf8" && encoding !== "base64") ||
        typeof content !== "string" ||
        (encoding === "base64" &&
         !/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(content)) ||
        (d.status !== "ok" && d.status !== "partial") ||
        typeof d.complete !== "boolean" || typeof d.eof !== "boolean") {
      invalidate(); return;
    }
    const buf = Buffer.from(content, encoding as BufferEncoding);
    const end = offset + (length as number);
    if (buf.length !== length || end > (size as number) ||
        d.eof !== (end === size) ||
        d.complete !== (offset === 0 && d.eof === true) ||
        d.status !== (d.complete ? "ok" : "partial") ||
        d.next_offset !== (d.eof ? null : end)) {
      invalidate(); return;
    }
    const prior = offset === 0 ? undefined : this.sourceProgress.get(identity);
    if (offset > 0 && (!prior || prior.nextOffset !== offset ||
        prior.size !== size || prior.snapshot !== snapshot)) { invalidate(); return; }
    const hasher = prior?.hash ?? createHash("sha256");
    hasher.update(buf);
    this.sourceVerified.delete(identity);
    if (d.eof) {
      this.sourceProgress.delete(identity);
      if (hasher.digest("hex") === scope.scriptSha256)
        this.sourceVerified.set(identity, scope.scriptSha256);
      return;
    }
    if (end <= offset) { invalidate(); return; }
    this.sourceProgress.set(identity, {snapshot:snapshot as string,
      size:size as number,nextOffset:end,hash:hasher});
  }

  /** Script execution must match the exact owner/run-bound registered plan.
   * This checks task identity only. It never establishes effect admissibility
   * or supplies the separate native Human Execution Confirmation.
   */
  executionScopeDecision(event: ToolEvent, ctx: Run) {
    if (event.toolName !== "safeautonomy_execute") return;
    const params = event.params;
    const requested = params && typeof params === "object" && !Array.isArray(params)
      ? (params as {operation_id?: unknown}).operation_id : undefined;
    if (typeof requested !== "string" ||
        !this.scriptReadPlans.some(p => p.id === requested && p.scriptPath)) return;
    const identity = key(ctx);
    const admission = identity ? this.turns.get(identity) : undefined;
    if (!admission?.owner || !admission.canonicalReady ||
        !admission.originHash || admission.invalid ||
        admission.sourceScope?.operationId !== requested)
      return DENY("safeautonomy_task_execution_plan_mismatch");
    if (!this.verifiedSourceForExecution(requested, ctx))
      return DENY("safeautonomy_source_read_not_verified");
  }

  beforeToolCall(event: ToolEvent, ctx: Run) {
    const identity = key(ctx);
    const admission = identity ? this.turns.get(identity) : undefined;
    // Fail closed with an actionable reason after any same-run prompt change.
    // Do not classify the cause as a provider socket failure without native evidence.
    if(admission?.interruptedByPromptMismatch &&
       event.toolName?.startsWith("safeautonomy_"))
      return DENY("safeautonomy_run_interrupted_by_continuation_or_prompt_change");
    // A canonical-section user request is not a blanket authorization to
    // change tools, access physical paths, or invoke a different context mode.
    if (admission?.canonicalSectionIntent && event.toolName !== "safeautonomy_context")
      return DENY("safeautonomy_canonical_section_only");
    // Recorder writes have their own HOST-BOUND one-use ticket, separate from
    // readScopeDecision. No model-provided approval or path can mint this ticket.
    if (RECORDERS.has(event.toolName ?? "")) {
      if (!identity || !admission?.owner || !admission.canonicalReady ||
          !admission.originHash || admission.invalid ||
          !event.toolCallId || !ctx.sessionKey || !ctx.sessionId ||
          this.pending.has(event.toolCallId) ||
          this.consumedRecorderCalls.get(identity)?.has(event.toolCallId))
        return DENY("safeautonomy_recorder_host_scope_unestablished");
      let snapshot: unknown;
      try { snapshot=structuredClone(event.params); }
      catch {return DENY("safeautonomy_recorder_invalid_arguments");}
      this.pending.set(event.toolCallId,{
        identity, tool:event.toolName!, params:snapshot,
        sessionKey:ctx.sessionKey, sessionId:ctx.sessionId,
        expires:Date.now()+TICKET_MS,
      });
      return;
    }
    // Capability lookup is read-only metadata about already registered tools.
    // It confers no filesystem, server or execution authority, so neither
    // owner language nor phrasing belongs in this host-side decision.
    // Unlike file/section reads, only a current authenticated owner run and
    // one strictly typed capability query are required.
    if (event.toolName === "safeautonomy_context" &&
        event.params && typeof event.params === "object" &&
        !Array.isArray(event.params) &&
        (Object.hasOwn(event.params,"capability") ||
         (event.params as {mode?:unknown}).mode === "capability")) {
      const request=event.params as Record<string,unknown>;
      const raw=request.capability;
      const cap=raw && typeof raw==="object" && !Array.isArray(raw)
        ?raw as Record<string,unknown>:undefined;
      const idPattern=/^[a-z][a-z0-9_]{0,63}$/u;
      const validQuery=Object.keys(request).length===2 &&
        request.mode==="capability" && cap &&
        Object.keys(cap).length===2 &&
        typeof cap.resource==="string" && idPattern.test(cap.resource) &&
        typeof cap.operation==="string" && idPattern.test(cap.operation);
      if(!identity || !admission?.owner || !admission.canonicalReady ||
         !admission.originHash || admission.invalid ||
         !!admission.canonicalSectionIntent || !!admission.canonicalIndexQuery ||
         admission.capabilityUsed === true || !event.toolCallId ||
         !validQuery)
        return DENY("safeautonomy_capability_query_scope_unestablished");
      // Store the exact typed request for the native context adapter to
      // verify before answering, without elevating any action permission.
      admission.capabilityQuery={resource:cap!.resource as string,
        operation:cap!.operation as string};
      admission.capabilityUsed=true;
    }
    // A canonical section is a distinct model read class, never an alias
    // for filesystem read or legacy task/detail. Only the original host-owned
    // direct-reference intent may admit this exact canonical section.
    if (event.toolName === "safeautonomy_context") {
      const p = event.params && typeof event.params === "object" &&
        !Array.isArray(event.params) ? event.params as Record<string,unknown> : undefined;
      if (admission?.canonicalSectionIntent || p?.mode === "section" ||
          (p && Object.hasOwn(p,"section_id"))) {
        if (!identity || !admission?.owner || !admission.canonicalReady ||
            !admission.originHash || admission.invalid || !admission.canonicalSectionIntent ||
            !p || Object.keys(p).length !== 2 || p.mode !== "section" ||
            p.section_id !== admission.canonicalSectionIntent.sectionId)
          return DENY("safeautonomy_canonical_section_scope_unestablished");
        if (!event.toolCallId || this.pending.has(event.toolCallId))
          return DENY("safeautonomy_canonical_section_tool_identity_unavailable");
        this.pending.set(event.toolCallId,{
          identity,tool:"safeautonomy_context",params:structuredClone(p),
          sessionKey:ctx.sessionKey!,sessionId:ctx.sessionId!,
          expires:Date.now()+TICKET_MS});
        return;
      }
    }
    // Canonical index is a bounded listing of host-registered section IDs.
    // The model selects the domain in any language; the host checks that it
    // exists in the audited registry. No section body or tool authority granted.
    if(event.toolName==="safeautonomy_context" &&
       event.params && typeof event.params==="object" && !Array.isArray(event.params)){
      const p=event.params as Record<string,unknown>;
      if(p.mode==="index"){
        const domain=p.domain;
        const matching=typeof domain==="string" &&
          /^[a-z][a-z0-9_]{0,63}$/.test(domain) &&
          this.allowedCanonicalSections.some(id=>id.startsWith(domain+"."));
        if(!identity || !admission?.owner || !admission.canonicalReady ||
           !admission.originHash || admission.invalid ||
           !!admission.canonicalSectionIntent || admission.capabilityUsed ||
           Object.keys(p).length!==2 || !matching ||
           (admission.canonicalIndexQuery && admission.canonicalIndexQuery.domain!==domain))
          return DENY("safeautonomy_index_host_registry_scope_denied");
        admission.canonicalIndexQuery={domain:domain as string};
      }
    }
    if (!BOUND.has(event.toolName ?? "")) return;
    if (!identity || !admission?.owner || !admission.canonicalReady ||
        !admission.originHash || admission.invalid ||
        !(REMOTE.has(event.toolName ?? "") ? admission.serverIntent : admission.intent || admission.sourceScope))
      return DENY("safeautonomy_task_read_scope_unestablished");
    if (REMOTE.has(event.toolName ?? "")) {
      if (!allowedServerStep(admission.serverIntent, event.toolName, event.params,
          this.observedListeners.get(identity)))
        return DENY("safeautonomy_server_task_scope_mismatch");
    } else {
      const reason = readScopeDecision(admission.intent, event.toolName, event.params,
        this.observedFiles.get(identity), admission.sourceScope);
      if (reason) return DENY(reason);
    }
    // An observed PID may reserve one derived process inspection only:
    // another parallel proposal cannot claim the same observation before
    // the first ticket reaches the final v2 executor.
    if (event.toolName === "safeautonomy_proc_info" &&
        admission.serverIntent?.operation === "safeautonomy_listener_owner" &&
        [...this.pending.values()].some(t =>
          t.identity === identity && t.tool === "safeautonomy_proc_info"))
      return DENY("safeautonomy_process_observation_already_reserved");
    if (!event.toolCallId || this.pending.has(event.toolCallId) ||
        this.startedListings.has(event.toolCallId) ||
        this.startedListeners.has(event.toolCallId) ||
        this.startedSourceReads.has(event.toolCallId))
      return DENY("safeautonomy_tool_call_identity_unavailable");
    let params: unknown;
    try { params = structuredClone(event.params); } catch { return DENY("safeautonomy_invalid_call_arguments"); }
    this.pending.set(event.toolCallId, { identity, tool: event.toolName!,
      params, sessionKey: ctx.sessionKey!, sessionId: ctx.sessionId!, expires: Date.now() + TICKET_MS });
  }

  /** The final recorder boundary is independent of read/section scope.
   * Verify one-use host-issued ticket, owner, core, exact args and native v2
   * liveness. Never permit a different workspace, even if its user asks.
   */
  consumeRecorder(tool:string, callId:string, finalParams:unknown, ctx:Execution):string|undefined {
    if (!RECORDERS.has(tool)) return "safeautonomy_recorder_unknown_tool";
    const ticket=this.pending.get(callId);
    this.pending.delete(callId);
    const admission=ticket?this.turns.get(ticket.identity):undefined;
    if(!ticket || ticket.tool!==tool || ctx.agentId!=="main" ||
       (ctx.runId!==undefined && key(ctx)!==ticket.identity) ||
       ctx.sessionKey!==ticket.sessionKey || ctx.sessionId!==ticket.sessionId ||
       ticket.expires<Date.now() || !isDeepStrictEqual(ticket.params,finalParams) ||
       !admission?.owner || !admission.canonicalReady ||
       !admission.originHash || admission.invalid ||
       this.consumedRecorderCalls.get(ticket.identity)?.has(callId))
      return "safeautonomy_recorder_final_scope_denied";
    // The plugin configuration is the authoritative root, NOT tool arguments.
    try {
      if (!this.recorderAuthorityRoot || !ctx.workspaceDir ||
          realpathSync(ctx.workspaceDir)!==realpathSync(this.recorderAuthorityRoot))
        return "safeautonomy_recorder_workspace_mismatch";
    }catch{return "safeautonomy_recorder_workspace_mismatch";}
    if(typeof ctx.assertInvocationCurrent!=="function")
      return "safeautonomy_recorder_native_fence_missing";
    try{ctx.assertInvocationCurrent();}
    catch{return "safeautonomy_recorder_invocation_not_current";}
    let spent=this.consumedRecorderCalls.get(ticket.identity);
    if(!spent){spent=new Set();this.consumedRecorderCalls.set(ticket.identity,spent);}
    spent.add(callId);
    return;
  }

  /** P4-B candidate: executor-side one-shot recheck; future P4-C must
   * actually invoke this method before every native canonical section read.
   * A before_tool_call hook alone is not an adequate enforcement boundary.
   */
  consumeCanonicalSection(toolCallId:string,finalParams:unknown,ctx:Execution):string|undefined {
    const ticket=this.pending.get(toolCallId);
    this.pending.delete(toolCallId);
    // R9B's host pre-tool hook pins full runId in the one-use ticket.
    // Native SDK v2 final tool context does not guarantee runId; trust only
    // this HOST-issued ticket, plus session equality, exact args and liveness.
    const identity=ticket?.identity;
    const declaredIdentity=ctx.runId === undefined ? undefined : key(ctx);
    const admission=identity?this.turns.get(identity):undefined;
    if(!ticket || !identity || (ctx.runId !== undefined && declaredIdentity!==identity) ||
       ticket.tool!=="safeautonomy_context" ||
       ctx.agentId!=="main" || ticket.sessionKey!==ctx.sessionKey ||
       ticket.sessionId!==ctx.sessionId || ticket.expires<Date.now() ||
       !isDeepStrictEqual(ticket.params,finalParams) ||
       !admission?.owner || !admission.canonicalReady || admission.invalid ||
       !admission.originHash || !admission.canonicalSectionIntent ||
       !finalParams || typeof finalParams!=="object" || Array.isArray(finalParams) ||
       Object.keys(finalParams).length!==2 ||
       (finalParams as Record<string,unknown>).mode!=="section" ||
       (finalParams as Record<string,unknown>).section_id!==admission.canonicalSectionIntent.sectionId)
      return "safeautonomy_canonical_section_final_scope_denied";
    try {
      if(typeof ctx.assertInvocationCurrent!=="function")throw Error("native_fence_missing");
      ctx.assertInvocationCurrent();
    } catch {
      return "safeautonomy_canonical_section_native_fence_unavailable";
    }
    this.confirmedCanonical.set(toolCallId,{
      identity,sectionId:admission.canonicalSectionIntent.sectionId,
      sessionKey:ticket.sessionKey,sessionId:ticket.sessionId,
      expires:ticket.expires});
    return;
  }

  /** Hand a verified exact section to the NATIVE tool after the final
   * mediated wrapper has consumed its pre-tool ticket. This is a
   * second one-use capability, not a model-interpreted authorization.
   */
  takeConfirmedCanonicalSection(toolCallId:string,ctx:Execution):string|undefined{
    const grant=this.confirmedCanonical.get(toolCallId);
    this.confirmedCanonical.delete(toolCallId);
    if(!grant || ctx.agentId!=="main" ||
       ctx.sessionKey!==grant.sessionKey || ctx.sessionId!==grant.sessionId ||
       grant.expires<Date.now())return;
    const owner=grant.identity?this.turns.get(grant.identity):undefined;
    if(!owner?.owner || !owner.canonicalReady || !owner.originHash || owner.invalid ||
       owner.canonicalSectionIntent?.sectionId!==grant.sectionId)return;
    if(ctx.runId!==undefined && key(ctx)!==grant.identity)return;
    try{
      if(typeof ctx.assertInvocationCurrent!=="function")return;
      ctx.assertInvocationCurrent();
    }catch{return;}
    return grant.sectionId;
  }

  /** Final executor matches complete, immutable args, consumes one ticket,
   * and rechecks native v2 invocation liveness before filesystem access.
   */
  consume(tool: string, toolCallId: string, finalParams: unknown, ctx: Execution): string | undefined {
    if (!BOUND.has(tool)) return;
    const ticket = this.pending.get(toolCallId);
    this.pending.delete(toolCallId);
    const admission = ticket ? this.turns.get(ticket.identity) : undefined;
    const finalReadScope = ticket && !REMOTE.has(tool)
      ? readScopeDecision(admission?.intent, tool, finalParams,
        this.observedFiles.get(ticket.identity), admission?.sourceScope)
      : undefined;
    if (!ticket || ctx.agentId !== "main" || ticket.tool !== tool ||
        (ctx.runId !== undefined && key(ctx) !== ticket.identity) ||
        ctx.sessionKey !== ticket.sessionKey || ctx.sessionId !== ticket.sessionId ||
        ticket.expires < Date.now() || !isDeepStrictEqual(ticket.params, finalParams) ||
        !admission?.owner || !admission.canonicalReady || admission.invalid ||
        finalReadScope ||
        !(REMOTE.has(tool) ? allowedServerStep(admission.serverIntent, tool, finalParams,
          this.observedListeners.get(ticket.identity)) : admission.intent || admission.sourceScope))
      return "safeautonomy_final_read_binding_mismatch";
    if (typeof ctx.assertInvocationCurrent !== "function") return "safeautonomy_invocation_fence_unavailable";
    try { ctx.assertInvocationCurrent(); } catch { return "safeautonomy_invocation_not_current"; }
    if (tool === "safeautonomy_read" &&
        admission.sourceScope?.scriptPath === (finalParams as {path?:unknown}).path) {
      const p = finalParams as {path:string;offset?:number;limit?:number;snapshot?:string};
      this.startedSourceReads.set(toolCallId, {identity:ticket.identity,
        sessionKey:ticket.sessionKey,sessionId:ticket.sessionId,path:p.path,
        offset:p.offset ?? 0,limit:p.limit ?? 8192,
        requestedSnapshot:p.snapshot,expires:ticket.expires});
    }
    if (tool === "safeautonomy_listener_owner" &&
        admission.serverIntent?.operation === "safeautonomy_listener_owner") {
      this.observedListeners.delete(ticket.identity);
      this.startedListeners.set(toolCallId, {identity:ticket.identity,
        sessionKey:ticket.sessionKey, sessionId:ticket.sessionId,
        host:admission.serverIntent.host, port:admission.serverIntent.port!,
        expires:ticket.expires});
    }
    if (tool === "safeautonomy_proc_info" &&
        admission.serverIntent?.operation === "safeautonomy_listener_owner") {
      const evidence = this.observedListeners.get(ticket.identity);
      if (!evidence) return "safeautonomy_final_read_binding_mismatch";
      this.dispatchedProcessIdentity.set(toolCallId, {
        owner: ticket.identity, identity: evidence.identity });
      this.observedListeners.delete(ticket.identity);
    }
    if (admission.intent?.scope === "direct_file_review") {
      if (tool === "safeautonomy_files" &&
          (finalParams as {mode?:unknown})?.mode === "list") {
        const p = finalParams as {path: string; offset?: number; limit?: number; snapshot?: string};
        this.startedListings.set(toolCallId, { identity: ticket.identity,
          sessionKey: ticket.sessionKey, sessionId: ticket.sessionId,
          path: p.path, offset: p.offset ?? 0, limit: p.limit ?? 100,
          requestedSnapshot: p.snapshot, expires: ticket.expires });
      }
    }
  }

  /** Observe only the result of our own, previously authorized list executor.
   * Filenames are evidence of observation, NEVER an additional scope grant.
   */
  recordDirectoryListing(toolCallId: string, result: unknown, ctx: Execution) {
    const started = this.startedListings.get(toolCallId);
    this.startedListings.delete(toolCallId);
    if (!started) return;
    // Any indeterminate result revokes prior filename evidence for this run.
    const revoke = () => { this.observedFiles.delete(started.identity); };
    const admission = this.turns.get(started.identity);
    if (!admission?.owner || !admission.canonicalReady || admission.invalid ||
        admission.intent?.scope !== "direct_file_review" || admission.intent.path !== started.path ||
        ctx.agentId !== "main" || ctx.sessionKey !== started.sessionKey ||
        ctx.sessionId !== started.sessionId || started.expires < Date.now() ||
        typeof ctx.assertInvocationCurrent !== "function") { revoke(); return; }
    try { ctx.assertInvocationCurrent(); } catch { revoke(); return; }
    const d = result && typeof result === "object" && !Array.isArray(result)
      ? (result as {details?: unknown}).details : undefined;
    if (!d || typeof d !== "object" || Array.isArray(d)) { revoke(); return; }
    const page = d as {status?: unknown; path?: unknown; snapshot?: unknown; entries?: unknown;
      complete?: unknown; next_offset?: unknown; total_entries?: unknown};
    const entries = page.entries;
    if (page.status !== "ok" || page.path !== started.path ||
        typeof page.snapshot !== "string" || !/^[a-f0-9]{64}$/.test(page.snapshot) ||
        (started.requestedSnapshot && started.requestedSnapshot !== page.snapshot) ||
        !Array.isArray(entries) || entries.length > started.limit ||
        page.complete !== true && page.complete !== false ||
        !Number.isInteger(page.total_entries) || (page.total_entries as number) < 0 ||
        (page.total_entries as number) > 10000 ||
        !entries.every(e => e && typeof e === "object" && !Array.isArray(e) &&
          typeof e.name === "string" && e.name !== "." && e.name !== ".." &&
          e.name.length > 0 && !/[\/\x00]/.test(e.name) &&
          ["file", "directory", "symlink", "other"].includes(e.type)) ||
        (page.complete === true && (started.offset + entries.length !== page.total_entries ||
           page.next_offset !== null)) ||
        (page.complete === false && (page.next_offset !== started.offset + entries.length ||
           (page.next_offset as number) >= (page.total_entries as number)))) { revoke(); return; }
    const previous = this.observedFiles.get(started.identity);
    const paths = previous?.snapshot === page.snapshot ? previous.paths : new Set<string>();
    for (const entry of entries as {name:string;type:string}[])
      if (entry.type === "file") paths.add(started.path + "/" + entry.name);
    this.observedFiles.set(started.identity, { snapshot: page.snapshot, paths });
  }

  /** Only completed owned v2 listener results may support one PID inspection. */
  recordListenerObservation(toolCallId: string, result: unknown, ctx: Execution) {
    const started = this.startedListeners.get(toolCallId);
    this.startedListeners.delete(toolCallId);
    if (!started) return;
    this.observedListeners.delete(started.identity);
    const admission = this.turns.get(started.identity);
    if (!admission?.owner || !admission.canonicalReady || admission.invalid ||
        admission.serverIntent?.operation !== "safeautonomy_listener_owner" ||
        admission.serverIntent.host !== started.host ||
        admission.serverIntent.port !== started.port ||
        ctx.agentId !== "main" || ctx.sessionKey !== started.sessionKey ||
        ctx.sessionId !== started.sessionId || started.expires < Date.now() ||
        typeof ctx.assertInvocationCurrent !== "function") return;
    try { ctx.assertInvocationCurrent(); } catch { return; }
    const outer = result && typeof result === "object" && !Array.isArray(result)
      ? (result as {details?: unknown}).details : undefined;
    if (!outer || typeof outer !== "object" || Array.isArray(outer)) return;
    const d = outer as Record<string, unknown>;
    const target = d.target as Record<string, unknown> | undefined;
    const observed = d.result as Record<string, unknown> | undefined;
    const diag = d.diagnostic as Record<string, unknown> | undefined;
    const diagTarget = diag?.target as Record<string, unknown> | undefined;
    const owners = observed?.owners;
    const pid = observed?.pid;
    const witness = observed?.process_identity;
    const identity = witness && typeof witness === "object" && !Array.isArray(witness)
      ? witness as Record<string, unknown> : undefined;
    const firstOwner = Array.isArray(owners) && owners.length === 1 &&
      owners[0] && typeof owners[0] === "object" && !Array.isArray(owners[0])
        ? owners[0] as Record<string, unknown> : undefined;
    if (d.status !== "ok" || d.operation !== "listener-owner" ||
        d.effect !== "read_listener_owner" || d.authority_effect !== "none" ||
        d.changed !== "nothing" || target?.host !== started.host ||
        target?.port !== started.port || diag?.contract !== "safeautonomy.remote-read.v1" ||
        diag?.outcome !== "ok" || diag?.complete !== true ||
        !Array.isArray(diag.errors) || diag.errors.length !== 0 ||
        diagTarget?.host !== started.host || diagTarget?.port !== started.port ||
        typeof diag.evidence_reference !== "string" ||
        !/^sha256:[a-f0-9]{64}$/.test(diag.evidence_reference) ||
        observed?.found !== true || !Number.isInteger(pid) ||
        (pid as number) < 1 || (pid as number) > 2_147_483_647 ||
        !firstOwner || firstOwner.pid !== pid ||
        !Number.isInteger(observed.listener_count) ||
        (observed.listener_count as number) < 1 ||
        !identity || Reflect.ownKeys(identity).length !== 2 ||
        typeof identity.boot_id !== "string" ||
        !/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(identity.boot_id) ||
        typeof identity.starttime_ticks !== "string" ||
        !/^[1-9][0-9]{0,19}$/.test(identity.starttime_ticks)) return;
    this.observedListeners.set(started.identity, {
      host:started.host,port:started.port,pid:pid as number,
      identity: Object.freeze({boot_id:identity.boot_id as string,
        starttime_ticks:identity.starttime_ticks as string}),
      expires:Math.min(started.expires, Date.now() + LISTENER_OBSERVATION_MS),
    });
  }

  /** Trusted v2 executor only: one-shot internal witness, NOT model arguments. */
  takeDerivedProcessIdentity(toolCallId: string): ProcessIdentity | undefined {
    const value = this.dispatchedProcessIdentity.get(toolCallId);
    this.dispatchedProcessIdentity.delete(toolCallId);
    return value?.identity;
  }

  agentEnd(ctx: Run) {
    const identity = key(ctx);
    if (!identity) return;
    this.turns.delete(identity);
    this.revoke(identity);
    this.consumedRecorderCalls.delete(identity);
  }
}
