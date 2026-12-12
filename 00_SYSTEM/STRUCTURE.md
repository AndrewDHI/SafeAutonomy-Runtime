# STRUCTURE.md

```yaml
system: SafeAutonomy v4
version: v4-structure-draft
status: non_authority_prototype_structure_map
last_updated: 2026-11-20
owner: "SafeAutonomy maintainers"
purpose: "Non-authoritative folder and owner-reference map of the single V4 root"
```

**Purpose:** This is a navigational map of folders and canonical document
references. It does not replace policy, record current work, grant execution
scope, or activate an owner. The project root is the parent of `00_SYSTEM/`;
this document does not hard-code a machine-specific absolute path.

## Root layout

```text
SafeAutonomy v4/
  README_START_HERE.md               current navigation and status checklist
  AGENTS.md                          root analytical boundaries
  NEXT_ACTIONS.md                    compact current task queue
  WORK_JOURNAL.md                    verified work journal
  ROUTING_REARCHITECTURE_MASTER_PLAN_20261110.md  complete historical plan
  00_SYSTEM/                         canonical owners and source-routing policy
  01_PROJECTS/                       project notes and phase references
  02_LLM_WIKI/                       research summaries
  03_SOURCE_CARDS/                   source provenance and document status
  04_DAILY_LOGS/                     dated work history
  05_CLAIMS_AND_CONTRADICTIONS/      unresolved claims and findings
  06_RAW_SOURCES/                    raw reference material
  07_OPEN_BRAIN/                     ideas and draft research
  08_PROTOTYPES/                     inactive experiments
  09_SELF_LEARNING/                  inactive learning candidates
  10_RUNTIME/                        existing Python/TypeScript runtime
  11_TESTS/                          independent tests, scenarios and results
  99_EXPORTS/                        archived evidence and previous exports
  USER_WORKSPACE/                    user-supplied materials
  _INBOX/                            incoming data
```

## Canonical owners and entry points

| File | Purpose |
|---|---|
| `AGENTS.md` | Root analytical constraints and current status |
| `00_SYSTEM/AGENT_OPERATING_RULES.md` | Model behavior, task selection and deviations |
| `00_SYSTEM/READ_PATH_POLICY.json` | Registered context and read routes |
| `00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md` | Scope, confirmation, result receipts |
| `00_SYSTEM/EMERGENCY_PROTOCOL.md` | Analysis of life-critical scenarios |
| `00_SYSTEM/SOURCE_OF_TRUTH.md` | Source provenance and assertion status |
| `00_SYSTEM/SESSION_START_PROTOCOL.md` | Session start and closeout |
| `00_SYSTEM/MEMORY_RULES.md` | Observations, candidates and memory/write boundaries |
| `00_SYSTEM/BACKUP_AND_RECOVERY.md` | Backup and restoration constraints |
| `00_SYSTEM/GIT_WORKFLOW.md` | Git change-management constraints |
| `00_SYSTEM/MODULES/EXECUTION_DEVIATION.md` | Dependent rules for execution deviations |
| `00_SYSTEM/MODULES/EXTERNAL_REMOTE_WORK.md` | Dependent rules for external/remote tasks |

## Document boundaries

- `STRUCTURE.md` is navigation only. `NEXT_ACTIONS.md` is the current queue.
  `WORK_JOURNAL.md` and `04_DAILY_LOGS/` are work history.
  `99_EXPORTS/` is archive and prior evidence, not a live rules source.
- `05_CLAIMS_AND_CONTRADICTIONS/` holds open findings;
  `09_SELF_LEARNING/CANDIDATES/` holds inactive candidates.
  Applicable recording and review conditions come from `MEMORY_RULES.md`
  and `APPROVAL_SCOPE_AND_RECEIPT.md`, not this directory map.
- `11_TESTS/` is optional for production runtime operation; its scenarios
  and results never confer normative authority. README and reference material
  do not become canonical simply by being readable.
- Check actual current routes, registered tools and permissions in the
  applicable owners, Runtime and installed profile. A folder or label alone
  activates nothing. Keep this single V4; no parallel working project is implied.
