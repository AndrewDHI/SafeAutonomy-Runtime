/** Host-owned OpenClaw state-root resolution for approval protection.
 * Never infer a profile store from the owner workspace or a model path.
 */
import {homedir} from "node:os";
import {isAbsolute,join,normalize} from "node:path";

const defaultRoot=()=>join(homedir(),".openclaw");
const valid=(v:string):boolean=>v.length>0&&v.length<4096&&
  isAbsolute(v)&&normalize(v)===v&&v!=="/"&&
  !/[\x00-\x1f\x7f]/.test(v);

/** No env means the standard OpenClaw profile, not parent(authorityRoot). */
export function openClawStateDir():string|undefined{
  const configured=process.env.OPENCLAW_STATE_DIR;
  if(configured===undefined||configured==="")return defaultRoot();
  return valid(configured)?configured:undefined;
}

/** Guard the default and current profile's one-use HEC receipts.
 * An invalid host environment must fail closed, never silently choose a path.
 */
export function privateNativeApprovalStores():readonly string[]|undefined{
  const active=openClawStateDir();
  if(!active)return;
  return Array.from(new Set([defaultRoot(),active].map(
    root=>join(root,"state","safeautonomy-execution-approvals"))));
}
