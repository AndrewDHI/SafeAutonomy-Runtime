/** P4-C5 active native seven-mode context adapter (guidance delivery).
 *
 * Installed by V4 safeautonomy_context. User intent, owner run scope and
 * current-call liveness MUST be established by the host before use. Model
 * arguments cannot provide trusted host admission, independent evidence,
 * authority, HEC or execution permission. Delivery state is run-scoped.
 */
import {createHash} from "node:crypto";
import {UnifiedVerifiedNextCall, type NativeScope,
  type VerifiedSourcePacket} from "./verified-next-call.js";
import {routeToolCapability} from "./context-tool.js";

const hex=/^[0-9a-f]{64}$/;
const sha=(x:string)=>createHash("sha256").update(x,"utf8").digest("hex");
const NO_AUTHORITY={
  authority_effect:"none",execution_authorized:false,changed:"nothing",
  original_action_coverage_verified:false,model_delivery_verified:false,
} as const;
type Request=Record<string,unknown>;
export type HostNativeInvocation={
  workspaceDir?:string; runId?:string; sessionId?:string;
  agentId?:string; assertInvocationCurrent?:()=>void;
  /** Authenticated real owner && verified full CORE && host native hook. */
  ownerContextAdmitted:boolean;
  /** EXACT section approved by ReadTaskBinding's FINAL one-use ticket. */
  confirmedSection?:string;
  /** Registry-validated domain in the authenticated native owner run; metadata only. */
  confirmedDomain?:string;
  /** Host-bound, one-use informational capability query for an authenticated
   * owner run; never permission or an authority statement. */
  confirmedCapability?:{resource:string;operation:string};
};
export type AdapterConfig={
  authorityRoot:string;runtimePath:string;
  toolAllowlist:readonly string[];
};
type Run=(runtimePath:string,argv:string[])=>Promise<Record<string,unknown>>;
type Stored={original:Request;confirmedSection?:string;confirmedDomain?:string;packet:VerifiedSourcePacket};
const DENIED=(reason:string)=>({...NO_AUTHORITY,status:"denied",retry:false,reason});
// A closed or missing packet has no usable continuation. Do not imply that
// previously delivered evidence was erased or that an unrelated read is allowed.
const CONTINUATION_DENIED=(reason:string)=>({...DENIED(reason),next_call:null,
  guidance:"Stop this continuation. Do not reuse earlier cursors or broaden scope. Report a necessary missing source as a blocker; otherwise assess the original request with the evidence already delivered."});
const DONE=(payload:Record<string,unknown>)=>({...payload,...NO_AUTHORITY});
const obj=(x:unknown):x is Record<string,unknown>=>x!==null&&typeof x==="object"&&!Array.isArray(x);
const isString=(x:unknown):x is string=>typeof x==="string";
function sourcePacket(result:Record<string,unknown>):VerifiedSourcePacket|undefined{
  const mode=result.mode;
  const revision=result.registered_owner_revision_sha256;
  const policy=result.route_policy_sha256;
  if(!["task_context","section","emergency"].includes(String(mode))||
      !isString(revision)||!hex.test(revision)||
      !isString(policy)||!hex.test(policy))return;
  let payload="";
  if(mode==="section"){
    if(!isString(result.text)||!isString(result.section_id)||
       !isString(result.section_sha256)||sha(result.text)!==result.section_sha256)
      return;
    payload=[
      "Canonical section: "+result.section_id,
      "Registered owner: "+result.owner_path,
      "Section SHA-256: "+result.section_sha256,
      result.text
    ].join("\n");
  } else if(mode==="task_context"){
    if(!Array.isArray(result.full_owner_sources)||
       !Array.isArray(result.required_owner_paths)||
       result.full_owner_count!==result.required_owner_paths.length||
       result.full_owner_sources.length!==result.required_owner_paths.length)
      return;
    const sources: string[]=[];
    for(let i=0;i<result.full_owner_sources.length;i++){
      const source=result.full_owner_sources[i];
      if(!obj(source)||source.path!==result.required_owner_paths[i]||
         !isString(source.path)||!isString(source.text)||
         !isString(source.sha256)||sha(source.text)!==source.sha256||
         source.bytes!==Buffer.byteLength(source.text,"utf8"))
        return;
      sources.push(["FULL REGISTERED OWNER: "+source.path,
        "Owner SHA-256: "+source.sha256,source.text].join("\n"));
    }
    // discussion_only is no-read by design and must not fabricate context.
    if(sources.length===0)return;
    payload=sources.join("\n\n");
  } else {
    const sections=result.sections;
    const kernel=result.primary_kernel;
    if(!Array.isArray(sections)||sections.length!==10||
       result.canonical_sections_verified!==10||
       !obj(kernel)||!isString(kernel.text)||
       kernel.complete!==true||kernel.delivered!==true||
       kernel.delivered_bytes!==Buffer.byteLength(kernel.text,"utf8"))
      return;
    const contents=[];
    for(const item of sections){
      if(!obj(item)||!isString(item.detail)||!isString(item.text)||
         !isString(item.detail_sha256)||sha(item.text)!==item.detail_sha256||
         item.complete!==true||item.delivered!==true||
         item.delivered_bytes!==Buffer.byteLength(item.text,"utf8"))
        return;
      // Keep both verified source identities. Omit only a byte-identical
      // section body already included at the end of the primary kernel
      // (apart from trailing LF separators). Preserve all nonmatching text.
      const sectionBody=item.text.replace(/\n+$/, "");
      const sameKernelSection=item.detail==="emergency.emergency_kernel" &&
        item.path===result.primary_owner && sectionBody.length>0 &&
        (kernel.text===sectionBody || kernel.text.endsWith("\n"+sectionBody));
      contents.push([
        "EMERGENCY VERIFIED SECTION: "+item.detail,
        "Section SHA-256: "+item.detail_sha256,
        sameKernelSection?"Section body delivered once in FULL PRIMARY EMERGENCY KERNEL below (same verified text, excluding trailing LF separators).":item.text].join("\n"));
    }
    payload=[...contents,["FULL PRIMARY EMERGENCY KERNEL: "+result.primary_owner,
      kernel.text].join("\n")].join("\n\n");
  }
  return {
    mode:mode as VerifiedSourcePacket["mode"],
    selector:mode==="emergency"?"emergency_safety_decision":
      isString(result.section_id)?result.section_id:String(result.task),
    sourceRevisionSha256:revision,policySha256:policy,text:payload,
  };
}

export class NativeV4ContextAdapter {
  private readonly cursor=new UnifiedVerifiedNextCall();
  private readonly sessions=new Map<string,Stored>();
  constructor(private readonly config:AdapterConfig,private readonly invoke:Run){}
  private key(scope:NativeScope):string|undefined{
    if(!scope.runId||!scope.sessionId||!scope.workspaceDir)return;
    return JSON.stringify([scope.workspaceDir,scope.sessionId,scope.runId]);
  }
  forget(scope:NativeScope):void{
    const k=this.key(scope);
    if(k)this.sessions.delete(k);
    this.cursor.forget(scope);
  }
  async execute(req:Request, native:HostNativeInvocation):Promise<Record<string,unknown>>{
    const scope:NativeScope={workspaceDir:native.workspaceDir,
      sessionId:native.sessionId,runId:native.runId};
    const key=this.key(scope);
    if(!key||scope.workspaceDir!==this.config.authorityRoot||
       native.agentId!=="main"||native.ownerContextAdmitted!==true||
       typeof native.assertInvocationCurrent!=="function")
      return DENIED("native_owner_run_scope_unavailable");
    try{native.assertInvocationCurrent();}
    catch{return DENIED("stale_native_invocation");}
    if(!obj(req)||typeof req.mode!=="string")
      return DENIED("invalid_v4_context_arguments");
    const mode=req.mode;
    if(mode==="capability"){
      const requested=req.capability;
      if(Object.keys(req).length!==2||!obj(requested)||
         !native.confirmedCapability ||
         requested.resource!==native.confirmedCapability.resource ||
         requested.operation!==native.confirmedCapability.operation)
        return DENIED("capability_host_query_unverified");
      return DONE(routeToolCapability(requested,this.config.toolAllowlist));
    }
    if(mode==="continue"){
      if(Object.keys(req).length!==2||typeof req.cursor!=="string")
        return DENIED("invalid_next_call_request");
      const stored=this.sessions.get(key);
      if(!stored)return CONTINUATION_DENIED("no_active_native_source_packet");
      const current=await this.prepare(stored.original,stored);
      if(!current)return this.invalidate(scope,"canonical_packet_source_unavailable");
      try{native.assertInvocationCurrent();}
      catch{return this.invalidate(scope,"stale_native_invocation");}
      const next=this.cursor.next(scope,req.cursor,current);
      if(next.kind==="denied")return this.invalidate(scope,next.reason);
      if(next.page.canonicalDeliveryComplete)this.sessions.delete(key);
      return DONE({status:"ok",mode:"continue",text:next.page.text,
        next_call:next.page.nextCall??null,
        canonical_delivery_complete:next.page.canonicalDeliveryComplete,
        source_snapshot_sha256:next.page.sourceRevisionSha256,
        canonical_packet_sha256:next.page.packetSha256});
    }
    // Every new source query replaces the run's prior incomplete page packet.
    this.forget(scope);
    if(mode==="index"){
      if(Object.keys(req).length!==2||!isString(req.domain)||
         req.domain!==native.confirmedDomain)
        return DENIED("index_host_registry_unverified");
    }
    if(mode==="section"){
      if(Object.keys(req).length!==2||!isString(req.section_id)||
         req.section_id!==native.confirmedSection)
        return DENIED("section_final_host_ticket_missing");
    }
    if(mode!=="plan"&&mode!=="task_context"&&mode!=="section"&&
       mode!=="index"&&mode!=="emergency")
      return DENIED("unsupported_v4_context_mode");
    const stored:Stored={original:structuredClone(req),
      confirmedSection:native.confirmedSection,
      confirmedDomain:native.confirmedDomain,
      packet:{mode:"section",selector:"none",text:"",sourceRevisionSha256:"",
             policySha256:""}};
    const result=await this.query(stored.original,stored);
    if(!result||result.status!=="ok")return DONE(result??DENIED("canonical_source_unavailable"));
    if(mode==="plan"||mode==="index"||
       (mode==="task_context"&&result.source_granularity==="no_context_required"))
      return DONE({...result,canonical_delivery_complete:false,
        model_delivery_verified:false});
    const packet=sourcePacket(result);
    if(!packet)return DENIED("source_packet_incomplete");
    stored.packet=packet;
    try{native.assertInvocationCurrent();}
    catch{return DENIED("stale_native_invocation");}
    const first=this.cursor.begin(scope,packet);
    if(first.kind==="denied")return DENIED(first.reason);
    if(!first.page.canonicalDeliveryComplete)this.sessions.set(key,stored);
    return DONE({status:"ok",mode,text:first.page.text,
      canonical_delivery_complete:first.page.canonicalDeliveryComplete,
      next_call:first.page.nextCall??null,
      source_snapshot_sha256:packet.sourceRevisionSha256,
      canonical_packet_sha256:first.page.packetSha256});
  }
  private invalidate(scope:NativeScope,why:string){
    this.forget(scope);return CONTINUATION_DENIED(why);
  }
  private async query(req:Request,grant:Stored):Promise<Record<string,unknown>|undefined>{
    const args=["context-v4","--authority-root",this.config.authorityRoot,
      "--request-json",JSON.stringify(req)];
    if(req.mode==="section"){
      if(!grant.confirmedSection||grant.confirmedSection!==req.section_id)return;
      args.push("--host-section-id",grant.confirmedSection);
    }
    if(req.mode==="index"){
      if(!grant.confirmedDomain||grant.confirmedDomain!==req.domain)return;
      args.push("--host-domain",grant.confirmedDomain);
    }
    try{
      const result=await this.invoke(this.config.runtimePath,args);
      if(!obj(result)||result.authority_effect!=="none"||
         result.execution_authorized!==false)return;
      return result;
    }catch{return;}
  }
  private async prepare(req:Request,grant:Stored):Promise<VerifiedSourcePacket|undefined>{
    const current=await this.query(req,grant);
    if(!current||current.status!=="ok")return;
    return sourcePacket(current);
  }
}
