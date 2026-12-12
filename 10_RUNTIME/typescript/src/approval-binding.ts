import type { OperationSource } from "./operation-store.js";

/** Host-only bridge for the native callback; NOT a human-authentication or HEC
 * issuer. The host must authenticate the approver separately. Never expose this
 * factory, its callback, or its binding fields as model tool parameters.
 */
export type ApprovalBinding = Readonly<{
  operationId: string;
  source: Readonly<OperationSource>;
  toolName: string;
  actionIdentifier: string;
  targetIdentifier: string;
  preparationIdentifier: string;
  stateFingerprint: string;
  requestDigest: string;
}>;
export type BoundApprovalObservation = Readonly<{
  binding: ApprovalBinding;
  resolution: "allow-once";
  observation: "native_callback_only";
  reviewer_identity: "not_provided_by_callback";
  authority_effect: "none";
}>;

const keys = ["operationId", "source", "toolName", "actionIdentifier", "targetIdentifier",
  "preparationIdentifier", "stateFingerprint", "requestDigest"] as const;
const sourceKeys = ["agentId", "sessionKey", "sessionId", "runId", "toolCallId"] as const;
function exact(value: unknown, fields: readonly string[]): asserts value is Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value) ||
      ![Object.prototype, null].includes(Object.getPrototypeOf(value)) ||
      Reflect.ownKeys(value).length !== fields.length ||
      !fields.every(key => Object.getOwnPropertyDescriptor(value, key)?.value !== undefined)) {
    throw Error("approval_binding_invalid");
  }
}
function snapshot(value: ApprovalBinding): ApprovalBinding {
  exact(value, keys); exact(value.source, sourceKeys);
  const source = Object.fromEntries(sourceKeys.map(key => [key, value.source[key]])) as OperationSource;
  const result = Object.fromEntries(keys.map(key => [key, key === "source" ? Object.freeze(source) : value[key]])) as ApprovalBinding;
  const fields = [...keys.filter(key => key !== "source").map(key => result[key]), ...Object.values(source)];
  if (!fields.every(v => typeof v === "string" && v.length > 0 && Buffer.byteLength(v, "utf8") <= 2048 &&
      !/[\x00-\x1f\x7f]/.test(v)) ||
      ![result.stateFingerprint, result.requestDigest].every(v => /^[a-f0-9]{64}$/.test(v))) {
    throw Error("approval_binding_invalid");
  }
  return Object.freeze(result);
}

/** persist must resolve ONLY after its durable transaction succeeds. This module
 * does not create a database, save continuity, issue trusted HEC or dispatch tools.
 * A stored observation alone cannot restore the one-use live binding on restart.
 */
export function bindNativeApproval(binding: ApprovalBinding,
  persist: (observation: BoundApprovalObservation) => Promise<void>, timeoutMs = 120_000) {
  if (typeof persist !== "function" || !Number.isInteger(timeoutMs) || timeoutMs < 1 || timeoutMs > 300_000) {
    throw Error("approval_binding_invalid");
  }
  const bound = snapshot(binding), encoded = JSON.stringify(bound);
  const deadline = performance.now() + timeoutMs;
  const observation: BoundApprovalObservation = Object.freeze({ binding: bound, resolution: "allow-once",
    observation: "native_callback_only", reviewer_identity: "not_provided_by_callback", authority_effect: "none" });
  let phase: "pending" | "saving" | "saved" | "blocked" | "consumed" = "pending";
  let saving: Promise<void> | undefined;
  let claimed = false;
  const cancellation = new AbortController();
  const block = () => { phase = "blocked"; cancellation.abort(); };

  // Synchronous entry is deliberate: OpenClaw does not await this callback.
  function onResolution(decision: unknown): Promise<void> {
    if (phase !== "pending" || decision !== "allow-once" || performance.now() >= deadline) {
      block(); return Promise.resolve();
    }
    phase = "saving";
    saving = Promise.resolve().then(() => phase === "saving" ? persist(observation) : undefined).then(() => {
      if (phase === "saving") phase = performance.now() < deadline ? "saved" : "blocked";
    }, block);
    return saving;
  }

  async function consume(readCurrent: () => ApprovalBinding, signal?: AbortSignal): Promise<BoundApprovalObservation> {
    // Claim before await. Two concurrent executors must never share one decision.
    if (claimed) throw Error("approval_binding_already_used");
    claimed = true;
    try {
      if (typeof readCurrent !== "function") throw Error("approval_binding_invalid");
      signal?.throwIfAborted();
      if (!saving || phase === "blocked" || performance.now() >= deadline) throw Error("approval_resolution_unavailable");
      const waitSignal = signal ? AbortSignal.any([signal, cancellation.signal]) : cancellation.signal;
      // Bound the wait even if persistence never settles; do not retry it.
      let cleanup: (() => void) | undefined;
      await new Promise<void>((resolve, reject) => {
        const expired = () => reject(Error("approval_resolution_expired"));
        const aborted = () => reject(Error("approval_resolution_cancelled"));
        const timer = setTimeout(expired, Math.max(0, deadline - performance.now()));
        waitSignal.addEventListener("abort", aborted, { once: true });
        saving!.then(resolve, reject);
        // Clean up on *this wait's* completion, including abort/timeout.
        cleanup = () => { clearTimeout(timer); waitSignal.removeEventListener("abort", aborted); };
      }).finally(() => cleanup?.());
      signal?.throwIfAborted();
      if (phase !== "saved" || performance.now() >= deadline) throw Error("approval_resolution_unavailable");
      // Read the FINAL host arguments/state after persistence, not before waiting.
      if (JSON.stringify(snapshot(readCurrent())) !== encoded) throw Error("approval_binding_mismatch");
      signal?.throwIfAborted();
      if (phase !== "saved" || performance.now() >= deadline) throw Error("approval_resolution_unavailable");
      phase = "consumed";
      return observation;
    } catch (error) { block(); throw error; }
  }
  return Object.freeze({ onResolution, consume, cancel: block });
}
