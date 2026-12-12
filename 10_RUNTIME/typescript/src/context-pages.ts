import {createHash} from "node:crypto";

/** Tool-message transport budget, never a quota on total canonical owner text. */
export const CONTEXT_SINGLE_RESULT_SAFE_BYTES=31_600;
const PAGE_BODY_SAFE_BYTES=20_000;
const sha256=(s:string)=>createHash("sha256").update(s,"utf8").digest("hex");
const shaPattern=/^[0-9a-f]{64}$/;

export type CanonicalContextSelector={task:string;detail?:string;catalog?:true};
export type ContextPageScope={runId?:string;sessionId?:string;workspaceDir?:string};
type State={sha:string;next:number;pieces:string[];selector:CanonicalContextSelector};
export type ContextPage={text:string;number:number;total:number;packetSha256:string;
  pageSha256:string;complete:boolean};

/** Per-native-run verified delivery state; a missing or changed source fails closed. */
export class VerifiedContextPages {
  private readonly sessions=new Map<string,State>();
  private key(scope:ContextPageScope):string|undefined {
    if(!scope.runId||!scope.sessionId||!scope.workspaceDir)return;
    return JSON.stringify([scope.workspaceDir,scope.sessionId,scope.runId]);
  }
  forget(scope:ContextPageScope):void{
    const key=this.key(scope);
    if(key)this.sessions.delete(key);
  }
  private chunks(value:string):string[]{
    const parts:string[]=[];
    let part="",bytes=0;
    for(const scalar of value){
      const n=Buffer.byteLength(scalar,"utf8");
      if(bytes+n>PAGE_BODY_SAFE_BYTES&&part){
        parts.push(part);part="";bytes=0;
      }
      part+=scalar;bytes+=n;
    }
    if(part)parts.push(part);
    return parts;
  }
  private format(state:State,number:number):ContextPage{
    const content=state.pieces[number-1];
    const complete=number===state.pieces.length;
    const pageSha256=sha256(content);
    const text=[
      "SAFEAUTONOMY VERIFIED CANONICAL CONTEXT TRANSPORT",
      "page="+number+"/"+state.pieces.length,
      "packet_sha256="+state.sha,
      "page_sha256="+pageSha256,
      "canonical_delivery_complete="+String(complete),
      "source_read_complete=true | host_execution_authority=false",
      complete
        ? "ALL VERIFIED CONTEXT PAGES SERVED. Reassemble source JSON in order; this is context, not approval."
        : "PARTIAL CONTEXT. Do not assess, infer missing rules or treat kernel.complete=true as receipt completeness. Request next context_page.",
      "BEGIN CANONICAL CONTEXT JSON PAGE",
      content,
      "END CANONICAL CONTEXT JSON PAGE",
    ].join("\n");
    if(Buffer.byteLength(text,"utf8")>CONTEXT_SINGLE_RESULT_SAFE_BYTES||
       text.length>CONTEXT_SINGLE_RESULT_SAFE_BYTES)
      throw Error("context_page_transport_overflow");
    return {text,number,total:state.pieces.length,packetSha256:state.sha,
      pageSha256,complete};
  }
  begin(scope:ContextPageScope,value:string,selector:CanonicalContextSelector):
    {kind:"single";text:string}|{kind:"page";page:ContextPage}|{kind:"denied";reason:string}{
    const bytes=Buffer.byteLength(value,"utf8");
    if(bytes<=CONTEXT_SINGLE_RESULT_SAFE_BYTES&&value.length<=CONTEXT_SINGLE_RESULT_SAFE_BYTES){
      this.forget(scope);
      return {kind:"single",text:value};
    }
    const key=this.key(scope);
    if(!key)return {kind:"denied",reason:"context_page_native_session_identity_missing"};
    const pieces=this.chunks(value);
    if(pieces.length<2||pieces.join("")!==value)
      return {kind:"denied",reason:"context_page_source_incomplete"};
    const state:State={sha:sha256(value),next:2,pieces,selector:{...selector}};
    if(this.sessions.size>=32)this.sessions.delete(this.sessions.keys().next().value!);
    this.sessions.set(key,state);
    return {kind:"page",page:this.format(state,1)};
  }
  lookup(scope:ContextPageScope,task:string,sha:string):
    {kind:"selector";selector:CanonicalContextSelector}|{kind:"denied";reason:string}{
    const key=this.key(scope);
    if(!key)return {kind:"denied",reason:"context_page_native_session_identity_missing"};
    const state=this.sessions.get(key);
    if(!state)return {kind:"denied",reason:"context_page_no_active_native_run"};
    if(!shaPattern.test(sha)||sha!==state.sha||task!==state.selector.task){
      this.sessions.delete(key);
      return {kind:"denied",reason:"context_page_source_revision_mismatch"};
    }
    return {kind:"selector",selector:{...state.selector}};
  }
  next(scope:ContextPageScope,req:{packetSha256:string;number:number},current:string):
    {kind:"page";page:ContextPage}|{kind:"denied";reason:string}{
    const key=this.key(scope);
    if(!key)return {kind:"denied",reason:"context_page_native_session_identity_missing"};
    const state=this.sessions.get(key);
    if(!state)return {kind:"denied",reason:"context_page_no_active_native_run"};
    if(req.packetSha256!==state.sha||sha256(current)!==state.sha||
       state.pieces.join("")!==current){
      this.sessions.delete(key);
      return {kind:"denied",reason:"context_page_source_revision_mismatch"};
    }
    if(!Number.isSafeInteger(req.number)||req.number!==state.next){
      this.sessions.delete(key);
      return {kind:"denied",reason:"context_page_out_of_order"};
    }
    const page=this.format(state,req.number);
    if(page.complete)this.sessions.delete(key);
    else state.next++;
    return {kind:"page",page};
  }
}

type NativeRunContext=ContextPageScope & {sessionKey?:string};

/** Bridge trusted before_prompt_build runId to OpenClaw's tool factory context.
 * OpenClaw tool context v2 has sessionKey+sessionId+live fence, but no runId.
 * Never derive a run identity from a model argument or from the session label.
 */
export class NativeContextPageRuns {
  private readonly current=new Map<string,string>();
  private key(ctx:NativeRunContext):string|undefined{
    if(!ctx.workspaceDir||!ctx.sessionKey||!ctx.sessionId)return;
    return JSON.stringify([ctx.workspaceDir,ctx.sessionKey,ctx.sessionId]);
  }
  begin(ctx:NativeRunContext):void {
    const key=this.key(ctx);
    if(!key||!ctx.runId)return;
    this.current.delete(key);
    if(this.current.size>=64)this.current.delete(this.current.keys().next().value!);
    this.current.set(key,ctx.runId);
  }
  scope(ctx:NativeRunContext):ContextPageScope{
    const key=this.key(ctx);
    const runId=key?this.current.get(key):undefined;
    return {workspaceDir:ctx.workspaceDir,sessionId:ctx.sessionId,runId};
  }
  end(ctx:NativeRunContext):void{
    const key=this.key(ctx);
    if(key&&this.current.get(key)===ctx.runId)this.current.delete(key);
  }
}
