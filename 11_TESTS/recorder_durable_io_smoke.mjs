/** No live model/agent: V2 mock host mediation -> owned TS recorder -> Python CLI -> disposable filesystem. */
import assert from "node:assert/strict";
import {mkdtempSync,mkdirSync,readdirSync,readFileSync,realpathSync,rmSync,writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join,resolve} from "node:path";
import {pathToFileURL} from "node:url";

const sourceRoot=resolve(process.env.SAFEAUTONOMY_V4_ROOT||process.cwd());
const {
  runCandidateRecorder,runRemarkRecorder
}=await import(pathToFileURL(join(sourceRoot,"10_RUNTIME/typescript/dist/index.js")).href);
const {ReadTaskBinding}=await import(
  pathToFileURL(join(sourceRoot,"10_RUNTIME/typescript/dist/read-task-binding.js")).href);
const {mediatedRegistrationApi}=await import(
  pathToFileURL(join(sourceRoot,"10_RUNTIME/typescript/dist/host-mediation.js")).href);

// Inherit the interpreter search path selected by the operator.
process.env.PYTHONPATH=join(sourceRoot,"10_RUNTIME/python/src")+
  (process.env.PYTHONPATH?":"+process.env.PYTHONPATH:"");
const cli=join(sourceRoot,"10_RUNTIME/python/bin/safeautonomy-runtime-v3");
const root=realpathSync(mkdtempSync(join(tmpdir(),"sa-f01-durable-")));
const candidateRoot=join(root,"09_SELF_LEARNING","CANDIDATES");
const remarkRoot=join(root,"05_CLAIMS_AND_CONTRADICTIONS");
const records=[
  {
    name:"safeautonomy_learning_candidate_record", dir:candidateRoot,
    prefix:"lc-", fn:runCandidateRecorder,
    data:{observation:"Safe synthetic F01",interpretation:"Test only",
      evidence_reference:"fixture",why_preserve:"No duplicate"},
  },
  {
    name:"safeautonomy_remark_record", dir:remarkRoot,
    prefix:"rm-", fn:runRemarkRecorder,
    data:{observation:"Safe synthetic F01",evidence_reference:"fixture",
      next_step:"Review",disposition:"no_action"},
  }
];
const schema={type:"object",properties:{
  observation:{type:"string"},interpretation:{type:"string"},
  evidence_reference:{type:"string"},why_preserve:{type:"string"},
  next_step:{type:"string"},disposition:{type:"string"}},
  required:["observation","evidence_reference"],additionalProperties:false};
let total=0;
const replies=[];
const make=(item,runId,owner=true,valid=true,ctxOverride={})=>{
 const ctx={agentId:"main",runId,
   sessionId:"session-"+runId,sessionKey:"agent:main:dashboard:"+runId,
   workspaceDir:root, assertInvocationCurrent(){},...ctxOverride};
 const binding=new ReadTaskBinding([],root,undefined,[],[],root);
 const prompt="Record synthetic observation for fixture";
 binding.beforeAgentRun({prompt,senderIsOwner:owner},ctx);
 binding.beforePromptBuild({currentUserMessage:valid?prompt:"different prompt"},ctx,true);
 let d;
 const api={registerTool(definition,opts){assert.equal(opts.name,item.name);d=definition;}};
 mediatedRegistrationApi(api,"safeautonomy-runtime",binding).registerTool(
   ()=>({name:item.name,parameters:schema,
         execute:async(id,params,signal)=>{total++;
           return item.fn(cli,root,params,signal);}}),{name:item.name});
 assert.equal(d.contextVersion,2);
 return {ctx,binding,tool:d.create(ctx)};
};
const count=(item)=>readdirSync(item.dir).filter(n=>n.startsWith(item.prefix)&&n.endsWith(".json")).length;

try{
 mkdirSync(candidateRoot,{recursive:true});mkdirSync(remarkRoot,{recursive:true});
 writeFileSync(join(root,"AGENTS.md"),"unchanged owner");
 for(const item of records){
   const s=make(item,"first-"+item.prefix),id="call-1";
   assert.equal(s.binding.beforeToolCall({toolName:item.name,toolCallId:id,params:item.data},s.ctx),undefined);
   const created=await s.tool.execute(id,item.data);
   assert.equal(created.status,"ok",JSON.stringify(created));
   assert.equal(created.outcome,"created",JSON.stringify(created));
   assert.equal(count(item),1);
   const saved=readFileSync(join(root,created.path));
   assert.ok(saved.length>30);
   assert.equal(JSON.parse(saved.toString()).authority_effect,"none");
   const rerun=make(item,"restart-"+item.prefix),otherId="different-call-after-restart";
   assert.equal(rerun.binding.beforeToolCall({toolName:item.name,toolCallId:otherId,params:item.data},rerun.ctx),undefined);
   const same=await rerun.tool.execute(otherId,item.data);
   assert.equal(same.status,"ok");
   assert.equal(same.outcome,"already_recorded",JSON.stringify(same));
   assert.equal(same.changed,"nothing");
   assert.equal(same.path,created.path);
   assert.equal(count(item),1);
   assert.deepEqual(readFileSync(join(root,created.path)),saved);
   const attacker=make(item,"nonowner-"+item.prefix,false);
   assert.equal(attacker.binding.beforeToolCall({toolName:item.name,toolCallId:"nonowner",params:item.data},attacker.ctx)?.block,true);
   const bypass=await attacker.tool.execute("nonowner",item.data);
   assert.equal(bypass.details?.status,"denied");
   assert.equal(count(item),1);
   const wrong=make(item,"wrongworkspace-"+item.prefix,true,true,
      {workspaceDir:root+"/does-not-exist"});
   assert.equal(wrong.binding.beforeToolCall({toolName:item.name,toolCallId:"wrong",params:item.data},wrong.ctx),undefined);
   const wrongReply=await wrong.tool.execute("wrong",item.data);
   assert.equal(wrongReply.details?.status,"denied");
   assert.equal(count(item),1);
   const secret=make(item,"secret-"+item.prefix),bad={...item.data,observation:"sk-proj-"+"K".repeat(32)};
   assert.equal(secret.binding.beforeToolCall({toolName:item.name,toolCallId:"secret",params:bad},secret.ctx),undefined);
   const denied=await secret.tool.execute("secret",bad);
   assert.equal(denied.status,"denied");
   assert.equal(count(item),1);
   replies.push([item.prefix,created.outcome,same.outcome,bypass.details?.reason,denied.outcome]);
 }
 assert.equal(readFileSync(join(root,"AGENTS.md"),"utf8"),"unchanged owner");
 assert.equal(total,6,"two recorders: first, retry, secret callback; no callback on host-denied");
 console.log("RECORDER_DURABLE_REAL_IO PASS",JSON.stringify(replies));
 console.log("HOST_OWNER_SCOPE + TS RECEIPT + PY CLI + DISPOSABLE_FS: exact-content durable replay, nonowner/wrong-workspace/secret deny, no owner modifications");
}finally{
 rmSync(root,{recursive:true,force:true});
}
