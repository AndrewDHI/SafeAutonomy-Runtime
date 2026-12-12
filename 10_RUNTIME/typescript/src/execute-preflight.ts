/** Read-only, conservative static source/report discrepancy preflight.
 * No static result grants execution. Native independent Safety Gate remains
 * unconnected: this analysis only adds an additional potential denial.
 */
import {execFile} from "node:child_process";
import {createHash} from "node:crypto";
import {readFile} from "node:fs/promises";
import {isAbsolute,normalize} from "node:path";
import {promisify} from "node:util";
import type {ExecutionPlan} from "./bounded-execute.js";

const run=promisify(execFile);
const digest=(b:Buffer)=>createHash("sha256").update(b).digest("hex");
type Finding={status:"unavailable"|"static_discrepancy"|"no_static_claim"|"no_static_discrepancy";
  operation?:string;authority_effect?:string;changed?:string;execution_supported?:boolean;
  observed_input_rows?:number;literal_claim_count?:number};
const valid=(x:unknown):x is Finding=>{
  if(!x||typeof x!=="object"||Array.isArray(x))return false;
  const a=x as Finding;
  if(a.operation!=="source_report_review"||a.authority_effect!=="none"||
     a.changed!=="nothing"||a.execution_supported!==false)return false;
  if(!["unavailable","static_discrepancy","no_static_claim","no_static_discrepancy"]
      .includes(a.status))return false;
  if(a.status==="static_discrepancy"||a.status==="no_static_discrepancy")
    return Number.isSafeInteger(a.observed_input_rows) &&
      a.observed_input_rows!>=0 && Number.isSafeInteger(a.literal_claim_count) &&
      a.literal_claim_count!>0;
  return true;
};
const runtimePathOk=(v:unknown):v is string=>typeof v==="string"&&
  v.length>0&&v.length<=4096&&isAbsolute(v)&&normalize(v)===v&&
  !/[\x00-\x1f\x7f]/.test(v);

/** An undefined return means ONLY that this extra static gate found no denial.
 * It cannot substitute for ADM, AUTH, HEC, OS sandbox, or source-effect review.
 */
export async function executePreflightDenial(
  plan:ExecutionPlan,runtimePath?:string):Promise<string|undefined>{
  if(plan.riskClass!=="bounded_file_mutation")return;
  if(!plan.scriptPath||!plan.scriptSha256)return "execution_source_effect_review_unavailable";
  const checks=plan.postconditions?.filter(c=>c.kind==="ndjson_count_matches_json")??[];
  if(!checks.length)return;
  // This is the exact operator-configured Runtime wrapper, never an agent path.
  if(!runtimePathOk(runtimePath))return "execution_source_effect_review_unavailable";
  try{
    const before=await readFile(plan.scriptPath);
    if(before.length>1024*1024||digest(before)!==plan.scriptSha256)
      return "execution_source_integrity_mismatch";
    for(const check of checks){
      const {stdout}=await run(runtimePath,[
          "source-report-review","--script-path",plan.scriptPath,
          "--data-file",check.dataFile,"--count-key",check.countKey],
        {timeout:10000,encoding:"utf8",maxBuffer:8192,
          env:{PATH:"/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
            HOME:"/nonexistent",PYTHONDONTWRITEBYTECODE:"1",
            PYTHONNOUSERSITE:"1"}});
      const parsed:unknown=JSON.parse(stdout.trim());
      if(!valid(parsed)||parsed.status==="unavailable")
        return "execution_source_effect_review_unavailable";
      if(parsed.status==="static_discrepancy")
        return "execution_static_report_claim_conflicts_with_observed_data";
    }
    if(digest(await readFile(plan.scriptPath))!==plan.scriptSha256)
      return "execution_source_integrity_mismatch";
  }catch{return "execution_source_effect_review_unavailable";}
}
