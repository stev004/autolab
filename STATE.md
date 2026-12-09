# AutoLab — state

Updated: 2026-12-09

## Stage
- Done: V0 (simulated assay loop), Stage 2 / v0.5 (human-in-the-loop, sensors, hardening), Stage 6 (biological culture, simulation and contract tests), culture contract v2.
- Stage 7 (research agents): first slice done. Stage 8: first slice (parallel reactor batches) done. Not started: Stages 3, 4, 5.
- `main` includes the plate-screen contract additions (code `3e6d3f0`; pushed to GitHub `stev004/autolab` 2026-12-09; GitHub CI result not yet checked). 424 tests pass locally (1 skipped: wheel test, which passes when run against a built wheel).

## Current
- Culture campaigns (`autolab culture create/run/report/reconcile/flag-contamination`):
  - biological replicates and time-series OD;
  - contamination screens;
  - run journal with resume across restarts;
  - v2 named controlled variables (`temperature`, `light_intensity`, `ph` held via CO2), with default resource metrics `energy_kwh` and `co2_g` (controllers can declare more, below).
  See `docs/culture.md`.
- Research agents (`autolab agent digest/interpret/draft/review`): a rule-based agent, plus Claude Code as an untrusted proposer via `.claude/skills/autolab-research-agent`. No model API calls, deliberately (cost). See `docs/agents.md`.
- Explicit grid designs: `optimization.grid_levels: {param: [values]}` (`780937b`), valid only with `strategy: grid`. Checked at load (every parameter, in range, on the resolution step, no repeats, ≤ `maximum_grid_size`, budget ≤ grid size). Order is lexicographic over sorted names. See `docs/culture.md` → Optimiser settings.
- Parallel reactor batches (`16636dc`; [ADR 0005](docs/adr/0005-parallel-reactor-batches.md)):
  - `optimization.batch_size: k` asks k conditions per round; each runs concurrently on its own reactor group (`reactor_ids` split evenly in order);
  - results are told before the next round; an execution failure pauses only after the round ends;
  - per-experiment journal and resume, with Optuna replay by round (TPE `constant_liar` for k > 1);
  - `culture report` → `batching` gives round, slot and group per experiment and the actual random start-up (9 at k = 3, startup 8). See `docs/culture.md` → Parallel reactor batches.
- Safety hardening from the 2026-11-16 audit (`e0bb8d9`…`176cebc`):
  - a fault-isolated, bounded safe-state sweep with controller timeouts;
  - a single-writer lock per culture campaign;
  - SQLite `synchronous=FULL`, so the pre-send setpoint record survives power loss;
  - monotonic `WallClock` elapsed time;
  - Optuna sampler seeds hashed from (seed, index), so adjacent seeds are independent.
- Plate-screen support for algae-sim (`e4ba8c5`, `3e6d3f0`; on `main`):
  - controller-declared resource metrics: the manifest's optional `resource_metrics` maps any consumption counter to a metric and unit (e.g. `nitrate` -> `nitrate_mg`, milligram), which campaigns can minimise or cap; `culture run` refuses, before any experiment, a metric the live controller does not produce;
  - adapter layout in evidence: optional `metadata` on the setpoint acknowledgement (e.g. plate and well), kept in the journal and run record;
  - optional t = 0 inoculation reading (`culture_design.inoculation_reading`), with an optional `inoculum_in_range` QC check (`culture_qc.minimum/maximum_inoculum_od`);
  - every new field is left out of dumps while unused, so existing configs, manifests, plans and receipts keep their hashes (pinned against `main`). See `docs/culture.md`, [ADR 0006](docs/adr/0006-plate-screen-contract-additions.md).
- Thresholds and the simulated biology are illustrative and unvalidated. No real hardware has been driven.

## Next
1. Later stage 7 work: a model-backed agent (local model, or an API if affordable) behind `ResearchAgent`, an MCP server, and literature retrieval.
2. Audit follow-ups, not scheduled (Steven decides; see the 2026-11-16 log entry): resume skips telemetry for late wake-ups, so the energy end point is lost after an outage (`runner.py` `_hold`); a writer lock for assay campaigns; controller timeouts configurable per campaign; the `service.py` god-method refactor; CLI coverage (56 %).

## Blockers
- None.

## Integrations
- **algae-sim** (`~/Documents/algae-sim`, GitHub-pinned dependency):
  - provides the `algae-sim-reactor` controller (`autonomous_lab.culture_controllers` entry point; integrated OD750 probe; `is_simulated=True`);
  - on contract v2 since algae-sim `fe01b0c`; pins AutoLab `176cebc` (checked in algae-sim `pyproject.toml`, 2026-12-08);
  - optimiser benchmark (algae-sim `docs/benchmark.md`, rerun after the seed change): 18 experiments × 3 replicates, 30 paired runs.
    - TPE beat random search by +2.4 % hypervolume (24/30). Counting only cultures above OD 0.8 it is +1.6 %, not significant. No gain in best OD. It clearly beats the grid.
    - Batch arm (stage 8): k = 3 on 9 reactors needs 6 rounds instead of 18, within −1.0 % to +1.6 % of one at a time at equal experiments.
    - Simulator only;
  - per algae-sim's report (2026-11-11; not re-run from AutoLab), `configs/culture-algae-sim.yaml` (20 experiments × 3 reactors; temperature, light, pH; final_od750, energy_kwh, co2_g) runs to completion, and QC failures match its injected faults (control:temperature, growth_plausible, ph_low_trip with control:ph);
  - algae-sim's 96-well medium screen (wells as reactors, nitrate/phosphate cost objectives) needs these additions: algae-sim repins to the current `main`, declares `resource_metrics` in `algae_sim/autolab/_convert.py`, and can return each well's plate position in acknowledgement `metadata` and turn on `inoculation_reading`;
  - agreed v2 device facts: temperature 20–36 °C (heating only) with a 39 °C trip; light 0–500; pH 6.0–9.0 at 0.05 with trips at 5.5 and 9.8; resources energy (kWh) and co2 (g); safe state closes the CO2 valve.

  Decision record: `docs/adr/0004-culture-controlled-variables.md`.
