# MEMORY_RULES.md

```yaml
workspace: SafeAutonomy-v4
file_type: memory_update_rules
status: canonical_analytical_reference
operational_mode: read_only_analysis
execution_authority: none
last_updated: 2026-11-29
owner: "SafeAutonomy maintainers"
purpose: "Candidate v4 owner for memory persistence, classification, review, and continuity"
```

**v4 status (verified 2026-11-29):** These memory-persistence rules remain canonical analytical references. The owner approved two SEPARATE narrow create-only v4 recording scopes on 2026-11-15: inactive learning candidates (Detect -> Record -> Notify) and open/unreviewed remarks (Detect -> Classify -> Preserve). These governance approvals do not activate tools. Both `safeautonomy_learning_candidate_record` and `safeautonomy_remark_record` are currently DISABLED in the root/main OpenClaw allowlists; no automatic memory persistence is currently available. Any future enablement needs a separate explicit operator authorization and verified native owner/run/workspace/tool scope. No other semantic-memory write, autonomous promotion, Continuity writer, consequential execution or standing authority is active. The retired Proof ledger stays retired. Source/V3 state and permissions do not transfer.

## Purpose

This file owns how SafeAutonomy may persist, classify, update, link, and verify
memory inside `${SAFEAUTONOMY_V4_ROOT}`,
after the corresponding v4 mechanisms and authorizations are established.

Memory supports continuity and learning. It does not replace current state,
source authority, execution authority, or active owner rules.

## Owner Boundary

This file owns:

```text
persistence authority and boundaries
memory update workflow
classification and extraction for stored material
Human Review semantics for memory artifacts
state-transition and daily-log memory
profile and technical-command memory
traceability and uncertainty handling
```

It does not own signal/deviation detection, truth/source authority, execution
approval, Git mechanics, backup/recovery, folder structure, or live current
state.

`AGENT_OPERATING_RULES.md` owns detection criteria.
`SOURCE_OF_TRUTH.md` owns truth/source/status semantics.
In an active future v4, a verified Runtime may maintain passive host-observed
Continuity records; SESSION_START_PROTOCOL.md owns that procedure and explicit
session-bound history/diagnostics. The legacy APPROVAL owner's Standing
Continuity Maintenance Delegation does not apply to v4. Any future v4 delegation
for technical observations or receipts requires separate approval and binding;
it does not grant agent-authored semantic memory writes or promote claims.

## Persistence Kernel

Detection is not permission to persist.

Learning evidence, repeated friction, candidate lessons, Human Review,
validation, history, prior success, or classifier output do not create authority.

Qualifying learning candidate: Detect -> Record -> Notify. The owner approved
the v4-specific standing candidate-only delegation on 2026-11-15, governed by
`APPROVAL_SCOPE_AND_RECEIPT.md`. When the installed
`safeautonomy_learning_candidate_record` is available under the verified v4
native plugin and exact scope, it may create one inactive record without
per-candidate approval. Recording never promotes or activates; continue the
task. An indeterminate outcome means the candidate may exist: notify, do not
retry automatically. If the recorder or verified native binding is absent,
surface the candidate inline, do not write. See Candidate Persistence below.

Outside the two separately approved create-only recorder scopes (both currently
disabled), other agent-initiated memory persistence requires current explicit
exact-scope write authority for the target non-authority layer or explicit
current session approval. Neither stored delegation text nor a model request
enables an otherwise disabled recorder.

Without persistence scope, surface the useful signal inline and recommend the
smallest exact-scope persistence step. Do not write.

Memory artifacts are non-authority unless a separate current Human Execution Confirmation and
Scope Match explicitly promote an exact owner change.

Human Review may classify, accept, merge, reject, close, or recommend further
work. It does not authorize investigation, correction, owner edits, code
changes, runtime enforcement, or execution.

Do not silently persist credentials, tokens, private keys, private payloads,
unnecessary identifiers, private-document contents, full restricted-operation commands,
transcripts, or unrelated user data.

Persistence should be minimal, sanitized, traceable, deduplicated, and stored
only in the correct layer.

## Controlled Learning Boundary

SafeAutonomy may learn from completed tasks, failures, user corrections,
verification results, repeated friction, near misses, and regression-worthy
behavior.

The agent may detect and recommend a learning candidate, but this file governs
whether and how that candidate may be stored.

Compact lifecycle:

```text
observe -> classify -> extract -> compare -> recommend
        -> persist only with current scope
        -> promote only with separate owner authority
        -> retrieve as context, never as authority
```

Prefer the smallest reusable lesson. Preserve uncertainty and distinguish
single-case evidence from repeated or verified patterns. Before proposing an
owner patch, check whether an existing active rule already covers the behavior.

Do not create learning artifacts for ordinary discussion, routine browsing,
already-clear cases, or one-off noise.

A useful learning outcome prevents recurrence, shortens the path, consolidates
duplicate logic, or justifies no action.

## Memory Update Cycle

Every important memory update follows:

```text
1. Capture  - preserve meaning
2. Classify - identify the information type
3. Extract  - keep only useful future-facing units
4. Link     - connect to project/source/context
5. Review   - preserve fact/interpretation/hypothesis/decision boundaries
6. Commit   - save only to the correct memory layer and current exact scope
```

## Capture

Incoming material may include user ideas, sources, technical instructions,
commands, errors/fixes, practical verification, project decisions,
contradictions, and important dialogue fragments.

Rule:

```text
Preserve the meaning first. Decide where it belongs second.
```

Do not turn incoming material directly into final knowledge.

## Classify

Before writing memory, classify it as one of:

```text
source | claim | contradiction | idea | decision | procedure | error_fix |
project_state | profile_fact | summary | question | learning_candidate
```

Control question:

```text
Am I storing a fact, idea, hypothesis, contradiction, procedure, decision,
or non-authority candidate?
```

Truth/source/status semantics remain in `SOURCE_OF_TRUTH.md`.

## Extract

Extract only what helps future work.

From a source: description, topics, claims, contradictions, related projects,
importance, processing status.

From a user idea: core idea, related project, status, risks, next step.

From an error: what broke, where, cause, fix, reusable prevention.

From a decision: exact decision, confirmation, date, status, related sources,
and consequences.

Do not strengthen the stored claim beyond the evidence.

## Link

Important memory should point to the relevant project, source, or context index.

```text
Memory without links is easy to lose.
```

Folder/project structure is owned by `STRUCTURE.md`.

## Review

Before saving, check:

```text
Fact -> source/evidence preserved?
Interpretation -> marked as interpretation?
Hypothesis -> marked draft / needs_verification?
Contradiction -> preserved rather than smoothed?
Decision -> explicitly confirmed by the user?
Low confidence -> uncertainty preserved?
Duplicate -> existing record/owner/candidate checked?
```

AI suggestion is not a decision.

Detailed truth and decision semantics remain in `SOURCE_OF_TRUTH.md`.

## Commit Map

| Type | Intended canonical memory layer (v4; verify existence and exact scope before use) |
|---|---|
| New source | `03_SOURCE_CARDS/` |
| Claim | `CLAIMS.md` or `05_CLAIMS_AND_CONTRADICTIONS/` |
| Contradiction | `CONTRADICTIONS.md` |
| Human-confirmed decision | `DECISIONS.md` |
| Summary/synthesis | `02_LLM_WIKI/` |
| Project state | project `CONTEXT_INDEX.md` |
| Procedure | applicable canonical owner file or project `RUNBOOK.md` |
| Error/fix | `ERRORS_AND_FIXES.md` when present/in scope |
| Long-term user fact | `USER_PROFILE.md` |
| Learning candidate | `09_SELF_LEARNING/CANDIDATES/` |
| Raw daily history | `04_DAILY_LOGS/` |
| Meaningful state transition | `04_DAILY_LOGS/state_transitions/YYYY-MM-DD.md` |

Only write files explicitly inside the current approved scope.

## New Ideas

Store new user ideas cautiously with status such as:

```text
idea | draft | promising_direction
```

Preserve core meaning, link to the project, mark status, note risks, and propose
a next step.

Do not turn an idea into a decision, claim it is proven, or merge it with a
confirmed decision.

## Bounded Remark Recording in V4

Material observations, gaps and contradictions are classified under
AGENT_OPERATING_RULES and SOURCE_OF_TRUTH before persistence. The owner
approved only the exact create-only `safeautonomy_remark_record` interface
under the separate scope in APPROVAL_SCOPE_AND_RECEIPT. A confirmed call
creates an `open`, `unreviewed` record in fixed
`05_CLAIMS_AND_CONTRADICTIONS/`, with `authority_effect: none`.
The record is NOT a verified fact, a learning candidate or a canonical rule.
It shares the atomic create-only primitive with the candidate recorder.
No arbitrary filesystem writes, overwrite, deletion or automatic promotion.
Check related material to avoid duplicates; report indeterminate outcomes
without retry. Candidate lessons may be linked but recorded separately
under the independent create-only delegation for INACTIVE candidate records.
"Inactive" describes the candidate's record state, not a callable tool or
operationally enabled delegation. Both recorders are currently disabled.

## Contradiction Memory

Record meaningful conflicts, unsupported strong claims, safety/governance
tensions, or memory-distortion risks when persistence is in scope.

Useful fields:

```text
id; topic; claim_a; claim_b; conflict_type; status; analysis;
working_resolution; next_step
```

Do not smooth a contradiction into compromise without verification.

## Decision Memory

Persist a decision only after explicit human confirmation.

Examples of confirmation:

```text
confirm this decision | agreed | proceed as decided | this is my choice | record this decision
```

Useful fields:

```text
id; decision; confirmed_by; date; status; reason; related_projects;
related_sources; related_contradictions; consequences
```

If the user did not confirm it, it remains proposal or hypothesis.

## Daily Logs

`04_DAILY_LOGS/` stores chronological work history, not live current state.

Useful headings:

```text
Context; Worked on; Decisions; New ideas; Contradictions found; Next steps
```

Do not write daily logs merely because a conversation occurred.

## State-Transition Logs

State-transition memory preserves meaningful workspace-state changes, not full
dialogue transcripts.

```text
Dialogue is raw material.
Decision is memory.
State transition is continuity.
Verification is trust.
```

Store at:

```text
04_DAILY_LOGS/state_transitions/YYYY-MM-DD.md
```

Once separately installed and verified, v4 Runtime Continuity may retain
host-observed technical records without automatically injecting them into prompts.
State-transition logs preserve semantic history under these memory-write rules;
any future passive Continuity does not require an agent to produce such logs.
Neither history nor a technical turn receipt alone verifies current state or
semantic completion. A previous next step is orientation, not
execution permission. Explicitly requested semantic recovery may use the smallest
relevant evidence under SESSION_START_PROTOCOL.md.

Useful triggers include:

```text
mode/root/authority change
exact-scope task completion
committed checkpoint
human-confirmed decision
next-step change
open loop opened/closed
blocker transition
near miss or rollback
corrected wrong action
structural cleanup
owner-boundary clarification
final clean checkpoint after complex work
```

Write a compact transition only when logging is inside current exact scope or
the user has explicitly approved logging for the current session.

If useful but not in scope, recommend one exact-scope append instead.

Do not create state-transition entries for ordinary discussion, small
explanations, raw dialogue, temporary thoughts, or unconfirmed draft ideas.

## USER_PROFILE Memory

`USER_PROFILE.md` stores only long-term information useful to future work:
goals, stable work style, explanation preferences, projects, technical level,
working constraints, and decision style.

Do not store one-off thoughts, temporary tasks, raw logs, unverified advice,
secrets, credentials, private keys, or irrelevant biography.

## Technical Command Memory

Store commands only when reusable and useful.

Useful fields:

```text
command; context; risk_level; requires_confirmation; notes
```

Do not store high-risk commands as "just run this". Preserve context, risk,
approval need, and verification notes.

Execution authority remains with `AGENTS.md`,
`APPROVAL_SCOPE_AND_RECEIPT.md`, `GIT_WORKFLOW.md`, and
`BACKUP_AND_RECOVERY.md`.

## Updating Existing Memory

Before updating an existing memory record, check:

```text
what changes
fact / hypothesis / decision / summary
source/evidence
contradiction impact
AI summary vs human decision
confirmation need
duplicate or superseded record
```

Memory updates must be traceable: it should be clear why a record appeared or
changed.

Do not silently erase an older conflicting record merely to make memory look
consistent.

## Minimal Memory Structure

Memory-relevant layers include:

```text
SOURCE_OF_TRUTH.md
MEMORY_RULES.md
USER_PROFILE.md
project CONTEXT_INDEX.md / DECISIONS.md / CONTRADICTIONS.md / CLAIMS.md
03_SOURCE_CARDS/
04_DAILY_LOGS/
```

Full folder semantics remain in `STRUCTURE.md`.

## Uncertainty Handling

If uncertain:

```text
mark draft or needs_verification
preserve unresolved questions
do not decide for the user
do not delete an older version without reason
propose the next verification step
```

Uncertainty must be preserved explicitly.

## Owner Pointers

```text
Signal/deviation detection -> AGENT_OPERATING_RULES.md
Truth/source/status authority -> SOURCE_OF_TRUTH.md
Passive technical records / explicit history and diagnostics -> Runtime Continuity (SESSION_START_PROTOCOL.md)
Session startup/read path -> SESSION_START_PROTOCOL.md
Git mechanics -> GIT_WORKFLOW.md
Approval/Human Execution Confirmation/restricted operations -> ../AGENTS.md and APPROVAL_SCOPE_AND_RECEIPT.md
Backup/recovery -> BACKUP_AND_RECOVERY.md
Structure/folder roles -> STRUCTURE.md
```

## Short Formula

```text
Detecting is not persisting.
Memory is not authority.
Persist only with current exact scope.
Capture carefully.
Classify honestly.
Extract minimally.
Link to context.
Review before writing.
Preserve uncertainty.
State transitions preserve continuity, not permission.
```

## Candidate Persistence

`learning_candidate` belongs in `09_SELF_LEARNING/CANDIDATES/`, not daily logs.
Daily log != learning candidate != canonical rule. Candidate != authority,
approval, or promotion. Each candidate remains inactive until separate review
and separately authorized promotion. Detection criteria remain exclusively in
`AGENT_OPERATING_RULES.md`; recording does not verify the lesson's truth.

Use the installed, bounded recorder only under the specifically approved
2026-11-15 v4 delegation and verified native tool binding. The legacy
original-system grant was not transferred. Supply only concise sanitized text: `observation`, `interpretation`,
`evidence_reference`, `why_preserve`, and optionally `promotion_condition`.
Separate observations from interpretations. References are caller claims, not
Runtime-verified evidence. A promotion condition describes possible future
human consideration, never approval. Existing privacy restrictions apply;
neither this schema nor the tool is a universal secret detector.

The original implementation contract to preserve for a future v4 adapter is:
it generates `id`, UTC `created_at`, `status: inactive`,
`authority_effect: none`, and `promotion: none`; semantic fields are nested in
`content` in a JSON file named `lc-<generated UUID hex>.json`. Extra input fields
are rejected. Each nonempty text field is at most 2048 UTF-8 bytes; input and
complete stored record are each at most 8192 bytes. Free text cannot override
metadata and remains untrusted data. Destination and filename are not model
inputs. Creation is atomic and create-only; no overwrite, deletion, rename,
arbitrary path, or symlink traversal is provided. No scan or index is required;
use already available evidence to avoid duplicates without expanding reads.

Only after a confirmed response from a verified active v4 recorder, notify briefly:

```text
Self-learning: candidate created: <id/path>
status: inactive; authority_effect: none; promotion: none
```

This is notification, not a Human Execution Confirmation; continue the current task unless another
rule requires stopping. Optionally give one short reason. A confirmed denial or
pre-creation failure reports no candidate created. A lost response or a failure
after possible creation reports an indeterminate outcome: the candidate may
already exist. Notify truthfully and do not automatically retry. If recording
is unavailable, surface the signal inline and the recording limitation; never
substitute a daily-log write, invent success, or expand tool authority.

Candidate recording alone does not activate a rule. Review, promotion, editing,
and cleanup need separate applicable authority and capabilities.
