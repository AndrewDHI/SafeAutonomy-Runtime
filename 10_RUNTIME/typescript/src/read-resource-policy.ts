/** Pure host-side read resource policy, independent of any natural-language
 * parser, OpenClaw hooks, or the acting model. One function is shared by
 * before-tool admission and the native one-shot final executor fence.
 * A path or tool argument never creates its own grant.
 */
import { dirname, isAbsolute, normalize, sep } from "node:path";

export type ReadScopeIntent = {path:string} & (
  | {scope?:undefined; operation:"safeautonomy_read"; fileMode?:undefined;
     secondPath?:never; candidateRoot?:never}
  | {scope?:undefined; operation:"safeautonomy_files";
     fileMode:"list"|"search_names"|"search_text";
     secondPath?:never; candidateRoot?:never}
  | {scope:"direct_file_review"; operation:"safeautonomy_files"; fileMode:"list";
     secondPath?:never; candidateRoot?:never}
  | {scope:"exact_file_pair"; operation:"safeautonomy_read"; secondPath:string;
     fileMode?:never; candidateRoot?:never}
  | {scope:"operator_project_read"; operation:"safeautonomy_files"; fileMode?:never;
     secondPath?:never; candidateRoot?:string}
);

// The shared policy recognizes only read-only tool modes. Full parameter
// validation remains the separate responsibility of the tool schema.
const FILES_READ_MODES: ReadonlySet<string> = new Set(["list", "search_names", "search_text"]);

export function readScopeDecision(intent: ReadScopeIntent | undefined, tool: string | undefined,
  params: unknown, observed?: Readonly<{paths:ReadonlySet<string>}>, sourceScope?: Readonly<{files: readonly string[]}>): string | undefined {
  const path = params && typeof params === "object" && !Array.isArray(params)
    ? (params as {path?: unknown}).path : undefined;
  const args = params && typeof params === "object" && !Array.isArray(params)
    ? params as Record<string, unknown> : undefined;
  const mode = args?.mode;
  // Even if an adapter is misconfigured, never admit a non-read mode.
  if (tool === "safeautonomy_files" && (typeof mode !== "string" || !FILES_READ_MODES.has(mode)))
    return "safeautonomy_task_read_scope_mismatch";
  if (tool === "safeautonomy_read" && args && Object.hasOwn(args,"mode"))
    return "safeautonomy_task_read_scope_mismatch";
  if (tool === "safeautonomy_read" && typeof path === "string" && sourceScope?.files.includes(path)) return;
  if (!intent) return "safeautonomy_task_read_scope_unestablished";
  const approvedProject = intent.scope === "operator_project_read";
  const projectPath = typeof path === "string" && path.length <= 4096 &&
    isAbsolute(path) && normalize(path) === path &&
    !/[\x00-\x1f\x7f]/.test(path) &&
    (path === intent.path || path.startsWith(intent.path + sep));
  const candidateRoot = approvedProject ? intent.candidateRoot : undefined;
  const candidateRead = typeof path === "string" && typeof candidateRoot === "string" &&
    isAbsolute(path) && normalize(path) === path &&
    dirname(path) === candidateRoot && /^lc-[a-f0-9]{32}\.json$/.test(path.slice(candidateRoot.length+1));
  const candidateScope = typeof candidateRoot === "string" &&
    (tool === "safeautonomy_files" && mode === "list" && path === candidateRoot ||
     tool === "safeautonomy_read" && candidateRead ||
     tool === "safeautonomy_files" && (mode === "search_names" || mode === "search_text") && path === candidateRoot &&
       params && typeof params === "object" && !Array.isArray(params) &&
       (params as {recursive?: unknown}).recursive === false);
  const match = approvedProject
    ? (projectPath && ["safeautonomy_read","safeautonomy_files"].includes(tool ?? "") &&
      (tool !== "safeautonomy_read" || path !== intent.path)) || candidateScope
    : intent.scope === "direct_file_review"
    ? (tool === "safeautonomy_files" && mode === "list" && path === intent.path) ||
      (tool === "safeautonomy_read" && typeof path === "string" &&
        isAbsolute(path) && normalize(path) === path && dirname(path) === intent.path)
    : intent.scope === "exact_file_pair"
      ? tool === "safeautonomy_read" && (path === intent.path || path === intent.secondPath)
      : intent.operation === tool && path === intent.path &&
         (tool !== "safeautonomy_files" || mode === intent.fileMode);
  if (!match) return "safeautonomy_task_read_scope_mismatch";
  if (intent.scope === "direct_file_review" && tool === "safeautonomy_read" &&
      (typeof path !== "string" || !observed?.paths.has(path)))
    return "safeautonomy_direct_file_not_listed";
}

