/** NA-002: pure host read policy, no OpenClaw or language-parser dependencies.
 * This is a NEW test, not evidence that any currently denied scope is granted.
 */
import assert from "node:assert/strict";
import {resolve, join} from "node:path";
import {fileURLToPath, pathToFileURL} from "node:url";
const project = process.env.SAFEAUTONOMY_V4_ROOT ?? fileURLToPath(new URL("../",import.meta.url));
const dist = process.env.SA_V4_SMOKE_DIST ?? join(project,"10_RUNTIME/typescript/dist");
const {readScopeDecision: check} = await import(pathToFileURL(join(dist,"read-resource-policy.js")).href);
const root="/example/authorized";
const file=root+"/one.txt",file2=root+"/two.txt",outside="/example/private/secret.txt",dir=root+"/docs";
const candidateRoot="/example/work/09_SELF_LEARNING/CANDIDATES";
const goodCandidate=candidateRoot+"/lc-"+"a".repeat(32)+".json";
const cases=[
  ["no_scope","safeautonomy_read",{path:file},undefined,false],
  ["one_file","safeautonomy_read",{path:file},{operation:"safeautonomy_read",path:file},true],
  ["wrong_one_file","safeautonomy_read",{path:file2},{operation:"safeautonomy_read",path:file},false],
  ["wrong_one_op","safeautonomy_files",{path:file,mode:"list"},{operation:"safeautonomy_read",path:file},false],
  ["directory_list","safeautonomy_files",{path:dir,mode:"list"},{operation:"safeautonomy_files",fileMode:"list",path:dir},true],
  ["directory_search_denied","safeautonomy_files",{path:dir,mode:"search_text"},{operation:"safeautonomy_files",fileMode:"list",path:dir},false],
  ["pair_a","safeautonomy_read",{path:file},{operation:"safeautonomy_read",scope:"exact_file_pair",path:file,secondPath:file2},true],
  ["pair_b","safeautonomy_read",{path:file2},{operation:"safeautonomy_read",scope:"exact_file_pair",path:file,secondPath:file2},true],
  ["pair_unknown","safeautonomy_read",{path:outside},{operation:"safeautonomy_read",scope:"exact_file_pair",path:file,secondPath:file2},false],
  ["direct_list","safeautonomy_files",{path:dir,mode:"list"},{operation:"safeautonomy_files",scope:"direct_file_review",fileMode:"list",path:dir},true],
  ["direct_unlisted","safeautonomy_read",{path:dir+"/inside.txt"},{operation:"safeautonomy_files",scope:"direct_file_review",fileMode:"list",path:dir},false],
  ["standing_read","safeautonomy_read",{path:file},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},true],
  ["standing_root_not_file","safeautonomy_read",{path:root},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_list","safeautonomy_files",{path:root,mode:"list"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},true],
  ["standing_outside","safeautonomy_read",{path:outside},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_sibling","safeautonomy_read",{path:root+"-other/evil.txt"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_traversal","safeautonomy_read",{path:root+"/../private/evil.txt"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["candidate_file","safeautonomy_read",{path:goodCandidate},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},true],
  ["candidate_invalid_id","safeautonomy_read",{path:candidateRoot+"/notes.json"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},false],
  ["candidate_list","safeautonomy_files",{path:candidateRoot,mode:"list"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},true],
  ["candidate_search_nonrecursive","safeautonomy_files",{path:candidateRoot,mode:"search_names",recursive:false},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},true],
  ["candidate_search_recursive","safeautonomy_files",{path:candidateRoot,mode:"search_names",recursive:true},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},false],
  ["source_read","safeautonomy_read",{path:outside},undefined,true,undefined,{files:[outside]}],
  ["source_write_denied","safeautonomy_files",{path:outside,mode:"list"},undefined,false,undefined,{files:[outside]}],
  // NA-002: the core policy itself rejects invalid tool modes, even if an
  // outer adapter (currently OpenClaw) also validates the tool schema.
  ["standing_search_names","safeautonomy_files",{path:dir,mode:"search_names",query:"needle"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},true],
  ["standing_search_text","safeautonomy_files",{path:dir,mode:"search_text",query:"needle"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},true],
  ["standing_files_mode_absent","safeautonomy_files",{path:dir},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_files_mode_null","safeautonomy_files",{path:dir,mode:null},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_files_mode_write","safeautonomy_files",{path:dir,mode:"write"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_files_mode_execute","safeautonomy_files",{path:dir,mode:"execute"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_files_mode_invalid","safeautonomy_files",{path:dir,mode:"garbage"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_read_with_mode_write","safeautonomy_read",{path:file,mode:"write"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["standing_read_with_mode_list","safeautonomy_read",{path:file,mode:"list"},{operation:"safeautonomy_files",scope:"operator_project_read",path:root},false],
  ["candidate_files_mode_absent","safeautonomy_files",{path:candidateRoot,recursive:false},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},false],
  ["candidate_files_mode_write","safeautonomy_files",{path:candidateRoot,mode:"write",recursive:false},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},false],
  ["candidate_files_mode_invalid","safeautonomy_files",{path:candidateRoot,mode:"garbage",recursive:false},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},false],
  ["candidate_search_text","safeautonomy_files",{path:candidateRoot,mode:"search_text",query:"test",recursive:false},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},true],
  ["candidate_search_recursive_denied","safeautonomy_files",{path:candidateRoot,mode:"search_text",query:"test",recursive:true},{operation:"safeautonomy_files",scope:"operator_project_read",path:root,candidateRoot},false],
  ["source_read_with_mode_write","safeautonomy_read",{path:outside,mode:"write"},undefined,false,undefined,{files:[outside]}],
];
for(const [name,tool,params,intent,allowed,observed,source] of cases){
 const reason=check(intent,tool,params,observed,source);
 assert.equal(!reason,allowed,name+" "+(reason??"allowed"));
}
const folderIntent={operation:"safeautonomy_files",scope:"direct_file_review",fileMode:"list",path:dir};
assert.equal(check(folderIntent,"safeautonomy_read",{path:dir+"/inside.txt"},
  {paths:new Set([dir+"/inside.txt"])}),undefined,"observed direct child");
assert.ok(check(folderIntent,"safeautonomy_read",{path:dir+"/inside.txt"},
  {paths:new Set([dir+"/another.txt"])}),"unobserved child denied");
console.log("READ_RESOURCE_POLICY_PASS:",cases.length+2,"native-independent host-scope decisions");