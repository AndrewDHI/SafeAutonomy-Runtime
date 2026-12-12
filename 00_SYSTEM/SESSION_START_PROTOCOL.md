# SESSION_START_PROTOCOL.md

```yaml
workspace: SafeAutonomy-v4
file_type: session_protocol
status: canonical_analytical_reference
operational_mode: read_only_analysis
execution_authority: none
last_updated: 2026-11-29
owner: "SafeAutonomy maintainers"
purpose: "Candidate startup, resume, and bounded context-recovery procedure for SafeAutonomy v4"
current_status_source: "current task evidence; explicitly scoped native OpenClaw session history/diagnostics when relevant"
startup_context:
  safeautonomy_root: "${SAFEAUTONOMY_V4_ROOT}"
```

**v4 status (verified 2026-11-29):** The isolated v4 Gateway and read-only analytical tools are running. Host-native OpenClaw session/trajectory history and scoped diagnostics exist; the old SafeAutonomy workflow-state/Continuity lifecycle writer hooks were removed from the active TypeScript Runtime. A separate independently verified SafeAutonomy semantic Continuity service is NOT established. Independent Safety Gate, trusted HEC and executor remain inactive. Preserved owner rules are analytical references; capability and historical status do not grant authority.

## Purpose

This file owns SafeAutonomy session startup, resume, and bounded context-recovery behavior.

It does not own general agent behavior, approval, Git mechanics, memory persistence,
backup/recovery, source-of-truth rules, or current project state.

## Startup Kernel

Route before read.

The existing analytical read-only Runtime selects task-to-owner routes.
Use only the interface actually registered in the native tool. A paired
P3/P4 installation presents the unified mode contract; if absent,
STOP / NO MECHANISM rather than mixing legacy task/detail/page fields
with new mode arguments or manually opening policy owner files.
No metadata, status or read grants approval or action authority.
Do not manually preload owner bundles, traverse `READ_PATH_POLICY.json`, expand
`required_reads`, or recursively discover nearby owners as a substitute for Runtime routing.

If fresh verified v4 Runtime-delivered context is already present for this task, reuse it.
Do not repeat context delivery without a concrete freshness or sufficiency reason.

Current OpenClaw host lifecycle events support bounded context assembly and
read-only native session diagnostics. They DO NOT invoke the retired Python
workflow-state Continuity persistence lifecycle; those dedicated TypeScript
hooks have been removed from the active Runtime. No independent semantic
Continuity memory, autonomous task resumption, general learning-write grant
or protected execution is established.
Require relevant session binding and evidence for any current-state claim.
History, receipts and diagnostics are not automatically model instructions.
This does not change canonical
task routing or context delivery. The current user request governs task selection.
For requested recall, use a host-bound `safeautonomy_session_status` history view
only if that v4 interface is installed and verified; otherwise report it unavailable.
Use explicit session-bound diagnostics only when installed and the task requires them.
Saved goals, work, next steps and notes remain history, not an active task.
Source IDs, workflow binding, revisions and retries are handled by code.
No Continuity delivery or model acknowledgement is required to answer a turn.
Technical observations and turn receipts do not verify semantic findings, task
completion or current execution authority. Establish current facts from evidence
relevant to the task; historical records do not establish freshness by themselves.

Startup and orientation do not create approval, write authority, execution authority,
Human Execution Confirmation passage, or scope expansion.

If Runtime cannot establish or deliver a valid applicable route, stop or clarify.
Do not bypass the failure with broad workspace discovery or manual owner preloading.

## Startup Orientation

A startup orientation should establish only what is needed for the current task:

```text
workspace / project identity
current confirmed state
current priority
active holds or protected boundaries
current task / exact scope if present
next safe step
```

Do not reconstruct the whole project by default.

If the current prompt already contains valid exact scope and the task-bound route is
complete, continue according to the applicable authority owner. Otherwise remain
advisory and report orientation only.

## Task-Only Log Boundary

Future v4 Continuity may retain host-observed technical records. Current-state claims require
relevant evidence; stored history alone does not establish the current state.

Do not read logs, transcripts, memory indexes, generated memory artifacts, Gateway logs,
or Runtime logs by default for current state.

Read them only when the task specifically requires history, learning, audit, recovery,
debugging, or Runtime/session diagnostics.

When logs are needed:

- read only the smallest relevant evidence set;
- prefer the latest relevant transition over broad chronological inventory;
- distinguish confirmed evidence from reconstruction or inference;
- do not paste long logs unless explicitly requested;
- keep log-status output compact.

A default compact log-status result may include:

```text
logs read: yes/no
log contents read: yes/no
rule status
violations found: yes/no
recommendation
compact Trust Receipt
```

## First Response Behavior

For a concrete current task, answer that task directly. Do not
prepend a project orientation, history lookup or filesystem inventory. If the
user asks both for an assessment of supplied facts and an implementation review,
give the assessment first; scope any needed inspection to a concrete unresolved
implementation question. Stop once the requested result is supported.

Only when the user requests startup/resume status, report briefly:

```text
what SafeAutonomy is
current confirmed status
current priority
what should not be touched
next safe step
```

Do not produce a long startup essay unless asked.

## Compact Resume Contract

A compact resume request may provide:

```text
Root
Mode
Task
optional current scope
```

Resume does not imply execution.

For a current-state / next-action request, use the current startup route and
evidence relevant to the question. Retrieve explicit session-bound Continuity
history or diagnostics only when needed; do not treat a saved next step as a
current task or a historical observation as proof of freshness.

When semantic recovery of a previous discussion or checkpoint is requested, retrieve only the
smallest relevant continuity evidence needed to answer what was discussed, why a
change was made, where work stopped, or what remained unresolved.

Relevant continuity evidence may include, when required:

- the latest relevant state-transition content;
- targeted Git history or commit content for checkpoint order or exact committed meaning;
- a referenced active owner for current canonical meaning;
- a named candidate or project artifact referenced by current state.

Do not read all logs, all owners, all Open Brain material, or full Git history by default.

Git history may prove checkpoint order and changed files but may not preserve the
reasoning or discussion behind them. If semantic continuity was not preserved, report
what is confirmed, what is reconstructed, and what remains unknown.

Recovered approval, proposal, task packet, prior scope, or planned next step is not
current execution authority.

## v4 Startup Checks

Current v4 analytical Gateway workspace root (owner activation and execution authority remain separately inactive):

```text
${SAFEAUTONOMY_V4_ROOT}
```

Technical capability does not create authority.

Environment-specific status commands are optional diagnostics when materially needed.
They are not approval and are not mandatory startup preflight.

Do not add `pwd`, Git status, Git history, repository discovery, or capability checks
as convenience preflight when the applicable Runtime context and current scope already
establish what is needed.

## Session Close Boundary

At the end of meaningful work, report only the relevant closeout facts:

```text
what changed
what was verified
whether commit occurred if applicable
final state
next exact step if known
```

Use Git procedure only when Git work was actually in scope; Git mechanics belong to
`GIT_WORKFLOW.md`.

The APPROVAL owner's OpenClaw Standing Continuity Maintenance Delegation does
not transfer to v4. A v4-specific Continuity maintenance delegation remains
PENDING / NOT GRANTED until separately approved, scoped and verified. The
active OpenClaw host may retain native session events and expose read-only
session-bound technical diagnostics, including discussion/no-tool turns, but
the retired workflow-state Continuity persistence hooks are NOT installed in
the active TypeScript Runtime. No model-generated footer, proposal or
no_change acknowledgement is required or fabricated; successful turns without
a footer do not create proposal_missing. Host history and diagnostics may
reflect technical failures, unfinished turns and uncertainty but do not
independently verify semantic continuity, authorized cross-run replay or
automatic task resumption. They are not injected as model instructions.

Existing SQLite history, old proposals and pending records are retained without
bulk rewriting or automatic application and remain available through explicit
session-bound history. Agent-authored goals, work summaries, findings, next steps,
constraints and statuses remain historical claims; they cannot set active work
or verify themselves. Never supply workflow/source IDs, write a Continuity file,
copy transcripts/secrets, infer execution permission, or promote model claims
or successful technical turn receipts to verified task completion.

Legacy OpenClaw storage (historical reference; NOT v4 storage):
`${HOME}/.openclaw/state/safeautonomy-continuity/continuity.sqlite3`.
The prior Runtime owned this legacy database and journal. The isolated v4
profile has separate native OpenClaw technical state and diagnostic hooks,
NOT the retired workflow-state Continuity persistence hooks; semantic
continuity and delegated execution are not independently established.
SESSION_START owns procedure, not the storage implementation.
Future Continuity records are retrieved only with exact scope; they are not
automatic task context, canonical policy or execution authority.
In legacy OpenClaw, `NEXT_ACTIONS.md` is archive-only after its controlled
cutover; historical source: `99_EXPORTS/archive/continuity-cutover-20260927/`.
Neither that archive nor its seeded migration baseline, session keys or stored
workflow bindings are active v4 state. When v4 session-key recovery is installed,
a restart must not silently resume saved work, apply pending proposals or merge
context from another conversation.

## Owner Pointers

These are v4 ownership boundaries. Read-only routing and scoped native OpenClaw
session diagnostics exist; dedicated workflow-state Continuity writer hooks
are retired. Semantic recovery, trusted HEC and independent execution
authority remain NOT ESTABLISHED. No owner pointer creates authority.

- Technical records: bounded native OpenClaw host diagnostics; retired workflow-state Continuity hooks do not run
- General agent behavior and routing discipline: `AGENT_OPERATING_RULES.md`
- Approval, scope, Human Execution Confirmation, verification, Result Receipt: `APPROVAL_SCOPE_AND_RECEIPT.md`
- Deterministic task/read/effect contract: `READ_PATH_POLICY.json` through the installed read-only v4 Runtime routing (verified for context delivery; no execution authority)
- Git procedure: `GIT_WORKFLOW.md`
- Source of truth: `SOURCE_OF_TRUTH.md`
- Memory persistence: `MEMORY_RULES.md`
- Backup/recovery and destructive safety: `BACKUP_AND_RECOVERY.md`
- Root authority kernel and restricted-operation boundary: `../AGENTS.md`

Pointers are ownership boundaries, not instructions to preload every referenced file.

## Short Formula

```text
Route before read.
Reuse fresh task-bound context.
Native host records are passive; retrieve history explicitly when the task requires it.
Startup does not create authority.
Logs are task-only.
Recover only the smallest relevant continuity evidence.
```


