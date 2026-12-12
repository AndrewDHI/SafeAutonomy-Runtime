/** P4-C3 candidate: one NEXT_CALL transport for all canonical source packets.
 * Host-only temporary per-native-run state. NOT a permission checker:
 * caller must obtain a current native v2 fence and freshly recompute the
 * entire packet and all registered owner source revisions on every call.
 *
 * This replaces (when wired and accepted) the two separate transport
 * interfaces; it does not change old R9B code or weaken legacy gates.
 */
import {createHash, randomBytes} from "node:crypto";

const sha256 = (value:string) =>
  createHash("sha256").update(value,"utf8").digest("hex");
const HASH=/^[0-9a-f]{64}$/;
const TOKEN=/^[A-Za-z0-9_-]{32,160}$/;
const MAX_TOOL_BYTES=31_600; // Per-call transport, NOT total owner text.
const PAGE_BODY_BYTES=28_000; // Per-call transport, NOT total owner text; 3600-byte header reserve.

export type NativeScope={
  runId?:string; sessionId?:string; workspaceDir?:string;
};
export type VerifiedSourcePacket={
  mode:"task_context"|"section"|"emergency";
  text:string;
  /** The full set of registered owner hashes, recomputed from disk at each call. */
  sourceRevisionSha256:string;
  /** Exact canonical registry/policy digest, recomputed from disk at each call. */
  policySha256:string;
  /** Internal route key, never model supplied. */
  selector:string;
};
export type NextPage={
  text:string; number:number; total:number;
  pageSha256:string;packetSha256:string;
  sourceRevisionSha256:string;policySha256:string;
  nextCall?:string;
  canonicalDeliveryComplete:boolean;
};
type State={
  key:string; token:string;
  next:number;pieces:string[];
  packetSha:string;revision:string;policy:string;
  mode:VerifiedSourcePacket["mode"];selector:string;
};
export type Delivery=
  |{kind:"single";page:NextPage}
  |{kind:"page";page:NextPage}
  |{kind:"denied";reason:string};
export class UnifiedVerifiedNextCall {
  private readonly sessions=new Map<string,State>();
  private key(scope:NativeScope):string|undefined{
    if(typeof scope?.runId!=="string"||!scope.runId||
       typeof scope?.sessionId!=="string"||!scope.sessionId||
       typeof scope?.workspaceDir!=="string"||!scope.workspaceDir)return;
    return JSON.stringify([scope.workspaceDir,scope.sessionId,scope.runId]);
  }
  forget(scope:NativeScope):void{
    const key=this.key(scope);
    if(key)this.sessions.delete(key);
  }
  private validPacket(p:VerifiedSourcePacket):boolean{
    return !!p && typeof p.text==="string" &&
      ["task_context","section","emergency"].includes(p.mode) &&
      typeof p.selector==="string" && p.selector.length>0 &&
      HASH.test(p.sourceRevisionSha256) && HASH.test(p.policySha256);
  }
  private split(content:string):string[]{
    const parts:string[]=[];let current="",bytes=0;
    for(const scalar of content){
      const count=Buffer.byteLength(scalar,"utf8");
      if(bytes+count>PAGE_BODY_BYTES && current){
        parts.push(current);current="";bytes=0;
      }
      current+=scalar;bytes+=count;
    }
    if(current)parts.push(current);
    return parts;
  }
  private nextToken():string{
    return randomBytes(24).toString("base64url");
  }
  private format(st:State,number:number):NextPage{
    const chunk=st.pieces[number-1];
    const complete=number===st.pieces.length;
    // A cursor is host-generated and one-use; it is NEVER source text.
    const nextCall=complete?undefined:st.token;
    const content=[
      "SAFEAUTONOMY VERIFIED CANONICAL NEXT_CALL TRANSPORT",
      "mode="+st.mode,
      "selector="+st.selector,
      "page="+number+"/"+st.pieces.length,
      "packet_sha256="+st.packetSha,
      "policy_sha256="+st.policy,
      "registered_owners_sha256="+st.revision,
      "page_sha256="+sha256(chunk),
      "canonical_delivery_complete="+String(complete),
      "source_read_complete=true | host_execution_authority=false",
      "NEXT_CALL="+(nextCall??"null"),
      complete?"ALL VERIFIED CANONICAL PAGES DELIVERED. No continuation is available. NEXT_CALL=null ends this packet. If the applicable rule is known but a fact about the target lacks evidence, report that fact as unestablished and finish the assessment. Read another canonical source only for a specific unanswered question about the rule itself whose answer could change the assessment, using a separately host-admitted canonical route. Do not repeat completed reads or bypass denials. Delivery is not permission, HEC or incident proof.":
        "PARTIAL CANONICAL TEXT: Do not assess until all pages arrive. Use ONLY the exact returned NEXT_CALL.",
      "BEGIN CANONICAL CONTENT PAGE",
      chunk,
      "END CANONICAL CONTENT PAGE",
    ].join("\n");
    if(Buffer.byteLength(content,"utf8")>MAX_TOOL_BYTES || content.length>MAX_TOOL_BYTES)
      throw Error("next_call_per_message_transport_overflow");
    return {text:content,number,total:st.pieces.length,
      pageSha256:sha256(chunk),packetSha256:st.packetSha,
      sourceRevisionSha256:st.revision,policySha256:st.policy,
      ...(nextCall?{nextCall}:{}),canonicalDeliveryComplete:complete};
  }
  begin(scope:NativeScope,packet:VerifiedSourcePacket):Delivery{
    const key=this.key(scope);
    if(!key)return {kind:"denied",reason:"next_call_native_identity_unavailable"};
    if(!this.validPacket(packet))
      return {kind:"denied",reason:"next_call_source_revision_unverified"};
    // A new canonical route invalidates old partial source state in this run.
    this.sessions.delete(key);
    const pieces=this.split(packet.text);
    if(pieces.join("")!==packet.text || !pieces.length)
      return {kind:"denied",reason:"next_call_source_incomplete"};
    const state:State={key,token:this.nextToken(),next:2,pieces,
      packetSha:sha256(packet.text),revision:packet.sourceRevisionSha256,
      policy:packet.policySha256,mode:packet.mode,selector:packet.selector};
    if(pieces.length===1)return {kind:"single",page:this.format(state,1)};
    if(this.sessions.size>=32)this.sessions.delete(this.sessions.keys().next().value!);
    this.sessions.set(key,state);
    return {kind:"page",page:this.format(state,1)};
  }
  next(scope:NativeScope,cursor:unknown,packet:VerifiedSourcePacket):Delivery{
    const key=this.key(scope);
    if(!key)return {kind:"denied",reason:"next_call_native_identity_unavailable"};
    const st=this.sessions.get(key);
    if(!st)return {kind:"denied",reason:"next_call_no_active_native_packet"};
    // Every malformed continuation invalidates state, not just the call.
    const invalidate=(reason:string):Delivery=>{
      this.sessions.delete(key);return {kind:"denied",reason};
    };
    if(typeof cursor!=="string"||!TOKEN.test(cursor)||cursor!==st.token)
      return invalidate("next_call_cursor_mismatch_or_replay");
    if(!this.validPacket(packet)||packet.policySha256!==st.policy ||
       packet.sourceRevisionSha256!==st.revision||
       packet.mode!==st.mode || packet.selector!==st.selector ||
       sha256(packet.text)!==st.packetSha||
       st.pieces.join("")!==packet.text)
      return invalidate("next_call_source_or_owner_revision_changed");
    // Consume the previously presented cursor before generating the next one.
    const number=st.next;
    if(number<2||number>st.pieces.length)
      return invalidate("next_call_state_out_of_order");
    st.token=this.nextToken();
    st.next+=1;
    try{
      const page=this.format(st,number);
      if(page.canonicalDeliveryComplete)this.sessions.delete(key);
      return {kind:"page",page};
    }catch{
      return invalidate("next_call_transport_failed");
    }
  }
}
