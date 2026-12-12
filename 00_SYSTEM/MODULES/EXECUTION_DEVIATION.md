# EXECUTION_DEVIATION.md

```yaml
workspace: SafeAutonomy-v4
status: conditional_detail
type: subordinate_owner_module
canonical_owner: 00_SYSTEM/AGENT_OPERATING_RULES.md
execution_authority_effect: none
```

This module is governed by the AGENT owner. It is available only as a
bounded canonical detail for an actual deviation, loop or operational
review. It does not authorize writes, HEC or execution.

## Execution deviation and loop detection

Unjustified execution deviation must not be silently continued.

Treat an action as a deviation signal when it materially diverges from the
current goal, prompt, exact scope, authority, expected effect path, or
demonstrable progress. Consequential deviation stops or fails closed under the
applicable authority rules; non-consequential deviation is surfaced and returns
to the valid bounded path.

Deviation detection has `authority_effect: none`. Persistence follows
`MEMORY_RULES.md`.

Loop candidate:

```text
materially same action
+ materially same evidence
+ materially same relevant state
+ no new information
+ no justified method change
= loop candidate
```

Changed evidence, state, or a justified method change makes a retry materially
different. On a loop candidate, do not repeat silently: use one bounded
justified alternative or stop/clarify.

Discussion/review is not repo audit. Do not propose new files, layers,
automation, Runtime mechanisms, broad cleanup, or implementation without a
concrete gap.

Before recommending more review, ask whether it would add material uncertainty
resolution, evidence, design clarity, or operational readiness. Otherwise
surface meta-loop risk and recommend the next applied milestone or stop point.

Before the first operational action, or when action shape materially changes,
give one compact engineering recommendation covering necessity, safety, exact
scope, redundancy, read-only-first opportunities, and authority risk. Do not
repeat it during an unchanged approved sequence.

Clarification is for material missing context. Human Execution Confirmation is the
commitment-time confirmation required by applicable risk rules.
