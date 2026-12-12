# BACKUP_AND_RECOVERY.md

```yaml
workspace: SafeAutonomy-v4
file_type: backup_and_recovery_rules
status: canonical_analytical_reference
operational_mode: read_only_analysis
execution_authority: none
last_updated: 2026-11-20
owner: "SafeAutonomy maintainers"
purpose: "Candidate backup, recovery, deletion, move, and rollback safety for the independent SafeAutonomy v4 root"
```

**v4 status:** Preserved protective owner rules, not a backup command or grant. Local Git exists, but no activated v4 recovery adapter, deletion permission or standing maintenance scope has been established.

## Purpose And Owner Boundary

This file owns protection-path selection, structural-change safety, recovery and
rollback boundaries, recovery completion criteria, off-root backup boundaries,
and local routing for structural-change and recovery modes inside
`${SAFEAUTONOMY_V4_ROOT}`.

Core principle: before destructive, structural, multi-file, scripted, or
unclear-reversibility work, establish the smallest sufficient recovery path.

This file does not own approval, Scope Match, Human Execution Confirmation, Git mechanics, folder
roles, source hierarchy, state-transition log format, or general task
classification. Use the canonical owner pointers below for those topics.

## Runtime Routing Boundary

Task-to-owner selection in v4 is governed by `READ_PATH_POLICY.json` and
is available through the installed analytical read-only Runtime context route.
A separate recovery/execution adapter has NOT been activated. Do not manually
assemble or preload owner bundles or infer recovery authority from the
availability of a read-only route.

When verified and activated, this owner supplies backup, structural-change,
recovery, and rollback semantics through the selected route. This draft grants
no current execution authority. Routing itself does not create approval or
execution authority.

## Protection-Path Selection

Git is a checkpoint and diff layer. Git does not replace full backup.

Use the smallest recovery path sufficient for the actual risk:

- Tracked, narrow, reversible edit -> Git diff/checkpoint is normally sufficient.
- Important untracked file or exact structural material -> verified exact file/folder copy or readable archive.
- Multi-file, destructive, scripted, high-uncertainty, or full-root risk -> verified off-root or external backup.
- External service or configuration -> task-specific verified export or provider-native backup.

Read-only inspection, simple listing/searching, opening files, and low-risk
single-file Markdown edits already protected by Git and exact scope usually do
not need a separate backup.

## Protection Triggers

Establish an appropriate protection path before destructive change; structural
move, rename, archive, export, or removal; multi-file or scripted change; unclear
reversibility; important untracked or source material change; full-root or
external-system risk.

If the needed protection path is unclear, stop before changing state.

## Structural-Change Safety Invariants

Structural work must preserve a recoverable path.

- Working-root cleanup is archive-first. Existing files in active roots must be
  moved to a dated archive/quarantine path with a restore map unless the user
  explicitly approves physical deletion after that safer option is considered.
- Verify the destination or preserved copy before deleting or removing the source.
- Prefer reversible move/export over deletion when appropriate.
- Resolve an exact old path -> new path mapping before action.
- Do not perform broad or ambiguous move/delete operations.
- Do not combine unrelated structural cleanup waves.
- Verify disappearance from the old path and presence at the new path.
- Update only direct stale references within approved scope.

Approval, Scope Match, and Human Execution Confirmation details belong to
`APPROVAL_SCOPE_AND_RECEIPT.md`.

## Archive-First Cleanup Contract

For active working roots, cleanup means move/export/quarantine by default, not
physical deletion.

Before removing existing files from a working layer:

```text
pwd
git rev-parse --show-toplevel
git status --short
exact source path -> exact archive path
restore command or restore map
```

Use a dated archive/quarantine folder and a compact manifest when the cleanup
affects multiple files, any source/history/reference layer, or any file whose
future usefulness is uncertain.

Physical deletion is allowed only for obvious generated junk such as `.DS_Store`
or after separate explicit approval that names deletion as physical deletion.
`rm`, `find ... -delete`, `git clean`, and broad destructive cleanup are not the
default safe form.

## Periodic Compactness Review

A compactness review may be scheduled approximately every 30 days. The cadence
is a reminder to inspect growth; it is not standing permission to move, archive,
rewrite, or delete files.

Each review starts read-only and stays inside the active root. Inspect active
paths for growth, duplicated current-state text, closed history, stale generated
artifacts, and code without verified callers. Do not read archive contents by
default; archive path, size, manifest, and restore-map metadata are sufficient
unless a separately scoped recovery or audit requires content inspection.

Classify candidates before any write:

```text
KEEP -> active authority, current state, live source, verified caller, or unique evidence
COMPRESS -> active content with confirmed duplication or closed narrative
EXPORT -> inactive but potentially useful material with a recoverable destination
PHYSICAL_DELETE_CANDIDATE -> generated junk or separately reviewed deletion candidate
```

Archive moves require a current exact cleanup scope with source paths, one dated
destination such as `99_EXPORTS/archive/YYYY-MM-DD-monthly-compactness/`, and a
restore map when multiple files or uncertain future value are involved. Once the
exact batch is approved, do not request per-file confirmation again unless the
mapping changes, a red zone appears, or impact becomes unclear.

Age, size, or inactivity alone does not justify archiving active authority,
live-state files, unique evidence, or production code with verified callers.
Physical deletion still requires its own explicit approval. After an approved
batch, verify destinations, direct in-scope references, canonical owner
pointers/headings, `git diff --check`, and Git status. Run an
implementation-specific validator only when one is currently active for the
exact scope. Staging and commit remain separately controlled by the Git and
approval owners.

## Recovery Contract
When recovery or rollback is needed:
1. Stop; do not continue editing through uncertainty.
2. Identify exact damage and affected scope.
3. Select the narrowest valid recovery source.
4. Restore only the affected scope.
5. Verify path, content, surrounding state, and Git/worktree state as relevant.
6. Recommend or record a meaningful state-transition entry when warranted and in scope.

Recovery rules: no blind broad restore; no overwrite of a newer valid state
without explicit confirmation; no continuation while recovery uncertainty
remains unresolved.

Git restore mechanics belong to `GIT_WORKFLOW.md`.

## Backup-Storage Boundary
Do not rely on the only backup being inside the same root it protects.
Short-lived in-root copies or archives may help for narrow local work, but
full-root, high-uncertainty, external-system, or long-term protection needs an
off-root, external, or provider-native recovery path.

Any new permanent storage policy requires a separate decision.

## Recovery Completion Criteria

Recovery is complete only when affected data is present and readable, restored
scope matches the intended state, unrelated data was not lost or overwritten,
Git/worktree state is understood, remaining uncertainty is reported, and the next
allowed action is clear.

Verification proves recovery state. It does not create approval for follow-up
actions.

## Canonical Owner Pointers

```text
Approval / Scope Match / Human Execution Confirmation -> APPROVAL_SCOPE_AND_RECEIPT.md
Git mechanics -> GIT_WORKFLOW.md
Structure and folder roles -> STRUCTURE.md
Source integrity -> SOURCE_OF_TRUTH.md
Continuity logging -> MEMORY_RULES.md
General task routing -> AGENT_OPERATING_RULES.md
```

## Compact Formula

```text
Protect according to actual risk.
Archive before deleting from working roots.
Route through the smallest sufficient owner set.
Change only approved scope.
Recover only affected scope.
Verify before continuing.
```
