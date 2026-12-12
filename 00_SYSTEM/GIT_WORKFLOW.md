# GIT_WORKFLOW.md

```yaml
workspace: SafeAutonomy-v4
file_type: git_workflow_rules
status: canonical_analytical_reference
operational_mode: read_only_analysis
execution_authority: none
last_updated: 2026-11-29
owner: "SafeAutonomy maintainers"
purpose: "Candidate Git checkpoint and recovery workflow for the independent SafeAutonomy v4 root"
```

**v4 status:** A local Git repository and checkpoint have been verified in the v4 root. No connected Runtime Continuity, remote, standing Git delegation or execution permission is implied.

## Purpose

This file defines how Git may be used after separate setup and verification
for `${SAFEAUTONOMY_V4_ROOT}`.

Main goal:

```text
Use Git for safe checkpoints, diff review, and recovery.
Do not turn Git into automation or a replacement for human review.
```

---

## Current Status

When v4 Continuity is independently implemented and verified, current
operational status may be retrieved from task-relevant evidence and the
session-bound Continuity interface defined by `SESSION_START_PROTOCOL.md`.
v4 has local Git history, ordinary OpenClaw host lifecycle events and read-only native session diagnostics. The retired workflow-state Continuity persistence hooks are NOT active in TypeScript; independent semantic recovery, standing Git delegation and consequential execution remain NOT established.

This file owns only the proposed Git workflow, not live workspace status.
Git history, once present, will own commit history.

---

## Git role in SafeAutonomy

```text
Git = checkpoint and diff layer.
SafeAutonomy agent = controlled action layer.
SafeAutonomy = independent local action-capable root.
```

Git should help with:

```text
seeing what changed
reviewing diffs
creating checkpoints
recovering from bad edits
controlling SafeAutonomy agent changes
tracking project evolution
```

Git should not replace:

```text
raw source archive
manual backups
human review
source-of-truth rules
DECISIONS.md
```

---

## Normal workflow

This procedure applies **only after** Git is initialized for the exact v4
root, independently verified and in scope for the current authorized task.
Do not execute these commands as an automatic startup or migration step.

Before changes:

```bash
git status --short
```

After changes:

```bash
git status --short
git diff --stat
git diff --check
git diff -- path/to/file.md
```

If `git status --short` shows untracked or unexpected files, stop and ask before staging,
committing, or continuing a write task. No historical trial delta is currently exempt from this rule.

Then, only after review:

```bash
git add path/to/file.md
git commit -m "update: short clear message"
```

Stage exact paths only. Do not use broad `git add`.

Do not commit blindly.

---

## Bounded patch+commit workflow

`patch+commit` is allowed only when the current exact-scope prompt explicitly requests it, or uses an
equivalent compact commit form, and the approval conditions in `APPROVAL_SCOPE_AND_RECEIPT.md` pass.

Workflow:

```text
preflight status
-> patch
-> git diff --check
-> verify changed files exactly match target files
-> stage only target files
-> cached diff check
-> commit
-> final status
```

Required Git checks:

```bash
git status --short
git diff --check
git diff --stat -- <target-files>
git add -- <target-files>
git diff --cached --stat
git status --short
git commit -m "provided message or allowed unambiguous update: compact task summary"
git status --short
```

Stage exact target files only. If changed files or cached files differ from the approved target
files, stop before commit.

`patch+commit` never implies push, pull, merge, rebase, tag, branch deletion, or any remote
operation.

`patch only` and an explicit prohibition on staging or committing have the same effect: do not stage or commit.

---

## Status-file sync workflow

Historical status only. Future current status requires fresh task-bound
evidence; Runtime-delivered Continuity is presently unavailable in v4.

---

## .gitignore policy

Historical ignore-pattern examples (v4 already has an active local `.gitignore`):

```text
.DS_Store
*.tmp
*.bak
*.zip
.env
.env.*
*.key
*.pem
id_rsa
id_ed25519
node_modules/
.venv/
__pycache__/
.obsidian/workspace.json
.obsidian/workspace-mobile.json
```

These are historical suggestions, **not** the verified v4 ignore policy.
Before adopting a v4 ignore policy, compare against the actual file types,
secret risks, and intended tracked sources. Do not copy the legacy list
blindly or assume that a pattern prevents secret disclosure.

---

## Raw source Git policy

Git workflow does not own a live raw-source inventory. In a future active
v4 project, raw-source reality must be verified from actual files in
`06_RAW_SOURCES/`, source cards, and task-scoped project/source context.
An empty or not-yet-populated v4 directory is not evidence of imported sources.

Working policy:

```text
Track small approved raw sources locally when they are intentionally present.
Reconsider storage if raw sources become large, private, or operationally sensitive.
```

Possible later options:

```text
external backup
encrypted cloud backup
Git LFS
raw-source archive outside Git
```

Do not decide remote backup policy casually.

---

## Obsidian policy


Working policy:

```text
Keep useful Obsidian settings.
Ignore noisy machine-specific workspace state if needed.
Do not treat Obsidian links as evidence.
```

Important:

```text
.obsidian is navigation/config, not source of truth.
```

---

## SafeAutonomy agent + Git rule

SafeAutonomy agent must not be used as an uncontrolled writer.

General SafeAutonomy authority and task routing live in:

```text
../AGENTS.md
AGENT_OPERATING_RULES.md
APPROVAL_SCOPE_AND_RECEIPT.md
```

`AGENT_OPERATING_RULES.md` is the general SafeAutonomy agent router.
Approval, exact scope, Human Execution Confirmation, verification, and commit permission live in
`APPROVAL_SCOPE_AND_RECEIPT.md`.

Git-specific write safety:

```text
git status must contain only the exact approved task delta
AGENT_OPERATING_RULES.md must be followed
changed files must be reviewed
stage exact paths only
do not use broad git add
do not push unless separately approved
```

After any SafeAutonomy agent write:

```text
git status --short
git diff --stat
git diff --check
targeted git diff for changed files when useful for review
human review
then commit only if accepted
```

---

## Recovery rules

If a file was changed badly, inspect first:

```bash
git diff path/to/file.md
```

Restore only after human confirmation:

```bash
git restore path/to/file.md
```

Do not restore blindly.

Do not delete files as a shortcut.

---

## Secrets and restricted operations

Do not commit:

```text
.env files
API keys
tokens
SSH keys
passwords
private server configs
production credentials
```

Do not modify without explicit confirmation:

```text
server configs
DNS settings
Caddy / NaiveProxy / Xray configs
production services
sudo commands
permission changes
deploy scripts
```

If secrets accidentally appear in Git:

```text
stop
do not push
rotate exposed secrets if needed
clean history later with care
```

---

## Remote repository policy

Do not create a remote repository yet.

Questions for later:

```text
local-only Git?
private GitHub repo?
external disk backup?
encrypted cloud backup?
raw-source backup policy?
```

Reference for maintaining the existing local v4 Git setup:

```text
Prefer local-only Git initially, if separately authorized and initialized.
Add remote only after privacy and raw-source policy are clear.
```

---

## External backup policy

Git is not enough.

Detailed backup and recovery policy lives in:

```text
BACKUP_AND_RECOVERY.md
```

Do not rely only on:

```text
Git
Obsidian
ChatGPT
Downloads
```

---

## Do not do yet

Do not yet:

```text
push to GitHub
make public repo
run unscoped SafeAutonomy agent writes
track secrets
automate commits
mass rewrite history
install Git LFS unless needed
```

---

## Short formula

```text
Git protects changes.
Backups protect the workspace.
Diff protects understanding.
Human confirmation protects authority.
SafeAutonomy agent writes only inside exact approved scope.
```


