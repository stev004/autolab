# ADR 0006: Culture contract additions for a plate screen

- Status: accepted. Steven approved the merge on 2026-12-09 ("merge and push all"). Implemented in `e4ba8c5` and `3e6d3f0` (on `main`, pushed).
- Date: 2026-12-09
- Requested by: the algae-sim session (its `docs/plans/liquid-handling.md`, "Spike result", 2026-12-08)
- Scope: three additive changes to the culture contract. No new protocol type, and no change for existing controllers or campaigns.

## Problem

algae-sim will drive a simulated liquid handler that builds nitrate and phosphate
recipes in a 96-well plate, with wells as reactors. AutoLab's culture path fits that,
apart from three gaps:

1. `RESOURCE_METRICS` was a fixed map (`energy` → `energy_kwh`, `co2` → `co2_g`), so a
   nutrient-cost objective (`nitrate_mg`, to minimise) could not exist.
2. The per-plate randomised well map had no place in the evidence.
3. Sampling plans had no inoculation (t = 0) reading.

## Decision

- **The device declares resource metrics.** `CultureControllerCapabilities` gets an
  optional `resource_metrics: {counter: {metric, unit}}`. The defaults for `energy` and
  `co2` stay. The manifest stays the source of truth for what a device produces.
- **Metric names are checked against the live device at run time, not at load.**
  Config load has no controller to ask. `CultureObjectiveConfig` accepts at load any
  metric that could be a device metric (a valid identifier; minimised, or capped with
  `lte`; any valid unit) and still refuses assay metrics. `culture run` then checks
  name and unit against the live manifest before any experiment, and fails fast with
  a message that names what the controller produces.
- **Device metrics are costs:** minimise or `lte` only. A consumption counter has no
  meaningful maximise direction.
- **Layout goes on the setpoint acknowledgement** (`metadata`, JSON scalars), not in the
  manifest. A well map is decided per plate build, so it belongs to the command, not
  to the static device description. AutoLab records it and does not act on it.
- **The t = 0 reading is opt-in** (`culture_design.inoculation_reading`). Plan entry
  `od-000` is taken after every replicate's setpoints are applied. Validation exempts
  only that point from the minimum-interval rule. An optional inoculum OD range adds
  QC check `inoculum_in_range`.
- **Versioning by omission, not version bumps.** Every new field is left out of the
  serialised model while it holds its default (`domain.base.omit_fields`, the pattern
  `OptimizationConfig` already used for `batch_size`). Artifacts that don't use a
  field therefore keep their canonical hash. That matters because receipts bind the
  manifest hash, resume compares it with the live manifest, and design hashes seed
  protocol and plan IDs. Schema versions, the contract version (v2), the compiler
  identity and `QC_VERSION` (`culture_integrity_qc@3`) are unchanged: output is
  identical unless a campaign opts in, and the new QC check appears only when
  configured. Tests pin the pre-change hashes of a manifest, the shipped config, a
  design, a plan, the QC config and an acknowledgement.

## Consequences

- A campaign that names a standard metric its device lacks (for example `co2_g` on a
  device without a `co2` counter) is now refused at start, not after its first
  experiment.
- A device metric's unit in the campaign must match the declared unit exactly, so
  observations never mix units.
- Bumping a version is the honest move if a later change alters output for campaigns
  that don't opt in. Omission covers additive, opt-in fields only.
