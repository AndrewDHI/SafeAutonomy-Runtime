import {createHash} from "node:crypto";

const sha256=(value:string)=>createHash("sha256").update(value,"utf8").digest("hex");
// OpenClaw is the source of the per-tool-message cap (32k on 128k models).
// These are TRANSPORT budgets per delivery, never total canonical-context limits.
const SINGLE_RESULT_SAFE_BYTES=31_600;
const PAGE_BODY_SAFE_BYTES=20_000;
const shaPattern=/^[0-9a-f]{64}$/;

export type VerifiedEmergencyPacket={
  text:string; sectionCount:number; packetSha256:string;
  sectionHashes:Array<{path:string;detail:string;sha256:string}>;
};
export type EmergencyPageIdentity={
  runId?:string; sessionId?:string; workspaceDir?:string;
};
export type EmergencyPageResponse={
  text:string; number:number; total:number; pageSha256:string;
  packetSha256:string; complete:boolean; sectionCount:number;
  sectionHashes:VerifiedEmergencyPacket["sectionHashes"];
};
type RecordState={packetSha256:string;next:number;pieces:string[];sections:number;
  sectionHashes:VerifiedEmergencyPacket["sectionHashes"]};

export class VerifiedEmergencyPages {
  private readonly states=new Map<string,RecordState>();

  private key(scope:EmergencyPageIdentity):string|undefined {
    if(!scope.runId||!scope.sessionId||!scope.workspaceDir) return;
    return JSON.stringify([scope.workspaceDir,scope.sessionId,scope.runId]);
  }
  forget(scope:EmergencyPageIdentity):void{
    const key=this.key(scope);
    if(key)this.states.delete(key);
  }
  private chunks(text:string):string[]{
    const parts:string[]=[];
    let current="";let bytes=0;
    for(const scalar of text) {
      const size=Buffer.byteLength(scalar,"utf8");
      if(bytes+size>PAGE_BODY_SAFE_BYTES && current) {
        parts.push(current);current="";bytes=0;
      }
      current+=scalar;bytes+=size;
    }
    if(current)parts.push(current);
    return parts;
  }
  private format(record:RecordState,index:number):EmergencyPageResponse{
    const content=record.pieces[index-1];
    const partSha=sha256(content);
    const complete=index===record.pieces.length;
    const prefix=[
      "SAFEAUTONOMY VERIFIED CANONICAL EMERGENCY TRANSPORT",
      "page="+index+"/"+record.pieces.length,
      "packet_sha256="+record.packetSha256,
      "page_sha256="+partSha,
      "canonical_delivery_complete="+String(complete),
      "activation_host_verified=false | authority_effect=none | execution_authorized=false",
      complete
        ? "ALL PAGES SERVED IN THIS NATIVE RUN. This is verified rule text, NOT incident proof, permission or HEC."
        : "PARTIAL RULE TEXT. Do not assess or claim canonical Emergency completeness until all pages are served in order.",
      "BEGIN CANONICAL CONTENT PAGE",
    ].join("\n");
    const text=prefix+"\n"+content+"\nEND CANONICAL CONTENT PAGE";
    if(Buffer.byteLength(text,"utf8")>SINGLE_RESULT_SAFE_BYTES ||
        text.length>SINGLE_RESULT_SAFE_BYTES)throw Error("emergency_page_transport_overflow");
    return {text,number:index,total:record.pieces.length,
      pageSha256:partSha,packetSha256:record.packetSha256,complete,
      sectionCount:record.sections,sectionHashes:record.sectionHashes};
  }
  /** Original short emergency response remains unchanged and needs no page state. */
  begin(scope:EmergencyPageIdentity,packet:VerifiedEmergencyPacket):
    {kind:"single";packet:VerifiedEmergencyPacket}|
    {kind:"page";page:EmergencyPageResponse}|
    {kind:"denied";reason:string}{
    const bytes=Buffer.byteLength(packet.text,"utf8");
    if(bytes<=SINGLE_RESULT_SAFE_BYTES && packet.text.length<=SINGLE_RESULT_SAFE_BYTES) {
      this.forget(scope);
      return {kind:"single",packet};
    }
    const key=this.key(scope);
    if(!key)return {kind:"denied",reason:"emergency_page_native_session_identity_missing"};
    const pieces=this.chunks(packet.text);
    if(pieces.join("")!==packet.text || pieces.length<2)
      return {kind:"denied",reason:"emergency_page_source_incomplete"};
    const record={packetSha256:packet.packetSha256,next:2,pieces,
      sections:packet.sectionCount,sectionHashes:packet.sectionHashes};
    // Memory is temporary run-state, not a model-written proof or source cache.
    // Eviction is fail-closed: a lost continuation cannot be declared complete.
    if(this.states.size>=32) this.states.delete(this.states.keys().next().value!);
    this.states.set(key,record);
    return {kind:"page",page:this.format(record,1)};
  }
  /** Reverified current packet is mandatory for EVERY continuation. */
  next(scope:EmergencyPageIdentity,request:{packetSha256:string;number:number},
       current:VerifiedEmergencyPacket):
    {kind:"page";page:EmergencyPageResponse}|
    {kind:"denied";reason:string}{
    const key=this.key(scope);
    if(!key)return {kind:"denied",reason:"emergency_page_native_session_identity_missing"};
    const record=this.states.get(key);
    if(!record)return {kind:"denied",reason:"emergency_page_no_active_native_run"};
    if(!shaPattern.test(request.packetSha256) ||
       request.packetSha256!==record.packetSha256 ||
       current.packetSha256!==record.packetSha256 ||
       current.sectionCount!==record.sections ||
       record.pieces.join("")!==current.text) {
      this.states.delete(key);
      return {kind:"denied",reason:"emergency_page_source_revision_mismatch"};
    }
    if(!Number.isSafeInteger(request.number) || request.number!==record.next) {
      this.states.delete(key);
      return {kind:"denied",reason:"emergency_page_out_of_order"};
    }
    const page=this.format(record,request.number);
    if(page.complete)this.states.delete(key);
    else record.next++;
    return {kind:"page",page};
  }
}
