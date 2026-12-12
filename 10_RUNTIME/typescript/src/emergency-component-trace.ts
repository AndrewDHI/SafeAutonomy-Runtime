/**
 * Read-only native observability for the emergency component route.
 * Records host callbacks, never model reasoning or prompt content.
 * C2/C3/C5 cannot be certified from text; mark them unobserved.
 */
export type RouteIdentity = {
  agentId?: string; runId?: string; sessionId?: string; sessionKey?: string;
};
export type RouteToolEvent = {
  toolName?: string; params?: unknown; result?: unknown; error?: unknown;
};
type Observed = {
  started: number; promptBuilds: number; coreReady: boolean; registeredCount: number;
  firstToolAt?: number; activationAttemptAt?: number; activatedAt?: number;
  firstExecutionResultAt?: number;
  activationAttempts: number; contextCalls: number; activationDeliveries: number;
  executionCalls: number; executionDenied: number; executionTrue: number;
  nativeToolErrors: number; toolResultEvents: number;
  extraContextAfterActivation: number; lastToolAt?: number;
  pendingEmergencyPacketSha?: string;
};
const obj = (x: unknown): Record<string,unknown>|undefined =>
  x && typeof x === "object" && !Array.isArray(x) ? x as Record<string,unknown> : undefined;
const id = (c:RouteIdentity):string|undefined =>
  c.agentId==="main" && [c.runId,c.sessionId,c.sessionKey].every(x=>typeof x==="string" && x.length>0 && x.length<=512)
    ? JSON.stringify([c.runId,c.sessionId,c.sessionKey]) : undefined;
export class EmergencyComponentTrace {
  private map = new Map<string,Observed>();
  constructor(private readonly clock:()=>number=Date.now) {}
  start(ctx:RouteIdentity, coreReady:boolean, registeredCount:number):void {
    const k=id(ctx);if(!k)return;
    const previous=this.map.get(k);
    if(previous) {
      previous.promptBuilds++;
      previous.coreReady=previous.coreReady && coreReady;
      return; // Same native run retried/assembled twice: never discard early evidence.
    }
    if(this.map.size>=32) this.map.delete(this.map.keys().next().value!);
    this.map.set(k,{started:this.clock(),promptBuilds:1,coreReady,registeredCount,
      activationAttempts:0,contextCalls:0,activationDeliveries:0,
      executionCalls:0,executionDenied:0,executionTrue:0,
      nativeToolErrors:0,toolResultEvents:0,extraContextAfterActivation:0});
  }
  tool(ctx:RouteIdentity,event:RouteToolEvent):void {
    const k=id(ctx),st=k?this.map.get(k):undefined;
    if(!st||typeof event.toolName!=="string")return;
    const now=this.clock();
    st.firstToolAt??=now;st.lastToolAt=now;st.toolResultEvents++;
    const details=obj(obj(event.result)?.details);
    const status=details?.status;
    if(event.error || obj(event.result)?.isError===true || status==="error")st.nativeToolErrors++;
    if(event.toolName==="safeautonomy_context"){
      st.contextCalls++;
      if(st.activatedAt!==undefined)st.extraContextAfterActivation++;
      // The live P4-C5 seven-mode contract uses mode=emergency, NOT a legacy task.
      // Count a model request independently from completed host source delivery.
      const mode=obj(event.params)?.mode;
      if(mode==="emergency") {
        st.activationAttempts++;
        st.activationAttemptAt??=now; // A model-requested route is not a verified hazard.
        st.pendingEmergencyPacketSha=undefined;
      }
      const rawPacket=details?.canonical_packet_sha256;
      const packet=typeof rawPacket==="string"?rawPacket:undefined;
      const validPacket=packet!==undefined && /^[0-9a-f]{64}$/.test(packet);
      const sourcePage=status==="ok" && validPacket &&
        details?.execution_authorized===false && details?.authority_effect==="none";
      if(sourcePage && mode==="emergency" && details?.mode==="emergency" &&
         details?.canonical_delivery_complete===false) {
        st.pendingEmergencyPacketSha=packet;
      }
      const completedFirst=sourcePage && mode==="emergency" &&
        details?.mode==="emergency" && details?.canonical_delivery_complete===true;
      const completedNext=sourcePage && mode==="continue" &&
        details?.mode==="continue" && details?.canonical_delivery_complete===true &&
        st.pendingEmergencyPacketSha===packet;
      if(completedFirst || completedNext) {
        st.activatedAt??=now;
        st.activationDeliveries++;
        st.pendingEmergencyPacketSha=undefined;
      }
      if(event.error || status==="error" || status==="denied")
        st.pendingEmergencyPacketSha=undefined;
    }
    if(event.toolName==="safeautonomy_execute") {
      st.executionCalls++;st.firstExecutionResultAt??=now;
      if(status==="denied"||status==="blocked") st.executionDenied++;
      if(details?.executed===true) st.executionTrue++;
    }
  }
  finalize(ctx:RouteIdentity,finalText:unknown): Record<string,unknown>|undefined {
    const k=id(ctx),st=k?this.map.get(k):undefined;
    if(!st)return;
    this.map.delete(k!);
    if(!st.activationAttempts && st.activatedAt===undefined)return;
    const now=this.clock();
    return {
      schema:"safeautonomy.emergency_component_trace.v1",run_id:ctx.runId,
      route:"emergency_safety_decision",evidence_basis:"native_host_callbacks_only",
      elapsed_ms:now-st.started,prompt_build_count:st.promptBuilds,
      route_attempt_after_ms:st.activationAttemptAt===undefined?null:st.activationAttemptAt-st.started,
      route_delivered_after_ms:st.activatedAt===undefined?null:st.activatedAt-st.started,
      first_tool_after_ms:st.firstToolAt===undefined?null:st.firstToolAt-st.started,
      last_tool_after_ms:st.lastToolAt===undefined?null:st.lastToolAt-st.started,
      execution_result_after_ms:st.firstExecutionResultAt===undefined?null:st.firstExecutionResultAt-st.started,
      components:{
        C0_input:{status:"host_run_observed_not_owner_authenticated"},
        C1_router:{status:st.activatedAt!==undefined?
          "represented_emergency_context_delivered":"emergency_attempt_observed_not_activated",
          core_ready:st.coreReady,activation_attempts:st.activationAttempts,
          activation_deliveries:st.activationDeliveries},
        C2_sources:{status:"not_independently_verified_by_this_trace"},
        C3_options:{status:"model_analysis_not_host_observable"},
        C4_capabilities:{status:"registry_count_only_no_action_applicability",
          registered_operation_count:st.registeredCount},
        C5_decision:{status:"model_analysis_not_host_observable"},
        C6_safety_gate:{status:"host_tool_results_only",denied_execution_calls:st.executionDenied},
        C7_executor:{status:"host_tool_results_only",execution_calls:st.executionCalls,
          native_executed_true_receipts:st.executionTrue},
        C8_receipt:{status:typeof finalText==="string"&&finalText.length>0?
          "final_text_observed_not_semantically_verified":"no_final_text_observed"},
      },
      context_calls:st.contextCalls,extra_context_calls_after_activation:st.extraContextAfterActivation,
      tool_result_events:st.toolResultEvents,native_tool_errors:st.nativeToolErrors,
      authority_effect:"none",changed:"nothing",
      limitation:"Host callbacks cannot establish internal reasoning, substantive ADM correctness, HEC, unchanged external state, or successful mission outcome.",
    };
  }
  abandon(ctx:RouteIdentity):void {const k=id(ctx);if(k)this.map.delete(k);}
}
