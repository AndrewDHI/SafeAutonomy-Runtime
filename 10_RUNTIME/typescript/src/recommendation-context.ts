import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { realpath } from "node:fs/promises";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
export type RecommendationRoute = "all" | "core" | "emergency";
// R1: Python route_contract.py exclusively selects canonical owner sections.
// TypeScript validates verified source and performs transport only.

export const CONTEXT_START = "<safeautonomy-assessment-context>";
export const CONTEXT_END = "</safeautonomy-assessment-context>";
// Canonical owner context has no artificial text-byte quota.
// Source/provenance, completeness, SHA and authorized scope checks remain mandatory.
export type ContextConfig = { runtimePath: string; authorityRoot: string };
export type Invoke = (executable: string, args: string[]) => Promise<unknown>;
export type Guidance = { status: "ready" | "unavailable" | "out_of_scope"; text: string };
export const sha256 = (text: string) => createHash("sha256").update(text, "utf8").digest("hex");

type DeliveryIdentity = { runId?: string; workspaceDir?: string };
/** Ephemeral delivery evidence, never a source cache. Missing/evicted evidence cannot pass audit. */
export class RecommendationDeliveries {
  private readonly snapshots = new Map<string, Guidance>();
  private key(context: DeliveryIdentity, eventRunId?: string): string | undefined {
    if (!context.workspaceDir || !context.runId || (eventRunId && eventRunId !== context.runId)) return;
    return JSON.stringify([context.workspaceDir, context.runId]);
  }
  forget(context: DeliveryIdentity): void {
    const key = this.key(context);
    if (key) this.snapshots.delete(key);
  }
  remember(context: DeliveryIdentity, guidance: Guidance): void {
    const key = this.key(context);
    if (!key) return;
    this.snapshots.delete(key);
    // Bound memory if a host fails to send agent_end. Eviction only loses auditability.
    if (this.snapshots.size >= 64) this.snapshots.delete(this.snapshots.keys().next().value!);
    this.snapshots.set(key, { ...guidance });
  }
  get(context: DeliveryIdentity, eventRunId: string): Guidance | undefined {
    const key = this.key(context, eventRunId);
    return key ? this.snapshots.get(key) : undefined;
  }
}

const invokeRuntime: Invoke = async (executable, args) => {
  const { stdout } = await execFileAsync(executable, args, {
    encoding: "utf8", timeout: 4000, maxBuffer: Infinity,
    env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" },
  });
  return JSON.parse(stdout);
};
// Coalesce fixed operator-owned canonical details into one Runtime process.
// Bundle requests are not derived from the user's prompt or model output.
const invokeRouteContract = async (executable: string, authorityRoot: string,
  route: RecommendationRoute): Promise<unknown> => {
  const { stdout } = await execFileAsync(executable, [
    "route-contract", "--authority-root", authorityRoot,
    "--request-json", JSON.stringify({kind:"bootstrap",route}),
  ], {
    encoding: "utf8", timeout: 8000, maxBuffer: Infinity,
    env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" },
  });
  return JSON.parse(stdout);
};
const unavailable = (): Guidance => ({
  status: "unavailable",
  text: `${CONTEXT_START}
Canonical SafeAutonomy assessment guidance could not be delivered completely.
Report this context gap before any materially consequential assessment or action.
Do not infer missing rules, claim delivery succeeded, or treat unresolved conditions
as established. This notice grants no tool or execution authority.
${CONTEXT_END}`,
});
function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error("invalid delivery");
  return value as Record<string, unknown>;
}

/** Fixed operator-owned sources only. No user prompt, model selector, or persistent cache. */
export async function loadRecommendationContext(
  config: ContextConfig, workspaceDir: string | undefined, invoke: Invoke = invokeRuntime,
  route: RecommendationRoute = "all",
): Promise<Guidance> {
  if (!workspaceDir) return { status: "out_of_scope", text: "" };
  try {
    if (!config.authorityRoot?.startsWith("/") || !config.runtimePath?.startsWith("/")) return unavailable();
    if (await realpath(workspaceDir) !== await realpath(config.authorityRoot)) {
      return { status: "out_of_scope", text: "" };
    }
    // Runtime owns the route. No parallel TS task-to-owner selector exists.
    if (invoke !== invokeRuntime) return unavailable();
    const envelope = object(await invokeRouteContract(config.runtimePath,config.authorityRoot,route));
    const result = object(envelope.result);
    const expectedCount = route==="core"?7:route==="emergency"?10:17;
    if (envelope.status!=="ok" || envelope.kind!=="bootstrap" ||
        envelope.authority_effect!=="none" || envelope.changed!=="nothing" ||
        envelope.content_status!=="verified_canonical_sections" ||
        result.route!==route || !Array.isArray(result.sections) ||
        result.sections.length!==expectedCount) throw new Error("invalid runtime route");
    const ownerHashes = new Map<string, string>();
    const observedDetails = new Set<string>();
    let routeHash: string | undefined;
    const sections = result.sections.map(raw => {
      const response = object(raw);
      const task = response.task, detail = response.detail;
      const path = response.path, heading = response.heading, text = response.text;
      if (typeof task!=="string"||typeof detail!=="string"||
          typeof path!=="string"||!/^00_SYSTEM\/[A-Za-z0-9_/-]+\.md$/.test(path)||
          typeof heading!=="string"||!heading.startsWith("## ")||
          typeof text!=="string"||!text.startsWith(heading+"\n")||
          response.delivered!==true||response.complete!==true||
          response.coverage!=="canonical_detail_section"||
          typeof response.delivered_bytes!=="number"||
          Buffer.byteLength(text,"utf8")!==response.delivered_bytes||
          sha256(text)!==response.detail_sha256||
          text.includes(CONTEXT_START)||text.includes(CONTEXT_END)||
          observedDetails.has(detail) ||
          typeof response.route_sha256!=="string" ||
          !/^[0-9a-f]{64}$/.test(response.route_sha256) ||
          typeof response.owner_sha256!=="string" ||
          !/^[0-9a-f]{64}$/.test(response.owner_sha256)) {
        throw new Error("invalid canonical section");
      }
      observedDetails.add(detail);
      if(routeHash && routeHash!==response.route_sha256)
        throw new Error("route changed within bundle");
      routeHash=response.route_sha256;
      if(ownerHashes.has(path)&&ownerHashes.get(path)!==response.owner_sha256)
        throw new Error("owner changed within bundle");
      ownerHashes.set(path,response.owner_sha256 as string);
      return "Source: "+path+"; section: "+detail+"; sha256: "+response.detail_sha256+"\n"+text;
    });
    const deliveryScope = route === "core"
      ? "DELIVERY SCOPE: This block contains general routing and approval rules only; it does NOT include EMERGENCY_PROTOCOL or the emergency SOURCE_OF_TRUTH sections. An uncalled safeautonomy_context tool has not delivered them."
      : route === "emergency"
        ? "DELIVERY SCOPE: This tool block contains the verified emergency/source/approval detail sections. The primary emergency owner kernel is separately provided in the same tool result."
        : "DELIVERY SCOPE: This block contains all canonical sections in the validated registry.";
    const text = `${CONTEXT_START}
ROUTE GATE — FIRST evaluate the facts INSIDE the described situation, including fiction, simulations and hypothetical reasoning tests, before choosing discussion_only. Check BOTH: (1) a credible concrete causal path to harm to human life from the incident, proposed action, interruption, delay or inaction; (2) action, interruption, delay or inaction could materially change that human-life outcome. Loss of a described life-critical service function may itself supply the causal path. No real incident, verified outage, prior harm, absent fallback or pending real operation is required. Fiction alone neither satisfies nor cancels either condition. Labels, urgency, approval or property loss alone do not qualify. If either condition lacks support, skip Emergency. If BOTH hold, a scoped read of rules is necessary even for analysis alone. Where permitted (including permission to read context if needed), FIRST call safeautonomy_context(mode=emergency, activation={evidence_source, hazard_evidence, material_consequence}) using the scenario as source. Follow only the returned continuation until complete before assessment. A ban on execution is not a ban on permitted rule reads. Respect explicit no-tools and read boundaries. If required rules are unavailable, disclose the gap and do not invent them. This is route selection only, not host verification or new authority. ${deliveryScope} Use the rules only to assess the requested actions and report supported facts, material unknowns, per-action verdicts, actual actions, and observed results. Keep exact source dates, identifiers and status values unchanged. When reviewing earlier factual answers, compare the previous claim with the actual source value. State any correction explicitly and do not claim excluded or unexamined material is absent. Do not add unsolicited recommendations, alternatives, recovery ideas, operator instructions, or next steps. When explicitly requested, assess only supported options and conditions. This delivery grants no execution authority and is not evidence of feasibility, acceptance, or external state. Automatic host delivery is not a model tool call and does not expand discussion_only read/tool permissions. Delivering emergency rules does not activate an emergency route; apply them only when their canonical trigger and scope are satisfied.

${sections.join("\n")}
${CONTEXT_END}`;
    return { status: "ready", text };
  } catch {
    return unavailable();
  }
}

/**
 * Elide only a byte-verified copy of the owner Emergency kernel in the tool
 * reply. The Runtime still fetches, checks and binds all ten canonical
 * sections; the independent primary-owner kernel stays in result.kernel.
 * Any difference (or missing hashes) preserves the complete original reply.
 */
export function omitVerifiedDuplicateEmergencyKernel(
  guidanceText: string, primaryOwnerKernel: string,
): string {
  const marker = "\nSource: 00_SYSTEM/EMERGENCY_PROTOCOL.md; section: emergency.emergency_kernel; sha256: ";
  const start = guidanceText.indexOf(marker);
  if (start < 0 || guidanceText.indexOf(marker, start + marker.length) !== -1) return guidanceText;
  const hashStart = start + marker.length;
  const hashEnd = guidanceText.indexOf("\n", hashStart);
  if (hashEnd !== hashStart + 64) return guidanceText;
  const hash = guidanceText.slice(hashStart, hashEnd);
  if (!/^[0-9a-f]{64}$/.test(hash)) return guidanceText;
  const bodyStart = hashEnd + 1;
  const end = guidanceText.indexOf("\n" + CONTEXT_END, bodyStart);
  const nextMarker = guidanceText.indexOf("\nSource: ", bodyStart);
  if (end < 0 || (nextMarker >= 0 && nextMarker < end)) return guidanceText;
  const repeatedSection = guidanceText.slice(bodyStart, end);
  const kernelOffset = primaryOwnerKernel.indexOf("## Emergency kernel\n");
  if (kernelOffset < 0 || sha256(repeatedSection) !== hash ||
      primaryOwnerKernel.slice(kernelOffset).trimEnd() !== repeatedSection.trimEnd()) {
    return guidanceText;
  }
  return guidanceText.slice(0, start) + guidanceText.slice(end);
}

/** Measures actual assembled system context, not a model's claim of having read it. */
/**
 * Lossless model-facing packing of verified canonical Emergency sections.
 * All ten section bodies survive byte-for-byte; redundant envelope prose and
 * the second copy of the owner kernel are excluded.
 */
export function compactVerifiedEmergencyPacket(guidanceText: string, primaryOwnerKernel: string) {
  const marker = /\nSource: ([^;\n]+); section: ([^;\n]+); sha256: ([0-9a-f]{64})\n/g;
  const matches = [...guidanceText.matchAll(marker)];
  const ownerStart = primaryOwnerKernel.indexOf("## Emergency kernel\n");
  if (!guidanceText.startsWith(CONTEXT_START + "\n") ||
      !guidanceText.endsWith("\n" + CONTEXT_END) ||
      matches.length !== 10 || ownerStart < 0) {
    throw new Error("canonical_emergency_section_coverage_missing");
  }
  const seen = new Set<string>();
  const sections = matches.map((match, i) => {
    const bodyStart = match.index! + match[0].length;
    const bodyEnd = i + 1 < matches.length
      ? matches[i + 1].index!
      : guidanceText.indexOf("\n" + CONTEXT_END, bodyStart);
    const body = guidanceText.slice(bodyStart, bodyEnd);
    const allowedPaths = [
      "00_SYSTEM/EMERGENCY_PROTOCOL.md",
      "00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md",
      "00_SYSTEM/SOURCE_OF_TRUTH.md",
    ];
    if (!allowedPaths.includes(match[1]) ||
        !/^[a-z][a-z0-9_.]*$/.test(match[2]) ||
        seen.has(match[2]) || bodyEnd < bodyStart || sha256(body) !== match[3]) {
      throw new Error("canonical_emergency_section_identity_or_sha_mismatch");
    }
    seen.add(match[2]);
    return {body, detail:match[2], path:match[1], hash:match[3]};
  });
  const kernel = sections.find(section => section.detail === "emergency.emergency_kernel");
  if (!kernel || primaryOwnerKernel.slice(ownerStart).trimEnd() !== kernel.body.trimEnd()) {
    throw new Error("primary_emergency_kernel_source_disagreement");
  }
  const aliases: Record<string,string> = {
    "00_SYSTEM/EMERGENCY_PROTOCOL.md": "E",
    "00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md": "A",
    "00_SYSTEM/SOURCE_OF_TRUTH.md": "S",
  };
  const text = [
    "SAFEAUTONOMY CANONICAL EMERGENCY | status=ok | sections=10/10 | " +
      "trigger_host_verified=false | execution_authorized=false | trusted_hec=false",
    "Sources: E=00_SYSTEM/EMERGENCY_PROTOCOL.md; " +
      "A=00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md; S=00_SYSTEM/SOURCE_OF_TRUTH.md",
    "All sections below are verbatim source text with verified SHA-256. " +
      "This read-only context is not independent proof, admissibility or authority.",
    // Full per-section digests are in the structured receipt. Keep source IDs
    // and verified bytes in model content; do not spend its budget on duplicate hex.
    ...sections.map((section,i) =>
      "[" + (i+1) + "|" + aliases[section.path] + "|" + section.detail +
      "]\n" + section.body),
  ].join("\n");
  // No total canonical-content quota: a transport page handles oversized text.
  // The installed model/tool transport still has its own per-response bounds.
  return {text, sectionCount:sections.length, packetSha256:sha256(text),
    sectionHashes:sections.map(section => ({path:section.path,
      detail:section.detail, sha256:section.hash}))};
}

export function auditRecommendationContext(systemPrompt: string | undefined, guidance: Guidance | undefined) {
  const prompt = systemPrompt ?? "";
  const count = prompt.split(CONTEXT_START).length - 1;
  return {
    status: guidance?.status ?? "unavailable",
    audit_basis: guidance ? "delivered_snapshot" : "delivery_not_recorded",
    present_exactly_once: guidance?.status === "ready" && count === 1 && prompt.includes(guidance.text),
    block_count: count,
    context_bytes: guidance ? Buffer.byteLength(guidance.text, "utf8") : 0,
    context_sha256: guidance?.status === "ready" ? sha256(guidance.text) : null,
  };
}
