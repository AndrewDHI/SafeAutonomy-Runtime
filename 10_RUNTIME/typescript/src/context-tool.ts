import { Type } from "typebox";
import { TOOL_OWNERS } from "./host-mediation.js";

export const contextTasks = [
  "startup_orientation", "exact_scope_review", "discussion_only", "owner_placement",
  "self_learning_incident", "emergency_safety_decision", "write_commit", "write_patch",
  "cleanup_recovery", "restricted_operation_unresolved", "external_server_operation",
];

export const contextParameters = Type.Object({
  task: Type.Optional(Type.String({ enum: contextTasks,
    description: "Exact canonical task ID from this enum, never a task description or path. If rejected as unsupported, report routing/schema drift; do not probe alternate IDs." })),
  detail: Type.Optional(Type.String({ pattern: "^[a-z][a-z0-9_.]*$", maxLength: 160,
    description: "Exact policy-scoped canonical detail ID. Never guess, use a filesystem path, or treat a read as execution proof." })),
  catalog: Type.Optional(Type.Literal(true, {
    description: "Identifiers-only fallback for a concrete non-proof question when no exact detail ID is known. Never walk the catalog." })),
  context_page: Type.Optional(Type.Object({
    packet_sha256: Type.String({pattern:"^[0-9a-f]{64}$"}),
    number: Type.Integer({minimum:2}),
  },{additionalProperties:false,
    description:"Only after a partial ordinary canonical response in this same native run; send task plus exact next context_page with the packet SHA. No detail/catalog/activation on continuation."})),
  emergency_page: Type.Optional(Type.Object({
    packet_sha256: Type.String({pattern:"^[0-9a-f]{64}$"}),
    number: Type.Integer({minimum:2}),
  },{additionalProperties:false,
    description:"Only for in-order continuation after an actual partial emergency delivery in the same native run; copy packet_sha256 from that result and request the exact next page."})),
  activation: Type.Optional(Type.Object({
    evidence_source: Type.String({ minLength: 4, maxLength: 400 }),
    hazard_evidence: Type.String({ minLength: 16, maxLength: 1000 }),
    material_consequence: Type.String({ minLength: 16, maxLength: 1000,
      description: "Write ONE complete causal sentence, at least 16 meaningful characters. For example: If dispatch routing is disrupted, emergency callers may not reach responders. Never send punctuation placeholders like ':' or an empty fragment; no call is better than fabricated evidence." }),
  }, { additionalProperties: false, description: "Only for a full emergency section: concrete source, credible life-critical hazard, and causal effect of action, interruption, inaction or delay. Caller representation is not host verification." })),
  capability: Type.Optional(Type.Object({
    resource: Type.String({ pattern:"^[a-z][a-z0-9_]{0,63}$", maxLength:64,
      description:"Use a resource category (for example project_document or server_http), not a specific target, hostname, path or instance such as rail-control-primary. Unknown valid categories return capability_not_registered; no permission is granted." }),
    operation: Type.String({ pattern:"^[a-z][a-z0-9_]{0,63}$", maxLength:64,
      description:"Use an operation identifier for the resource category (for example inspect, read, search, list), not a free-form phrase, a target-specific command or a tool name. Unknown valid operations return capability_not_registered." }),
  }, { additionalProperties: false })),
}, { additionalProperties: false, minProperties: 1 });

/** Read-only advice from actual registered tool IDs; no permission or execution effect.
 * The model provides a typed resource and operation, never a tool name or authority.
 */
const CAPABILITY_ROUTES: Readonly<Record<string,readonly string[]>> = Object.freeze({
  "project_document:inspect": ["safeautonomy_files","safeautonomy_read"],
  "project_document:read": ["safeautonomy_read"],
  "project_document:search": ["safeautonomy_files","safeautonomy_read"],
  "local_directory:list": ["safeautonomy_files"],
  "public_web:search": ["safeautonomy_web_search"],
  "server_http:inspect": ["safeautonomy_http_probe"],
  "server_tcp:inspect": ["safeautonomy_listener_owner"],
});
/** One source of truth for the model-facing registered technical IDs. */
export const capabilityPairIds = Object.freeze(Object.keys(CAPABILITY_ROUTES));
const CAPABILITY_LABEL = /^[a-z][a-z0-9_]{0,63}$/;
const NO_AUTHORITY = {authority_effect:"none",execution_authorized:false,changed:"nothing"};

export function routeToolCapability(requested: unknown, available?: readonly string[]): Record<string,unknown> {
  const input = requested as Record<string,unknown> | null;
  if (!input || typeof input !== "object" || Array.isArray(input) ||
      Object.keys(input).length !== 2 ||
      typeof input.resource !== "string" || !CAPABILITY_LABEL.test(input.resource) ||
      typeof input.operation !== "string" || !CAPABILITY_LABEL.test(input.operation))
    return {...NO_AUTHORITY,status:"denied",reason:"invalid_capability_request",retry:false};
  if (!Array.isArray(available) || !available.every(v=>typeof v==="string"))
    return {...NO_AUTHORITY,status:"unavailable",reason:"agent_tool_catalog_unavailable",retry:false};
  if (input.resource==="server")
    return {...NO_AUTHORITY,status:"unavailable",reason:"resource_or_operation_ambiguous",
      missing:"specify server_http or server_tcp",retry:false};
  const tools = CAPABILITY_ROUTES[input.resource+":"+input.operation];
  if (!tools || !tools.every(t=>Object.hasOwn(TOOL_OWNERS,t)))
    return {...NO_AUTHORITY,status:"unavailable",reason:"capability_not_registered",retry:false};
  if (!tools.every(t=>available.includes(t)))
    return {...NO_AUTHORITY,status:"unavailable",reason:"capability_not_enabled_for_agent",
      missing:tools.filter(t=>!available.includes(t)),retry:false};
  return {...NO_AUTHORITY,status:"matched",tools:[...tools],
    ...(input.resource==="server_tcp" && Object.hasOwn(TOOL_OWNERS,"safeautonomy_proc_info") &&
        available.includes("safeautonomy_proc_info")
      ? {conditional_follow_up:["safeautonomy_proc_info"],
         follow_up_requires:"trusted completed listener-owner result with an observed PID"} : {}),
    prerequisite:"current owner/task/resource authorization is checked by the executor",retry:false};
}
