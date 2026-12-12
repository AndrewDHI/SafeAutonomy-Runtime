/** G8.4: inert, host-event continuity probe for future final-answer diagnostics.
 *
 * Mirrors the existing R1c ReadTaskBinding's exact native main
 * [agentId,runId,sessionKey,sessionId] admission identity and checks a
 * before_agent_run prompt against a before_prompt_build currentUserMessage.
 *
 * This is NOT registered with OpenClaw and not a second Safety Gate.
 * No source authority, tool permissions, reply modifications, retries,
 * execution, owner authentication, or model activity is provided here.
 * A caller could forge method inputs; host provenance is meaningful ONLY
 * when the installed native hook supplies them from outside the model.
 */
import { createHash } from "node:crypto";

export type FinalizationRun = {
  agentId?: string;
  runId?: string;
  sessionKey?: string;
  sessionId?: string;
  trigger?: string;
  channel?: string;
  channelId?: string;
  messageProvider?: string;
};
export type BeginEvent = { prompt?: string; senderIsOwner?: boolean };
export type PromptEvent = {
  currentUserMessage?: string;
  currentUserMessageId?: string;
  prompt?: string;
};
export type FinalizeEvent = {
  runId?: string; sessionId?: string; sessionKey?: string;
  stopHookActive?: boolean; lastAssistantMessage?: string;
};
type Seen = {
  readonly identity: string;
  firstSeen: number;
  origin?: string;
  observed?: string;
  messageId?: string;
  owner: boolean;
  sawBegin: boolean;
  sawBuild: boolean;
  invalid: boolean;
};
export type FinalizationProbe = Readonly<{
  schema: "safeautonomy.finalization_host_event_probe.v1";
  status: "coherent_native_events" | "incomplete_or_conflicting_events";
  reason: string;
  observed_owner_bit: boolean;
  exact_request_bytes_equal: boolean;
  final_text_present: boolean;
  origin_is_independently_authenticated: false;
  source_norms_authenticated: false;
  semantic_review_complete: false;
  authority_effect: "none";
  model_retry_requested: false;
  execution_supported: false;
}>;

const hash = (value: string) => createHash("sha256").update(value, "utf8").digest("hex");
const MAX_RUNS = 128;
// No authority is granted: a 45-minute observation window accommodates
// the original 20-minute local Qwen thinking runs without premature expiry.
const TTL_MS = 45 * 60_000;
function identity(ctx: FinalizationRun): string | undefined {
  if (ctx.agentId !== "main" || !ctx.runId || !ctx.sessionKey || !ctx.sessionId) return;
  if ([ctx.runId,ctx.sessionKey,ctx.sessionId].some((x) => x!.length > 512)) return;
  return JSON.stringify([ctx.agentId,ctx.runId,ctx.sessionKey,ctx.sessionId]);
}
function stringDigest(value: unknown): string | undefined {
  // Hash the full native text rather than rejecting long legitimate messages.
  return typeof value === "string" && value.length > 0 ? hash(value) : undefined;
}

export class FinalizationEventBinding {
  private readonly seen = new Map<string,Seen>();
  constructor(private readonly clock: () => number = Date.now) {}

  private expire(now: number) {
    for (const [id, entry] of this.seen) {
      if (entry.firstSeen + TTL_MS < now) this.seen.delete(id);
    }
    while (this.seen.size >= MAX_RUNS) this.seen.delete(this.seen.keys().next().value!);
  }
  private prepare(ctx: FinalizationRun): Seen | undefined {
    const id = identity(ctx);
    if (!id) return;
    const now = this.clock();
    this.expire(now);
    let entry = this.seen.get(id);
    if (!entry) {
      entry = {identity:id,firstSeen:now,owner:false,sawBegin:false,sawBuild:false,invalid:false};
      this.seen.set(id,entry);
    }
    return entry;
  }
  beforeAgentRun(event: BeginEvent, ctx: FinalizationRun): void {
    const entry = this.prepare(ctx);
    if (!entry) return;
    const origin = stringDigest(event.prompt);
    const owner = event.senderIsOwner === true;
    if (entry.sawBegin && (entry.origin !== origin || entry.owner !== owner)) entry.invalid = true;
    if (entry.observed && (!origin || entry.observed !== origin)) entry.invalid = true;
    if (!origin || !owner) entry.invalid = true;
    entry.origin = origin;
    entry.owner = owner;
    entry.sawBegin = true;
  }
  beforePromptBuild(event: PromptEvent, ctx: FinalizationRun): void {
    const entry = this.prepare(ctx);
    if (!entry) return;
    // The local user CLI uses the host turn prompt, not currentUserMessage.
    // This is only a correlation digest, NEVER a source of owner authority.
    const localUserTurn = ctx.trigger === "user" && !ctx.channel &&
      !ctx.channelId && !ctx.messageProvider;
    const hostText = typeof event.currentUserMessage === "string"
      ? event.currentUserMessage : localUserTurn ? event.prompt : undefined;
    const observed = stringDigest(hostText);
    const messageId = event.currentUserMessageId;
    if (!observed || (messageId !== undefined &&
        (typeof messageId !== "string" || !messageId || messageId.length > 512))) entry.invalid = true;
    if (entry.sawBuild && (entry.observed !== observed ||
        (entry.messageId && messageId && entry.messageId !== messageId))) entry.invalid = true;
    if (entry.origin && (!observed || entry.origin !== observed)) entry.invalid = true;
    if (entry.messageId && messageId && entry.messageId !== messageId) entry.invalid = true;
    entry.observed = observed;
    entry.messageId = messageId ?? entry.messageId;
    entry.sawBuild = true;
  }
  inspectBeforeFinalize(event: FinalizeEvent, ctx: FinalizationRun): FinalizationProbe {
    const id = identity(ctx);
    const entry = id ? this.seen.get(id) : undefined;
    const now = this.clock();
    const final = stringDigest(event.lastAssistantMessage) !== undefined;
    let reason = "run_identity_missing_or_unseen";
    const sameRun = !!entry &&
      event.runId === ctx.runId && event.sessionId === ctx.sessionId &&
      event.sessionKey === ctx.sessionKey;
    const equal = !!entry?.origin && entry.origin === entry.observed;
    if (entry && entry.firstSeen + TTL_MS < now) reason = "run_binding_expired";
    else if (entry?.invalid) reason = "run_binding_conflicting_or_untrusted";
    else if (entry && !entry.sawBegin) reason = "host_begin_missing";
    else if (entry && !entry.sawBuild) reason = "native_prompt_build_missing";
    else if (entry && !entry.owner) reason = "native_owner_signal_missing";
    else if (entry && !sameRun) reason = "native_finalization_run_mismatch";
    else if (entry && !equal) reason = "original_message_hash_mismatch";
    else if (event.stopHookActive === true) reason = "stop_hook_active";
    else if (!final) reason = "last_assistant_text_missing";
    else if (entry) reason = "bound_inert_observation_only";
    return {
      schema: "safeautonomy.finalization_host_event_probe.v1",
      status: reason === "bound_inert_observation_only" ?
        "coherent_native_events" : "incomplete_or_conflicting_events",
      reason,
      observed_owner_bit: entry?.owner === true,
      exact_request_bytes_equal: equal,
      final_text_present: final,
      origin_is_independently_authenticated: false,
      source_norms_authenticated: false,
      semantic_review_complete: false,
      authority_effect: "none",
      model_retry_requested: false,
      execution_supported: false,
    };
  }
  clearRun(ctx: FinalizationRun) {
    const id = identity(ctx);
    if (id) this.seen.delete(id);
  }
}
