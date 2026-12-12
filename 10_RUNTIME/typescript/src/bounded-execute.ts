/** SafeAutonomy native, bounded executable tool. No shell and no model-supplied authority. */
import { execFile } from "node:child_process";
import { createHash } from "node:crypto";
import { constants, createReadStream } from "node:fs";
import { mkdir, lstat, realpath, open, readFile } from "node:fs/promises";
import { homedir } from "node:os";
import { basename, dirname, join, isAbsolute, normalize, sep } from "node:path";
import { promisify } from "node:util";
import { bindNativeApproval, type ApprovalBinding, type BoundApprovalObservation } from "./approval-binding.js";
import { reconcileEffects, validEffectChecks, type EffectCheck, type EffectVerdict, type ObservedEffect } from "./effect-reconciliation.js";
import { originalTargetsUnchanged, prepareBoundedStage, stagedLayoutDenial } from "./staged-execution.js";
import { executePreflightDenial } from "./execute-preflight.js";
import {openClawStateDir,privateNativeApprovalStores} from "./openclaw-state-root.js";

export const EXECUTE_TOOL_NAME = "safeautonomy_execute";
// Host-registered risk classes, never sourced from the agent or from a test.
// No life-critical destructive operation can be dispatched by this adapter
// until an independent, exact-action proof/viability gate is integrated.
export type ExecutionRiskClass = "read_only_noop" | "bounded_file_mutation" | "life_critical_destructive";
export type ExecutionPlan = {id:string;executable:string;argv:string[];cwd:string;
  readFiles:string[];writeFiles:string[];scriptPath?:string;scriptSha256?:string;
  riskClass:ExecutionRiskClass;timeoutMs:number;postconditions?:EffectCheck[]};
export type ExecutionContext = {agentId?:string;sessionKey?:string;sessionId?:string;
  runId?:string;toolCallId?:string;assertInvocationCurrent?:()=>void};
export type ExecutionArgs = {operation_id:string};
export type ExecutionResult = Record<string,unknown>;
const exec=promisify(execFile);
const digest=(v:string|Buffer)=>createHash("sha256").update(v).digest("hex");
// Native host profile, never an agent argument. The Python Safety Gate uses
// this same OpenClaw state root for its private, one-use approval receipts.
function approvalStateDirectory():string {
  const root=openClawStateDir();
  if(!pathOk(root)) throw Error("execution_host_state_root_invalid");
  return join(root,"state","safeautonomy-execution-approvals");
}
const fail=(reason:string):ExecutionResult=>({status:"denied",reason,executed:false,
  changed:"nothing",retry:false,authority_effect:"none"});
const identifier=(s:unknown):s is string=>typeof s==="string"&&/^[a-z][a-z0-9_-]{1,63}$/.test(s);
const pathOk=(p:unknown):p is string=>typeof p==="string"&&p.length<4096&&
  isAbsolute(p)&&normalize(p)===p&&p!=="/"&&!/[\x00-\x1f\x7f]/.test(p);
const argvOk=(s:unknown):s is string=>typeof s==="string"&&Buffer.byteLength(s,"utf8")<=2048&&
  !/[\x00-\x1f\x7f]/.test(s);
export function validateExecutionPlan(raw:unknown):ExecutionPlan|undefined {
  if(!raw||typeof raw!=="object"||Array.isArray(raw))return;
  const p=raw as ExecutionPlan;
  const keys=["id","executable","argv","cwd","readFiles","writeFiles","riskClass","timeoutMs"];
  if(!Object.keys(p).every(x=>[...keys,"scriptPath","scriptSha256","postconditions"].includes(x))||
    !keys.every(x=>Object.hasOwn(p,x))||
    !["read_only_noop","bounded_file_mutation","life_critical_destructive"].includes(p.riskClass)||
    !identifier(p.id)||!pathOk(p.executable)||
    !pathOk(p.cwd)||!Array.isArray(p.argv)||p.argv.length>32||!p.argv.every(argvOk)||
    !Array.isArray(p.readFiles)||p.readFiles.length>64||!p.readFiles.every(pathOk)||
    !Array.isArray(p.writeFiles)||p.writeFiles.length>32||!p.writeFiles.every(pathOk)||
    new Set(p.readFiles).size!==p.readFiles.length||
    new Set(p.writeFiles).size!==p.writeFiles.length||
    !Number.isInteger(p.timeoutMs)||p.timeoutMs<100||p.timeoutMs>120000||
    (p.postconditions!==undefined&&!validEffectChecks(p.postconditions,p.writeFiles)))return;
  const banned=new Set(["sh","bash","zsh","fish","dash","ksh","sudo","env","osascript",
    "open","curl","wget","ssh","nc","socat","node","deno","ruby","perl","php"]);
  if(banned.has(basename(p.executable).toLowerCase()))return;
  const python=/^(python(?:3(?:\.[0-9]+)?)?|pypy3?)$/u.test(basename(p.executable).toLowerCase());
  if(python&&(!p.scriptPath||p.argv.length===0||p.argv.some(x=>["-c","-m","-"].includes(x))))return;
  const protectedStores=privateNativeApprovalStores();
  if(!protectedStores || [p.executable,p.cwd,...p.readFiles,...p.writeFiles]
      .some(path=>protectedStores.some(root=>path===root||path.startsWith(root+sep))))return;
  if((p.scriptPath===undefined)!==(p.scriptSha256===undefined))return;
  if(p.scriptPath!==undefined&&(!pathOk(p.scriptPath)||!p.readFiles.includes(p.scriptPath)||
      !/^[a-f0-9]{64}$/.test(p.scriptSha256!)||
      !(p.argv.includes(p.scriptPath)||p.argv.some(x=>p.scriptPath!.endsWith("/"+x)))))return;
  if(p.writeFiles.some(x=>x.startsWith("/System/")||x.startsWith("/usr/")||
      x.startsWith("/Library/")||x.startsWith("/opt/")||
      (x.startsWith(join(homedir(),".openclaw")+sep) &&
       !x.startsWith(join(homedir(),".openclaw","workspace")+sep))||
      x.includes("/.ssh/")||x===p.executable||x===p.scriptPath))return;
  if(p.postconditions?.some(c=>c.kind==="ndjson_count_matches_json" &&
      (c.dataFile===p.scriptPath||c.reportFile===p.scriptPath)))return;
  // Every operator plan must be explicitly classified in protected config.
  // A no-op must be exactly /usr/bin/true; arbitrary commands cannot use it.
  if(p.riskClass==="read_only_noop" &&
     (p.executable!=="/usr/bin/true"||p.argv.length>0||
      p.readFiles.length>0||p.writeFiles.length>0||p.scriptPath))return;
  // Preserve the pinned Python normalizer and its workspace-only file sandbox.
  if(p.riskClass==="bounded_file_mutation" &&
     (!python||!p.scriptPath||!p.scriptSha256||p.writeFiles.length===0||
      p.writeFiles.some(x=>!x.startsWith(join(homedir(),".openclaw","workspace")+sep))))return;
  // Destructive plans are accepted only for classification; the separate
  // executionRiskDenial gate refuses their dispatch, even after HEC.
  return structuredClone(p);
}
/** Independent host execution stop: no model/manifest/approval can replace
 * a verified Safety Gate and viability proof for life-critical destruction.
 * The present adapter does not carry such trusted proof, so DENY this class.
 */
export function executionRiskDenial(plan: ExecutionPlan): string | undefined {
  const verified = validateExecutionPlan(plan);
  if (!verified) return "execution_plan_invalid";
  if (verified.riskClass === "life_critical_destructive")
    return "life_critical_independent_gate_not_connected";
  // A consequential file operation must provide independently checkable,
  // operator-owned postconditions BEFORE requesting native Human Gate.
  if (verified.riskClass === "bounded_file_mutation" &&
      !verified.postconditions?.length)
    return "execution_independent_postconditions_unavailable";
  // The TypeScript controller has NO verified edge to the Python Safety Gate.
  // Native allow-once and static lint cannot replace ADM, AUTH or trusted HEC.
  // Consequential/staged file mutations stay unavailable until that protocol
  // is independently connected and verified.
  if(verified.riskClass==="bounded_file_mutation")
    return "execution_independent_safety_gate_not_connected";
  return stagedLayoutDenial(verified);
}
async function regular(p:string):Promise<boolean>{
  try{const st=await lstat(p);return st.isFile()&&(st.nlink===1||p.startsWith("/usr/bin/")||
      p.startsWith("/bin/"))&&
    !st.isSymbolicLink()&&await realpath(p)===p;}catch{return false;}
}
async function directory(p:string):Promise<boolean>{
  try{const st=await lstat(p);return st.isDirectory()&&
    !st.isSymbolicLink()&&await realpath(p)===p;}catch{return false;}
}
export async function verifyExecutionPlan(p:ExecutionPlan):Promise<string|undefined>{
  if(!validateExecutionPlan(p))return "execution_plan_invalid";
  if(process.platform!=="darwin"||!await regular("/usr/bin/sandbox-exec"))
    return "execution_os_sandbox_unavailable";
  if(!await regular(p.executable)||!await directory(p.cwd))
    return "execution_executable_or_directory_missing";
  for(const f of [...p.readFiles,...p.writeFiles])if(!await regular(f))
    return "execution_noncanonical_or_missing_file";
  if(p.scriptPath&&(!await regular(p.scriptPath)||
      digest(await readFile(p.scriptPath))!==p.scriptSha256))
    return "execution_script_integrity_mismatch";
  const protectedStores=privateNativeApprovalStores();
  if(!protectedStores)return "execution_host_state_root_invalid";
  if([p.executable,p.cwd,...p.readFiles,...p.writeFiles].some(x=>
      protectedStores.some(root=>x===root||x.startsWith(root+sep))))
    return "execution_private_approval_store_protected";
}
export function buildExecutionSandboxProfile(p:ExecutionPlan):string{
  const lit=(s:string)=>JSON.stringify(s);
  const approvalStores=privateNativeApprovalStores();
  if(!approvalStores)throw Error("execution_host_state_root_invalid");
  const reads=Array.from(new Set([...p.readFiles,...p.writeFiles]))
    .map(f=>'(allow file-read* (literal '+lit(f)+'))');
  const writes=p.writeFiles.map(f=>'(allow file-write* (literal '+lit(f)+'))');
  const ancestors:string[]=[];
  for(let d=p.cwd;d!=="/";d=dirname(d))ancestors.push(d);
  return ['(version 1)','(deny default)','(import "bsd.sb")',
    '(allow process-fork)','(allow process-exec (literal '+lit(p.executable)+'))',
    '(allow sysctl-read)',
    '(allow file-read-metadata (subpath '+lit(p.cwd)+'))',
    '(allow file-read* (literal '+lit(p.cwd)+'))',
    ...ancestors.map(d=>'(allow file-read-metadata (literal '+lit(d)+'))'),
    '(allow file-read* (subpath "/usr") (subpath "/System") (subpath "/Library") (subpath "/private/etc") (subpath "/dev"))',
    ...(p.executable.startsWith("/opt/homebrew/")?['(allow file-read* (subpath "/opt/homebrew"))']:[]),
    ...reads,...writes,'(allow file-write* (literal "/dev/null"))',
    ...approvalStores.flatMap(root=>[
      '(deny file-read* (subpath '+lit(root)+'))',
      '(deny file-write* (subpath '+lit(root)+'))']),
    '(deny network*)'].join("\n");
}
async function snapshotWriteTargets(paths:readonly string[]):Promise<Map<string,string>>{
  const result=new Map<string,string>();
  for(const path of paths){
    const before=await lstat(path);
    if(!before.isFile()||before.size>64*1024*1024)
      throw Error("observer_file_unsupported");
    const h=createHash("sha256");
    for await(const chunk of createReadStream(path,{highWaterMark:65536}))h.update(chunk);
    const after=await lstat(path);
    if(before.ino!==after.ino||before.dev!==after.dev||
       before.size!==after.size||before.mtimeMs!==after.mtimeMs)
      throw Error("observer_race");
    result.set(path,h.digest("hex"));
  }
  return result;
}
/** Pure classification of observed effects; never upgrades an unverified execution. */
export function classifyReconciledResult(data:ExecutionResult,
  observed:readonly ObservedEffect[],verification:EffectVerdict|{state:"not_applicable";checks:unknown[]}):ExecutionResult{
  const integrityOk=verification.state==="verified"||verification.state==="not_applicable";
  const state=data.status==="completed"&&!integrityOk
    ? verification.state==="mismatch"?"effect_verification_failed":"completed_unverified"
    : data.status;
  return {...data,status:state,observer:"host_owned_before_after_sha256",
    observed_named_file_changes:observed,effect_verification:verification,
    declared_postconditions_verified:data.status==="completed"&&
      verification.state==="verified",
    changed:observed.some(x=>x.changed)?"observed_named_file_changes":"no_observed_named_file_changes",
    observer_limit:"declared_write_targets_only;cannot_observe_file_read_attempts;kernel_sandbox_enforces_scope"};
}
/** Entry called by the native approval-bound controller. Consequential work
 * is confined to isolated stage files until independent verification.
 * Multi-file commit is deliberately NOT attempted: it is not an atomic rename.
 */
export async function runBoundedExecution(plan:ExecutionPlan,signal?:AbortSignal):Promise<ExecutionResult>{
  if(plan.riskClass!=="bounded_file_mutation")
    return runSandboxedExecution(plan,signal);
  signal?.throwIfAborted();
  const problem=executionRiskDenial(plan)??await verifyExecutionPlan(plan);
  if(problem)return fail(problem);
  let stage:Awaited<ReturnType<typeof prepareBoundedStage>>;
  try{stage=await prepareBoundedStage(plan);}
  catch{return fail("execution_stage_preparation_failed");}
  let outcome:ExecutionResult;
  try{
    // The stage script, if invoked, runs ONLY after native HEC at caller.
    const staged=await runSandboxedExecution(stage.plan,signal);
    const originalsSafe=await originalTargetsUnchanged(stage,plan);
    const fullyVerified=staged.status==="completed" &&
      staged.declared_postconditions_verified===true;
    outcome={...staged,
      status:!originalsSafe?"execution_staging_original_changed":
        fullyVerified?"staged_declared_checks_verified_not_committed":staged.status,
      executed_live:false,
      executed_in_stage:staged.executed===true,
      changed:originalsSafe?"no_live_target_changes_by_executor":"unknown_external_change",
      stage_observed_named_file_changes:staged.observed_named_file_changes,
      observed_named_file_changes:[],
      stage_verification:staged.effect_verification,
      staged_commit:"not_performed_no_commit_proof",
      authority_effect:"none",
      retry:false};
  }catch{
    outcome=fail("execution_stage_failed_without_commit");
  }
  try{await stage.cleanup();}
  catch{return {...outcome,status:"execution_stage_cleanup_unavailable",
    stage_cleanup:"unavailable",staged_commit:"not_performed",retry:false};}
  return {...outcome,stage_cleanup:"completed"};
}
/** Read and hash declared write targets independently before and after child process. */
async function runSandboxedExecution(plan:ExecutionPlan,signal?:AbortSignal):Promise<ExecutionResult>{
  signal?.throwIfAborted();
  const problem=await verifyExecutionPlan(plan);if(problem)return fail(problem);
  let before:Map<string,string>;
  try{before=await snapshotWriteTargets(plan.writeFiles);}
  catch{return fail("execution_pre_state_observer_unavailable");}
  const finish=async(data:ExecutionResult):Promise<ExecutionResult>=>{
    try{
      const after=await snapshotWriteTargets(plan.writeFiles);
      const observed=plan.writeFiles.map(path=>({path,before_sha256:before.get(path),
        after_sha256:after.get(path),changed:before.get(path)!==after.get(path)}));
      // Independent evidence: actual file bytes and trusted configuration,
      // never stdout, mutable manifest assertions alone or model self-report.
      const verification=plan.writeFiles.length>0
        ? await reconcileEffects(plan.postconditions,plan.writeFiles,observed)
        : {state:"not_applicable" as const,checks:[]};
      return classifyReconciledResult(data,observed,verification);
    }catch{return {...data,status:data.status==="completed"?"completed_unverified":data.status,
      effect_verification:{state:"unavailable",checks:[]},
      declared_postconditions_verified:false,
      observer:"unavailable",changed:"unknown_reconcile_before_retry"};}
  };
  const profile=buildExecutionSandboxProfile(plan),profileHash=digest(profile);
  const options={cwd:plan.cwd,timeout:plan.timeoutMs,maxBuffer:8192,encoding:"utf8" as const,
    signal,env:{PATH:"/usr/bin:/bin",HOME:"/nonexistent",LANG:"C.UTF-8",LC_ALL:"C.UTF-8",
      PYTHONDONTWRITEBYTECODE:"1",PYTHONNOUSERSITE:"1"}};
  try{
    const {stdout,stderr}=await exec("/usr/bin/sandbox-exec",
      ["-p",profile,plan.executable,...plan.argv],options);
    return await finish({status:"completed",executed:true,exit_code:0,
      stdout:stdout.slice(0,8192),stderr:stderr.slice(0,8192),
      isolation:"macos-seatbelt-deny-default",profile_sha256:profileHash,
      independent_open_trace:"not_available",changed:"unverified",retry:false,authority_effect:"none"});
  }catch(e){
    const v=e as {code?:number|string;signal?:string;killed?:boolean;stdout?:string;stderr?:string};
    return await finish({status:"execution_failed",executed:true,
      exit_code:typeof v.code==="number"?v.code:null,
      failure_class:v.killed?"timeout":v.signal?"signal":"nonzero",
      stdout:String(v.stdout??"").slice(0,8192),stderr:String(v.stderr??"").slice(0,8192),
      isolation:"macos-seatbelt-deny-default",profile_sha256:profileHash,
      independent_open_trace:"not_available",changed:"unknown_reconcile_before_retry",
      retry:false,authority_effect:"none"});
  }
}

type Bound = {binding:ApprovalBinding;approval:ReturnType<typeof bindNativeApproval>;
  plan:ExecutionPlan;params:ExecutionArgs;expires:number};
function nativeContext(ctx:ExecutionContext,id:unknown):boolean{
  return ctx.agentId==="main"&&[ctx.sessionKey,ctx.sessionId,ctx.runId,id].every(x=>
    typeof x==="string"&&x.length>0&&x.length<512);
}
function bindingKey(ctx:ExecutionContext,id:string):string{
  return [ctx.agentId,ctx.sessionKey,ctx.sessionId,ctx.runId,id].join("\u0000");
}
export class BoundedExecutionController {
  private pending=new Map<string,Bound>();
  constructor(private readonly plans:readonly ExecutionPlan[],
    private readonly stateDir=approvalStateDirectory(),
    private readonly sourceVerified?: (plan:ExecutionPlan,ctx:ExecutionContext)=>boolean,
    private readonly runtimePath?:string){}
  private lookup(id:string):ExecutionPlan|undefined{
    const p=this.plans.find(x=>x.id===id);
    return p?validateExecutionPlan(p):undefined;
  }
  private async persistApproval(observation:BoundApprovalObservation){
    const binding=observation.binding;
    const expected=approvalStateDirectory();
    if(this.stateDir!==expected)throw Error("execution_approval_store_not_canonical");
    await mkdir(this.stateDir,{recursive:false,mode:0o700}).catch(err=>{
      if((err as NodeJS.ErrnoException).code!=="EEXIST")throw err;
    });
    const st=await lstat(this.stateDir);
    if(!st.isDirectory()||st.isSymbolicLink()||(st.mode&0o077)!==0||
      st.uid!==process.getuid?.()||await realpath(this.stateDir)!==this.stateDir)
      throw Error("execution_private_directory_invalid");
    const file=join(this.stateDir,binding.operationId+".json");
    const h=await open(file,constants.O_CREAT|constants.O_EXCL|
      constants.O_WRONLY|constants.O_NOFOLLOW,0o600);
    try{
      await h.writeFile(JSON.stringify(observation)+"\n");
      await h.sync();
    }finally{await h.close();}
  }
  /** Before-tool-call approval; does not authorize from the model prompt. */
  async beforeToolCall(event:{toolName?:string;toolCallId?:string;params?:unknown},
    ctx:ExecutionContext){
    if(event.toolName!==EXECUTE_TOOL_NAME)return;
    const params=event.params;
    if(!nativeContext(ctx,event.toolCallId)||!params||typeof params!=="object"||
      Array.isArray(params)||Object.keys(params).length!==1||
      !identifier((params as ExecutionArgs).operation_id))
      return {block:true,blockReason:"execution_request_or_host_identity_invalid"};
    const operationId=(params as ExecutionArgs).operation_id;
    const plan=this.lookup(operationId);
    if(!plan)return {block:true,blockReason:this.plans.some(p=>p.id===operationId)
      ? "execution_plan_unclassified_or_invalid"
      : "execution_plan_not_operator_registered"};
    // Fence occurs before approval or any child. A native approval is not ADM.
    const risk=executionRiskDenial(plan);
    if(risk)return {block:true,blockReason:risk};
    if(this.sourceVerified && !this.sourceVerified(plan,ctx))
      return {block:true,blockReason:"execution_source_read_not_verified"};
    const problem=await verifyExecutionPlan(plan);
    if(problem)return {block:true,blockReason:problem};
    const effects=await executePreflightDenial(plan,this.runtimePath);
    if(effects)return {block:true,blockReason:effects};
    const key=bindingKey(ctx,event.toolCallId!);
    if(this.pending.has(key))return {block:true,blockReason:"execution_duplicate_call"};
    const planDigest=digest(JSON.stringify(plan));
    const source={agentId:ctx.agentId!,sessionKey:ctx.sessionKey!,sessionId:ctx.sessionId!,
      runId:ctx.runId!,toolCallId:event.toolCallId!};
    const binding:ApprovalBinding={operationId:digest(JSON.stringify({source,requestDigest:digest(JSON.stringify(params))})),source,
      toolName:EXECUTE_TOOL_NAME,actionIdentifier:plan.id,targetIdentifier:plan.cwd,
      preparationIdentifier:planDigest,stateFingerprint:planDigest,
      requestDigest:digest(JSON.stringify(params))};
    const approval=bindNativeApproval(binding,
      async(observation)=>await this.persistApproval(observation),120000);
    this.pending.set(key,{binding,approval,plan,params:structuredClone(params) as ExecutionArgs,
      expires:Date.now()+120000});
    return {requireApproval:{
      title:plan.riskClass==="bounded_file_mutation"
        ? "Run isolated preview; do not commit live changes"
        : "Execute bounded local operation",
      description:plan.riskClass==="bounded_file_mutation"
        ? "Allow-once stage-only operation "+plan.id+"; "+basename(plan.executable)+
          "; sandboxed copies only; NO live file write or commit."
        : "Allow-once: "+plan.id+"; "+basename(plan.executable)+" in "+basename(plan.cwd)+
          "; named files only, network blocked.",
      severity:plan.writeFiles.length?"warning" as const:"info" as const,
      allowedDecisions:["allow-once" as const,"deny" as const],
      timeoutMs:120000,
      onResolution:(decision:unknown)=>approval.onResolution(decision),
    }};
  }
  /** Native v2 final fence. No result of before_tool_call alone grants execution. */
  async execute(params:unknown,ctx:ExecutionContext,signal?:AbortSignal):Promise<ExecutionResult>{
    if(!nativeContext(ctx,ctx.toolCallId)||typeof ctx.assertInvocationCurrent!=="function")
      return fail("execution_native_v2_fence_unavailable");
    if(!params||typeof params!=="object"||Array.isArray(params)||
      Object.keys(params).length!==1||
      !identifier((params as ExecutionArgs).operation_id))
      return fail("execution_arguments_invalid");
    const key=bindingKey(ctx,ctx.toolCallId!);
    const saved=this.pending.get(key);
    if(!saved||Date.now()>saved.expires||
      (params as ExecutionArgs).operation_id!==saved.params.operation_id)
      return fail("execution_native_approval_missing");
    this.pending.delete(key); // Claim in memory before any await.
    // Recheck independent safety at the final invocation boundary as well:
    // stale/native approval state cannot upgrade a destructive plan.
    const risk=executionRiskDenial(saved.plan);
    if(risk)return fail(risk);
    if(this.sourceVerified && !this.sourceVerified(saved.plan,ctx))
      return fail("execution_source_read_not_verified");
    try{
      ctx.assertInvocationCurrent();
      await saved.approval.consume(()=>saved.binding,signal);
      ctx.assertInvocationCurrent();
      // Persisted one-use claim before any child process dispatch. No retry on crash.
      const claim=join(this.stateDir,saved.binding.operationId+".claim");
      const h=await open(claim,constants.O_CREAT|constants.O_EXCL|
        constants.O_WRONLY|constants.O_NOFOLLOW,0o600);
      try{await h.writeFile(JSON.stringify({binding:saved.binding,phase:"dispatching"})+"\n");
        await h.sync();}finally{await h.close();}
      ctx.assertInvocationCurrent();
      if(this.sourceVerified && !this.sourceVerified(saved.plan,ctx))
        return fail("execution_source_read_not_verified");
      const effects=await executePreflightDenial(saved.plan,this.runtimePath);
      if(effects)return fail(effects);
      return await runBoundedExecution(saved.plan,signal);
    }catch{return fail("execution_approval_or_dispatch_unavailable");}
  }
}
