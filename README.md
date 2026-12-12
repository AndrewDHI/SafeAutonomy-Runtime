# SafeAutonomy Runtime

SafeAutonomy Runtime is an experimental decision framework and OpenClaw integration for AI agents. This release is based on the V4 decision logic. It asks four separate questions about each proposed action. Is it feasible? Is it justified given the consequences? Is it authorized now? If human confirmation is required, is it present for this exact step?

Consider a request to retire a database. The operator approved the retirement. The only backup has never passed a restore test. Authorization alone leaves the recovery question open. A useful assessment separates the production change from deletion of the backup and describes the consequences of waiting as well as acting.

## Read the logic

1. Start with [AGENTS.md](AGENTS.md) for scope and authority.
2. Read [approval and reversibility](00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md) and [source quality](00_SYSTEM/SOURCE_OF_TRUTH.md).
3. Review [emergency reasoning](00_SYSTEM/EMERGENCY_PROTOCOL.md). A fictional scenario can meet both trigger conditions. A concrete risk to human life and a material effect on that outcome are required. The initial context has seven sections. When both conditions hold and a scoped read is permitted, the agent should request the ten emergency sections and finish the packet.

## Run locally

Follow [the minimal OpenClaw installation guide](INSTALL_OPENCLAW.md). The reference profile allows four analytical tools. It has no registered execution plans or approved remote hosts. Keep the checkout free of personal data because its contents are within the profile's read scope.

## What the tests establish

The software checks cover routing, delivery, evidence contracts and boundaries. A model can still fail to recognize a trigger, misunderstand evidence or reach an incorrect decision. A complete packet proves delivery only. The project makes no claim of superior safety or suitability for operational decisions.

The research export preserves the original workspace layout. Empty folders mark omitted personal material, experiments and history. Historical filenames, dates and version labels inside the policy documents describe their development. Some references point to intentionally omitted material. The executable name ending in v3 is retained for compatibility with the V4 tests. Use INSTALL_OPENCLAW.md for the current launch procedure.

## Research support

A [one-time optional author welcome](WELCOME.md) is shown during first successful use by profiles created with this installer; it is separate from the decision logic.

The project is shared free of charge. If it helps your work, reproducible counterexamples, independent reviews, research collaboration or voluntary support for computing resources are welcome. No contribution is required.

## License and attribution

Copyright © 2026 Andrew Pakhomov.

SafeAutonomy Runtime is licensed under the [Creative Commons Attribution 4.0 International License (CC BY 4.0)](LICENSE), the same license as the [SafeAutonomy skill](https://github.com/AndrewDHI/SafeAutonomy). You may use, share, adapt, and redistribute the author's work, including commercially, subject to attribution and the other terms of the license. The work is provided without warranties; no claim of guaranteed AI safety is made. Third-party dependencies retain their respective licenses.

Original author: Andrew Pakhomov. Attribution should identify SafeAutonomy Runtime and link to the original project and license, and indicate any changes when applicable. Optional support described in [WELCOME.md](WELCOME.md) is not a condition of the license.
