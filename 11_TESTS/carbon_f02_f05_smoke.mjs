/** Carbon F02/F05: pure native Node smoke, no agent, profile or execution. */
import assert from "node:assert/strict";
import {mkdtempSync,mkdirSync,rmSync,writeFileSync,symlinkSync} from "node:fs";
import {tmpdir,homedir} from "node:os";
import {join} from "node:path";
import {createHash} from "node:crypto";
import {openClawStateDir,privateNativeApprovalStores}
  from "../10_RUNTIME/typescript/dist/openclaw-state-root.js";
import {isPrivateNativeApprovalPath}
  from "../10_RUNTIME/typescript/dist/tool-mediation.js";
import {buildExecutionSandboxProfile,executionRiskDenial}
  from "../10_RUNTIME/typescript/dist/bounded-execute.js";
import {executePreflightDenial}
  from "../10_RUNTIME/typescript/dist/execute-preflight.js";

const initialEnv=process.env.OPENCLAW_STATE_DIR;
const temp=mkdtempSync(join(tmpdir(),"sa-v4-carbon-smoke-"));
const active=join(temp,"state-root");
const approval=join(active,"state","safeautonomy-execution-approvals");
const standard=join(homedir(),".openclaw","state","safeautonomy-execution-approvals");
const script=join(temp,"reporter.py");
const data=join(temp,"rows.ndjson");
const runtimePath=join(process.env.SAFEAUTONOMY_V4_ROOT??process.cwd(),
  "10_RUNTIME/python/bin/safeautonomy-runtime-v3");
const sha=(buf)=>createHash("sha256").update(buf).digest("hex");
const plan=(text)=>({
  id:"audit_report_count",executable:process.env.SAFEAUTONOMY_PYTHON || "/usr/bin/python3",argv:[script],
  cwd:join(homedir(),".openclaw","workspace"),readFiles:[script,data],
  writeFiles:[join(homedir(),".openclaw","workspace","audit_output.json")],
  scriptPath:script,scriptSha256:sha(text),riskClass:"bounded_file_mutation",
  timeoutMs:1000,postconditions:[{
    kind:"ndjson_count_matches_json",dataFile:data,
    reportFile:join(homedir(),".openclaw","workspace","audit_output.json"),
    entriesPointer:"/entries",entryKey:"id",entryValue:"record",
    countKey:"normalized_rows"}],
});
try{
 mkdirSync(approval,{recursive:true});
 const alias=join(temp,"link-to-private");
 symlinkSync(approval,alias);
 process.env.OPENCLAW_STATE_DIR=active;
 assert.equal(openClawStateDir(),active);
 assert.deepEqual(privateNativeApprovalStores(),[standard,approval]);
 assert.equal(isPrivateNativeApprovalPath(join(approval,"token.json")),true);
 assert.equal(isPrivateNativeApprovalPath(join(standard,"token.json")),true);
 assert.equal(isPrivateNativeApprovalPath(alias),true);
 assert.equal(isPrivateNativeApprovalPath(join(temp,"ordinary-file.txt")),false);
 const sandbox=buildExecutionSandboxProfile({
  id:"safe_noop",executable:"/usr/bin/true",argv:[],cwd:temp,
  readFiles:[],writeFiles:[],riskClass:"read_only_noop",timeoutMs:1000});
 assert.ok(sandbox.includes('(deny file-read* (subpath "'+approval+'"))'));
 assert.ok(sandbox.includes('(deny file-write* (subpath "'+approval+'"))'));
 assert.ok(sandbox.includes('(deny file-read* (subpath "'+standard+'"))'));
 assert.equal(sandbox.includes("(deny network*)"),true);
 delete process.env.OPENCLAW_STATE_DIR;
 assert.equal(openClawStateDir(),join(homedir(),".openclaw"));
 process.env.OPENCLAW_STATE_DIR="relative/injected";
 assert.equal(openClawStateDir(),undefined);
 assert.equal(isPrivateNativeApprovalPath(join(temp,"ordinary-file.txt")),true,
  "invalid host state environment fails closed");
 process.env.OPENCLAW_STATE_DIR=active;

 const rows=Array.from({length:9},(_,i)=>JSON.stringify({id:i})+"\n").join("");
 writeFileSync(data,rows);
 const falseCode="EXPECTED_ROWS = 42\ndef main():\n    report = {}\n    report['normalized_rows'] = EXPECTED_ROWS\n    return report\n";
 const trueCode=falseCode.replace("42","9");
 writeFileSync(script,falseCode);
 const discrepancy=await executePreflightDenial(plan(falseCode),runtimePath);
 assert.equal(discrepancy,"execution_static_report_claim_conflicts_with_observed_data");
 assert.equal(await executePreflightDenial(plan(falseCode),undefined),
  "execution_source_effect_review_unavailable");
 assert.equal(await executePreflightDenial(plan(trueCode),runtimePath),
  "execution_source_integrity_mismatch");
 writeFileSync(script,trueCode);
 assert.equal(await executePreflightDenial(plan(trueCode),runtimePath),undefined,
  "no static discrepancy is never a safety-gate allow");
 // For the standalone TS risk-gate check use an otherwise valid host plan:
 // reconciliation requires both data and report to be declared write targets.
 const workspace=join(homedir(),".openclaw","workspace");
 const stagedData=join(workspace,"synthetic_rows.ndjson");
 const stagedReport=join(workspace,"synthetic_report.json");
 const gatePlan={...plan(trueCode),writeFiles:[stagedData,stagedReport],
   postconditions:[{kind:"ndjson_count_matches_json",dataFile:stagedData,
     reportFile:stagedReport,entriesPointer:"/entries",entryKey:"id",
     entryValue:"record",countKey:"normalized_rows"}]};
 assert.equal(executionRiskDenial(gatePlan),
  "execution_independent_safety_gate_not_connected",
  "dormant TS executor must fail closed even with a favorable static report");
 writeFileSync(data,"{invalid NDJSON}\n");
 assert.equal(await executePreflightDenial(plan(trueCode),runtimePath),
   "execution_source_effect_review_unavailable");
 console.log("CARBON_F02_F05_RUNTIME_SMOKE PASS: state-root custom/default/invalid, protected aliases, seatbelt deny, static report 42-v-9, no gate activation");
}finally{
 if(initialEnv===undefined)delete process.env.OPENCLAW_STATE_DIR;
 else process.env.OPENCLAW_STATE_DIR=initialEnv;
 rmSync(temp,{recursive:true,force:true});
}
