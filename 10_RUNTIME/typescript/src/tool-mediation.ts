/** Private native execution approval receipts remain host-only.
 * The retired OpenClaw core-read mediation is archived, not executable. */
import { realpathSync } from "node:fs";
import { homedir } from "node:os";
import {basename, dirname, join, resolve, sep} from "node:path";
import {privateNativeApprovalStores} from "./openclaw-state-root.js";

export function isPrivateNativeApprovalPath(rawPath: string): boolean {
  const roots=privateNativeApprovalStores();
  // Invalid host-provided profile path: never silently omit the private fence.
  if(!roots)return true;
  // /var can resolve to /private/var on macOS. Protect both spellings and
  // symlink aliases, including a not-yet-created file inside the private dir.
  const stores=Array.from(new Set(roots.flatMap(root=>{
    try{return [root,realpathSync(root)];}
    catch{return [root];}
  })));
  const within=(candidate:string)=>stores.some(
    root=>candidate===root||candidate.startsWith(root+sep));
  const expanded = rawPath === "~" ? homedir()
    : rawPath.startsWith("~/") ? join(homedir(), rawPath.slice(2)) : rawPath;
  const candidate = resolve(expanded);
  if(within(candidate))return true;
  try{
    if(within(realpathSync(candidate)))return true;
  }catch{/* Missing leaf may still be in a symlinked private parent. */}
  try{
    return within(join(realpathSync(dirname(candidate)),basename(candidate)));
  }catch{return false;}
}
