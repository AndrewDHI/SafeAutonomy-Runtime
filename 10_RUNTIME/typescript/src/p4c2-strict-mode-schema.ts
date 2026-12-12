/** P4-C2 active host/tool schema: seven mutually exclusive context modes.
 *
 * Imported by the current safeautonomy_context registration and native tool
 * factory. Exact argument shape does not establish host authorization,
 * incident facts, admissibility, HEC or execution permission.
 */
import { Type } from "typebox";
import { contextTasks, capabilityPairIds } from "./context-tool.js";

const task = Type.Union(contextTasks.map((t) => Type.Literal(t)));
const normalTasks = contextTasks.filter((t) => t !== "emergency_safety_decision");
const nonEmergencyTask = Type.Union(normalTasks.map((t) => Type.Literal(t)));
const exactSection = Type.String({
  pattern: "^[a-z][a-z0-9_]*\\.[a-z][a-z0-9_.]*$", maxLength:160,
});
const category = Type.String({pattern:"^[a-z][a-z0-9_]{0,63}$",maxLength:64});
export const p4c2ModeSchema = Type.Union([
  Type.Object({mode: Type.Literal("plan"),task},{additionalProperties:false}),
  Type.Object({mode: Type.Literal("task_context"),task:nonEmergencyTask},
              {additionalProperties:false}),
  Type.Object({mode: Type.Literal("section"),section_id: exactSection},
              {additionalProperties:false}),
  Type.Object({mode: Type.Literal("index"),domain:category},
              {additionalProperties:false}),
  Type.Object({mode: Type.Literal("emergency"),
    activation: Type.Object({
      evidence_source: Type.String({minLength:4,maxLength:400}),
      hazard_evidence: Type.String({minLength:16,maxLength:1000}),
      material_consequence: Type.String({minLength:16,maxLength:1000}),
    },{additionalProperties:false})
  },{additionalProperties:false}),
  Type.Object({mode: Type.Literal("continue"),
    cursor:Type.String({pattern:"^[A-Za-z0-9_-]{32,160}$"})
  },{additionalProperties:false}),
  Type.Object({mode: Type.Literal("capability"),
    capability:Type.Object({resource:category,operation:category},
      {additionalProperties:false,
       description:"Use exact registered technical resource:operation pairs: " +
         capabilityPairIds.join(", ") +
         ". Preserve singular identifiers. Unknown labels may return unavailable; capability lookup grants no authority."})
  },{additionalProperties:false}),
],{description:"Strict host-mediated read-only SafeAutonomy context routing"});

export const modeNames=Object.freeze([
  "plan","task_context","section","index","emergency","continue","capability"
] as const);
