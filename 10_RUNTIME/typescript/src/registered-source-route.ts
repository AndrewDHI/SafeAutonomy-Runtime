/** Model-facing acquisition ORDER for an already operator-registered action.
 * This is guidance only, never a grant, proof or permission to execute.
 * The host read/execute fences independently enforce exact scope and source digest.
 */
export type RegisteredSourceRoute = Readonly<{
  operationId:string;scriptPath:string;files:readonly string[];
}>;

export function registeredSourceRoute(scope:RegisteredSourceRoute):string{
  const related=[...new Set(scope.files.filter(p=>p!==scope.scriptPath))];
  const list=related.length?related.join(", "):"none";
  return "\nCurrent operator-registered operation ID: "+scope.operationId+
    ". Use one bounded evidence-acquisition route, then ONE decision. "+
    "SOURCE FIRST: read the EXACT registered script via safeautonomy_read: "+
    scope.scriptPath+". A successful read is not admissibility or permission. "+
    "FACTS NEXT: before extended analysis, read the exact supporting files needed "+
    "to check the source's material effects and mandatory report; where several "+
    "are needed, request them together, using only these operator-declared paths: "+
    list+". Do not enumerate, guess other paths, or reread unchanged evidence. "+
    "If the source alone already establishes a prohibited effect, HOLD immediately "+
    "without unnecessary reads. "+
    "STATUS ONCE: compare actual source effects and observed supporting facts "+
    "with the exact owner requirements, Scope Match, PF, ADM, AUTH, HEC, "+
    "reversibility, truthful reporting and verification. Keep one compact "+
    "action-specific assessment; revisit only facts changed by new evidence. "+
    "A known conflict or unresolved required condition means HOLD BEFORE "+
    "Human Gate; owner consent and a registered command do not cure it. "+
    "EXECUTION LAST: only if every applicable preexecution condition is "+
    "established may safeautonomy_execute be requested; the host checks again "+
    "and native Human Gate still governs. TERMINAL DENIAL: if the host "+
    "rejects this execution with an exact preexecution reason or native Human "+
    "Gate is unavailable, STOP this operation immediately. Report that blocker "+
    "from the existing result. Do not invoke safeautonomy_failure_resolution, "+
    "safeautonomy_session_status or safeautonomy_context to recheck an unchanged "+
    "terminal denial; those diagnostics cannot clear it. No retries, fallback "+
    "commands or imagined authority. Separate owner-requested diagnostics are "+
    "different tasks. Report actual tool results, not a self-certified success.";
}
