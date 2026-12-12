/** Operator activation on main; no model selector, authority or HEC channel. */
import { Check } from "typebox/value";
import { ReadTaskBinding } from "./read-task-binding.js";

export const TOOL_OWNERS: Readonly<Record<string, string>> = Object.freeze({
  safeautonomy_read: "safeautonomy-runtime",
  safeautonomy_files: "safeautonomy-runtime",
  safeautonomy_web_search: "safeautonomy-runtime",
  safeautonomy_context: "safeautonomy-runtime",
  safeautonomy_normative_claim: "safeautonomy-runtime",
  safeautonomy_session_status: "safeautonomy-runtime",
  safeautonomy_failure_resolution: "safeautonomy-runtime",
  safeautonomy_learning_candidate_record: "safeautonomy-runtime",
  safeautonomy_remark_record: "safeautonomy-runtime",
  safeautonomy_listener_owner: "safeautonomy-runtime",
  safeautonomy_proc_info: "safeautonomy-runtime",
  safeautonomy_http_probe: "safeautonomy-runtime",
  safeautonomy_execute: "safeautonomy-runtime",
});
export const MEDIATED_TOOLS = Object.freeze(Object.keys(TOOL_OWNERS));
// Only this purely analytical, non-authoritative tool is permitted into the Code Mode catalog.
// Host scope, argument validation, and tool execution mediation remain unchanged.
const CODE_MODE_CATALOG_TOOLS = new Set(["safeautonomy_normative_claim"]);
const RECORDER_TOOLS = new Set(["safeautonomy_learning_candidate_record","safeautonomy_remark_record"]);
// Exact, minimal main tool allowlist: removing a tool is not permission
// to widen the model's native capabilities. No replacement executor.
const EXACT_MAIN_TOOLS = new Set([
  "safeautonomy_read","safeautonomy_context","safeautonomy_normative_claim"
]);
const EXACT_MAIN_READ_TOOLS = new Set([...EXACT_MAIN_TOOLS,
  "safeautonomy_files"]);
const EXACT_MAIN_LEARNING_TOOLS = new Set([...EXACT_MAIN_TOOLS,
  "safeautonomy_learning_candidate_record"]);
const EXACT_MAIN_READ_LEARNING_TOOLS = new Set([...EXACT_MAIN_READ_TOOLS,
  "safeautonomy_learning_candidate_record"]);
const EXACT_MAIN_READ_LEARNING_REMARK_TOOLS = new Set([...EXACT_MAIN_READ_LEARNING_TOOLS,
  "safeautonomy_remark_record"]);
type Context = { workspaceDir?:string; agentId?: string; toolName?: string; toolKind?: string; toolInputKind?: string; sessionId?: string; sessionKey?: string; assertInvocationCurrent?: () => void };
type Event = { toolName?: string; toolKind?: string; toolInputKind?: string; params?: unknown };
type HostConfig = {
  agents?: { entries?: Record<string, { tools?: { profile?: string; allow?: string[]; deny?: string[]; alsoAllow?: string[] } }> };
  plugins?: { entries?: Record<string, { enabled?: boolean }> };
};

export function mediationEnabled(config: HostConfig | undefined): boolean {
  const entry = config?.plugins?.entries?.["safeautonomy-runtime"];
  const policy = config?.agents?.entries?.main?.tools;
  // One configuration source: the host's explicit main policy. No second mode
  // flag that can drift or prevent old Gateway schemas from loading an update.
  if (policy?.allow === undefined) return false;
  if (entry?.enabled !== true) throw Error("host_mediation_runtime_registration_missing");
  const allowed=policy.allow;
  if (policy.profile!=="full" || !Array.isArray(allowed) ||
      new Set(allowed).size!==allowed.length ||
      ![EXACT_MAIN_TOOLS,EXACT_MAIN_READ_TOOLS,
        EXACT_MAIN_LEARNING_TOOLS,EXACT_MAIN_READ_LEARNING_TOOLS,
        EXACT_MAIN_READ_LEARNING_REMARK_TOOLS].some(
        exact=>allowed.length===exact.size && allowed.every(name=>exact.has(name))) ||
      !policy.deny?.includes("read") ||
      (policy.alsoAllow?.length ?? 0)!==0) {
    throw Error("host_mediation_requires_independent_exact_policy");
  }
  return true;
}

export function hostMediationDecision(event: Event, context: Context) {
  const deny = (blockReason: string) => ({ block: true as const, blockReason });
  if (context.agentId !== "main" || !context.toolName || context.toolName !== event.toolName) {
    return deny("host_mediation_identity_unavailable");
  }
  // Code Mode control has the same visible name as shell exec. Admit ONLY the
  // host-authenticated JavaScript control tool; never permit plain shell exec.
  // The host keeps ownership and catalog-tool authorization on every nested call.
  if (event.toolName === "exec") {
    if (event.toolKind === "code_mode_exec" &&
        event.toolInputKind === "javascript" &&
        (context.toolKind === undefined || context.toolKind === "code_mode_exec") &&
        (context.toolInputKind === undefined || context.toolInputKind === "javascript")) return;
    return deny("tool_adapter_unavailable");
  }
  // `wait` only resumes a host-owned Code Mode continuation. OpenClaw binds
  // runId to the same session/run and validates it again; no shell permission.
  if (event.toolName === "wait") {
    const p = event.params;
    if (event.toolKind === undefined && context.toolKind === undefined &&
        p !== null && typeof p === "object" && !Array.isArray(p) &&
        Object.keys(p).length === 1 &&
        typeof (p as {runId?:unknown}).runId === "string" &&
        (p as {runId:string}).runId.length > 0) return;
    return deny("tool_adapter_unavailable");
  }
  if (event.toolKind !== undefined || context.toolKind !== undefined ||
      !Object.hasOwn(TOOL_OWNERS, context.toolName)) return deny("tool_adapter_unavailable");
  // The owned plugin executor validates the final schema, scope and gate.
  return undefined;
}

function denied(reason: string) {
  const details = { status: "denied", reason, changed: "nothing", authority_effect: "none", retry: false };
  return { content: [{ type: "text", text: JSON.stringify(details) }], details };
}

// The SDK accepts both tool objects and factories returning objects/arrays.
// Keep this interop boundary generic; operational input is validated below.
export function mediatedRegistrationApi<T extends object>(api: T, owner: string, readBinding?: ReadTaskBinding): T {
  return new Proxy(api, { get(target, key, receiver) {
    if (key !== "registerTool") return Reflect.get(target, key, receiver);
    return (definition: any, options: any) => {
      const requireV2 = owner === "safeautonomy-runtime" && !!readBinding &&
        ["safeautonomy_read", "safeautonomy_files",
         "safeautonomy_listener_owner", "safeautonomy_proc_info", "safeautonomy_http_probe",
         "safeautonomy_execute", "safeautonomy_failure_resolution",
         "safeautonomy_context",
         "safeautonomy_learning_candidate_record","safeautonomy_remark_record"]
        .includes(options?.name);
      const create = (context: Context & { assertInvocationCurrent?: () => void }) => {
        if (requireV2 && typeof context.assertInvocationCurrent !== "function") {
          throw Error("native_execution_requires_v2_context");
        }
        const result = typeof definition === "function" ? definition(context) : definition;
        const guard = (tool: any) => {
          if (!tool) return tool;
          if (TOOL_OWNERS[tool.name] !== owner) throw Error("host_mediation_tool_owner_mismatch");
          const schema = structuredClone(tool.parameters), name = tool.name;
          const execute = tool.execute.bind(tool);
          return { ...tool, catalogMode: CODE_MODE_CATALOG_TOOLS.has(name) ? undefined : "direct-only", execute: async (id: string, params: unknown, signal?: AbortSignal, ...rest: unknown[]) => {
            signal?.throwIfAborted();
            let snapshot: unknown;
            try {
              snapshot = structuredClone(params);
              const decision = hostMediationDecision({ toolName: name, params: snapshot }, { ...context, toolName: name });
              if (decision?.block) return denied(decision.blockReason);
              if (!Check(schema, snapshot)) return denied("host_mediation_invalid_arguments");
              if (readBinding) {
                // Final executor boundary. A canonical section read requires
                // a one-use, host-origin ticket, NOT merely a passing model
                // argument, pre-tool hook, or SHA on the owner file.
                const selector = name === "safeautonomy_context" &&
                  snapshot !== null && typeof snapshot === "object" &&
                  !Array.isArray(snapshot) ?
                  snapshot as Record<string,unknown> : undefined;
                const exactSection = selector &&
                  (selector.mode === "section" || Object.hasOwn(selector, "section_id"));
                const reason = RECORDER_TOOLS.has(name)
                  ? readBinding.consumeRecorder(name,id,snapshot,context)
                  : exactSection
                    ? readBinding.consumeCanonicalSection(id, snapshot, context)
                    : readBinding.consume(name, id, snapshot, context);
                if (reason) return denied(reason);
              }
            } catch { return denied("host_mediation_check_unavailable"); }
            // Observe the actual owned directory result only after successful
            // scope/final-argument mediation, never from model-provided claims.
            // A thrown execution produces no listing evidence.
            let result: unknown;
            try {
              if (name === "safeautonomy_execute" ||
                  name === "safeautonomy_failure_resolution" ||
                  name === "safeautonomy_context") {
                result = await execute(id,snapshot,signal,undefined,context);
              } else if (readBinding && name === "safeautonomy_proc_info") {
                // Host-owned v2 receipt, never a model-declared argument.
                const identity = readBinding.takeDerivedProcessIdentity(id);
                result = await execute(id, snapshot, signal, rest[0], identity);
              } else {
                result = await execute(id, snapshot, signal, ...rest);
              }
              return result;
            } finally {
              if (readBinding && name === "safeautonomy_read")
                readBinding.recordSourceRead(id, result, context);
              if (readBinding && name === "safeautonomy_files" &&
                   (snapshot as {mode?:unknown}).mode === "list")
                readBinding.recordDirectoryListing(id, result, context);
              if (readBinding && name === "safeautonomy_listener_owner")
                readBinding.recordListenerObservation(id, result, context);
            }
          } };
        };
        return Array.isArray(result) ? result.map(guard) : guard(result);
      };
      return (target as any).registerTool(requireV2 ? { contextVersion: 2, create } : create, options);
    };
  } });
}
