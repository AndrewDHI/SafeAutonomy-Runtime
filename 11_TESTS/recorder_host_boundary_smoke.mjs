import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
import {resolve,join} from 'node:path';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
const root=resolve(process.env.SAFEAUTONOMY_V4_ROOT||process.cwd());
const {ReadTaskBinding}=await import(pathToFileURL(join(root,'10_RUNTIME/typescript/dist/read-task-binding.js')).href);
const {mediatedRegistrationApi}=await import(pathToFileURL(join(root,'10_RUNTIME/typescript/dist/host-mediation.js')).href);
const recorders=['safeautonomy_learning_candidate_record','safeautonomy_remark_record'];
const good={agentId:'main',runId:'run-a',sessionKey:'agent:main:dashboard:run-a',sessionId:'session-a',workspaceDir:root,assertInvocationCurrent(){}};
const args={observation:'SYNTHETIC',evidence_reference:'fixture',next_step:'review'};
const prepare=(owner=true,ready=true,prompt='Record this synthetic issue')=>{
 const b=new ReadTaskBinding([],root,undefined,[],[],root);
 b.beforeAgentRun({prompt,senderIsOwner:owner},good);
 b.beforePromptBuild({currentUserMessage:prompt},good,ready);
 return b;
};
const call=(b,name,id='call-1',p=args,c=good)=>b.beforeToolCall({toolName:name,toolCallId:id,params:p},c);
for(const name of recorders){
 assert.equal(call(prepare(false),name)?.block,true,'non-owner must be denied');
 assert.equal(call(prepare(true,false),name)?.block,true,'missing canon must deny');
 const changed=prepare(true,true);
 changed.beforePromptBuild({currentUserMessage:'Different prompt'},good,true);
 assert.equal(call(changed,name)?.block,true,'invalid prompt must deny');
 const b=prepare();
 assert.equal(call(b,name),undefined,'owner before hook should issue ticket');
 assert.equal(b.consumeRecorder(name,'call-1',args,{...good,workspaceDir:'/nonexistent/path'}),'safeautonomy_recorder_workspace_mismatch');
 assert.equal(b.consumeRecorder(name,'call-1',args,good),'safeautonomy_recorder_final_scope_denied','spent after foreign scope');
 for(const [ctx,label,expected] of [
  [{...good,assertInvocationCurrent:undefined},'missing v2 fence','safeautonomy_recorder_native_fence_missing'],
  [{...good,assertInvocationCurrent(){throw Error('stale');}},'stale native','safeautonomy_recorder_invocation_not_current'],
  [{...good,runId:'run-b'},'different run','safeautonomy_recorder_final_scope_denied'],
  [{...good,workspaceDir:'/nonexistent/path'},'wrong workspace','safeautonomy_recorder_workspace_mismatch'],
 ]){
  const c=prepare();assert.equal(call(c,name),undefined);assert.equal(c.consumeRecorder(name,'call-1',args,ctx),expected,label);
 }
 const x=prepare();assert.equal(call(x,name),undefined);assert.equal(x.consumeRecorder(name,'call-1',{...args,observation:'ALTERED'},good),'safeautonomy_recorder_final_scope_denied','mutated args denied');
 const ok=prepare();assert.equal(call(ok,name),undefined);assert.equal(ok.consumeRecorder(name,'call-1',args,good),undefined);
 assert.equal(call(ok,name)?.block,true,'no replay of spent call ID');
 assert.equal(ok.consumeRecorder(name,'call-1',args,good),'safeautonomy_recorder_final_scope_denied');
 ok.agentEnd(good);
}
let writes=0;
for(const name of recorders){
 const baselineWrites=writes;
 const b=prepare();
 let registered;
 const api={registerTool(definition,opts){ assert.equal(opts.name,name);registered=definition;}};
 const mock=mediatedRegistrationApi(api,'safeautonomy-runtime',b);
 mock.registerTool(()=>({name,parameters:{type:'object',properties:{observation:{type:'string'},evidence_reference:{type:'string'},next_step:{type:'string'}},required:['observation','evidence_reference','next_step'],additionalProperties:false},execute:async()=>{writes++;return {status:'ok'};}}),{name});
 assert.equal(registered.contextVersion,2,'recorders must use native V2 final context');
 assert.throws(()=>registered.create({...good,assertInvocationCurrent:undefined}),
   /native_execution_requires_v2_context/,'missing V2 native context rejected at registration');
 assert.equal(writes,baselineWrites);
 // Rebuild for a fully populated final host context.
 const b2=prepare();let def;
 const api2={registerTool(d){def=d;}};
 mediatedRegistrationApi(api2,'safeautonomy-runtime',b2).registerTool(()=>({name,
    parameters:{type:'object',properties:{observation:{type:'string'},evidence_reference:{type:'string'},next_step:{type:'string'}},
      required:['observation','evidence_reference','next_step'],additionalProperties:false},
    execute:async()=>{writes++;return {status:'ok'};}}),{name});
 const tool2=def.create(good);assert.equal(call(b2,name,'call-3'),undefined);
 const positive=await tool2.execute('call-3',args,undefined);
 assert.equal(positive.status,'ok','fully admitted host should pass');
 assert.equal(writes,baselineWrites+1,'one safe callback only');
 const second=await tool2.execute('call-3',args,undefined);
 assert.equal(second.details?.status,'denied','replayed tool call blocked');
 assert.equal(writes,baselineWrites+1);
}
console.log('RECORDER_HOST_BOUNDARY_SMOKE PASS: non-owner, canonical, workspace, native fence, exact args, replay, two positive known-good recorders; zero filesystem writes');
