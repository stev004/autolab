# Biological culture (stage 6)

Status: **stage 6 is complete for simulation and contract testing.** A culture
campaign:

- holds temperature and light on one or more replicate reactors;
- samples optical density on a regular or explicit schedule;
- quality-checks each replicate, including contamination screens;
- learns from the mean of the replicates that pass, with their spread kept as
  uncertainty;
- persists a full evidence trail and survives AutoLab restarting in the middle of a
  multi-day hold.

Only scripted contract fakes have driven it so far; no real bioreactor has. The QC
thresholds, contamination screens and metrics are illustrative and are not
validated biology. Unattended physical culture remains out of scope (see the
roadmap).

```bash
uv run autolab culture create configs/culture-algae-sim.yaml --policy configs/culture-policy.yaml
uv run autolab culture run <campaign-id>            # also resumes an interrupted culture
uv run autolab campaign status <campaign-id>
uv run autolab culture report <campaign-id>
uv run autolab culture reconcile <campaign-id> <experiment-id> --operator NAME --reason TEXT
uv run autolab culture flag-contamination <campaign-id> <experiment-id> --operator NAME --reason TEXT
```

`culture run` needs an installed controller adapter (see
[Commandable device seam](#commandable-device-seam)). The example config expects
`algae-sim-reactor` from the separate algae-sim project.

## Why a separate protocol type

An assay protocol is a short list of liquid-handling commands ending in one plate
read. A culture holds conditions for hours and samples throughout. Adding
"hold for 24 h" to the assay step union would weaken validation for both, so
`autonomous_lab.culture` has its own protocol, plan and receipt. It reuses
`ExperimentProposal`, `QuantityValue`, `ValidationIssue`/`ValidationReport`,
canonical hashing, the read-only sensor contract and the experiment state machine
unchanged.

```mermaid
flowchart TD
    P["ExperimentProposal: optimised variables (e.g. temperature, light_intensity, ph)"] --> C["CultureProtocolCompiler"]
    D["CultureDesign: reactors (replicates), duration, schedule, telemetry interval"] --> C
    C --> PR["CultureProtocol: one hold command + sampling plan per replicate"]
    PR --> V["CultureValidationService: binding, policy, device capability"]
    V -->|rejected| R["REJECTED: nothing sent to the device"]
    V -->|receipt| X["CultureExperimentRunner"]
    X -->|"re-check receipt against live manifest"| CT["CultureEnvironmentController"]
    X --> S["ReadOnlySensor (OD750)"]
    X -.->|"every fact, as it happens"| J["Run journal (action_events)"]
    CT --> E["CultureRunEvidence: per-replicate ack, telemetry, readings, safe state"]
    S --> E
    E --> TS["Time-series reconciliation per replicate"]
    TS --> Q["QC per replicate + replicate rule"]
    Q -->|too few pass| QF["QC_FAILED"]
    Q -->|enough pass| A["Analysis: replicate mean and spread"]
```

## Pieces

| Module | Responsibility |
| --- | --- |
| `models.py` | `CultureDesign`, `CultureReplicate`, `HoldConditionsCommand`, `TimeSeriesMeasurementPlan`, `CultureProtocol`, trusted `CulturePolicy`, `CultureControllerCapabilities`, the `ExecutableCultureProtocol` receipt, and `CultureQCConfig` |
| `compiler.py` | Deterministic proposal + design → protocol, with one hold command and sampling plan per replicate reactor |
| `validation.py` | The only issuer of culture receipts. It recompiles the protocol and compares, rather than trusting the submitted copy |
| `controller.py` | The setpoint-accepting device contract, its evidence models, `ControllerError`, `IntegratedCultureSensor`, and the `autonomous_lab.culture_controllers` registry |
| `clock.py` | `WallClock` for hardware (it really waits) and `SteppedClock` for simulation and tests |
| `timeseries.py` | Matches readings to plan entries: matched, out of window, missing, or unexpected |
| `qc.py` | Per-replicate run-integrity checks and the experiment-level replicate rule |
| `analysis.py` | Per-replicate final OD750 and energy, then the mean, standard deviation and standard error over passing replicates |
| `runner.py` | Runs one experiment on all its reactors and writes the journal. `resume` continues an interrupted one |
| `campaigns/culture_config.py` | The `experiment_type: culture` campaign document |
| `campaigns/culture_service.py` | `CultureCampaignService`: ask → run → persist → tell, plus recovery, `reconcile` and `flag_contamination` |
| `campaigns/lifecycle.py` | `CampaignLedger`, shared with assay campaigns |

## Biological replicates

`culture_design.reactor_ids` lists one reactor per biological replicate. Every
replicate gets the same conditions at the same time and has its own setpoint
command, telemetry, readings and safe state.

- **QC per replicate**: a heater fault on one reactor fails only that replicate.
- **Replicate rule**: the experiment passes if at least
  `minimum_passing_replicates` replicates pass (default: all of them).
- **Analysis**: each metric is the mean over passing replicates. The standard
  deviation, standard error and n are stored with the metric, and the standard
  error goes to the optimiser as measurement uncertainty. Failed replicates are
  excluded, never averaged in.
- **Starting the hold**: setpoints are applied reactor by reactor. If any reactor
  refuses, the experiment fails and every reactor that received a setpoint is put
  in safe state, so replicates never start out of step.
- A protection trip on one reactor stops and safe-states that reactor only. The
  others continue.

Replicates here are *parallel reactors at the same conditions*. To run
*different* conditions in parallel, see [Parallel reactor batches](#parallel-reactor-batches).

## Sampling schedules

Give exactly one of `sampling_interval` (a reading every interval plus one at the
end) or `sample_offsets` (an explicit list, for example denser during early growth).
Tolerance windows must be less than half the smallest gap between readings, so one
reading can never satisfy two plan entries. The final reading must coincide with
the end of the hold. Telemetry is polled every `telemetry_interval` and at both
ends of the hold.

**Inoculation reading (optional).** `culture_design.inoculation_reading: true` adds
a reading at the hold start (t = 0, plan entry `od-000`; scheduled readings are
numbered from `od-001`). Every replicate's setpoints are applied first, so for a
plate the robot builds its wells before the reading. The reading has the usual
± `sample_tolerance` window and counts towards `readings_complete` and the growth
checks. The policy's `minimum_sampling_interval` still applies to the first
scheduled reading, measured from the start. To check the inoculum density, set
`culture_qc.minimum_inoculum_od` and/or `maximum_inoculum_od`; this needs
`inoculation_reading` and adds the `inoculum_in_range` QC check. The flag and the
limits are left out of the serialised design and QC config while unset, so
campaigns that don't use them keep their config hash, protocol and plan IDs.

## Controlled variables (contract v2)

The environment is a set of **named controlled variables**. The device declares them
in its manifest (`controlled_variables`), each with a unit, a range (with optional
resolution) and `tracked`, meaning the device reports a measured value. It also
declares `protection_limits`, the trip points it enforces locally, and `resources`,
the cumulative consumption counters it reports (for example `energy`, `co2`).
**The manifest is the source of truth for what a device can do**, and the
installation policy (`setpoint_limits`) bounds what AutoLab allows. The effective
range for each variable is policy ∩ device.

| Known variable | Unit | Notes |
| --- | --- | --- |
| `temperature` | `degree_Celsius` | intervals in `delta_degree_Celsius` |
| `light_intensity` | `micromole / meter ** 2 / second` | |
| `ph` | `dimensionless` | held by the device through CO2 dosing |

Other variable names work if a device declares them; these three just get a unit
check up front.

- **Campaign parameters *are* variable names.** Variables not being optimised are
  held constant with `culture_design.fixed_setpoints`, for example `{ph: 7.5}`.
- **Exact key set.** Optimised plus fixed variables must equal the device's
  controlled variables exactly. The device rejects unknown and missing variables,
  since it has nothing to hold a missing one at.
- **Fail fast.** When a culture campaign starts, every search range and fixed
  setpoint must lie inside both the policy and the device range. A heater-only
  device that cannot go below 20 °C refuses a campaign searching 18–34 °C before it
  runs any experiment, instead of rejecting proposals one by one.
- **Resources become metrics.** By default `energy` becomes `energy_kwh` and `co2`
  becomes `co2_g`. A controller can declare more, or override these, in its
  manifest's `resource_metrics` (see below). All are device-attested use over the
  hold, and objectives minimise them.

### Controller-declared resource metrics

A device whose consumption counters are not energy or CO2, for example a liquid
handler dosing nutrients into a plate, says what each counter becomes:

```python
CultureControllerCapabilities(
    ...,
    resources=frozenset({"energy", "nitrate", "phosphate"}),
    resource_metrics={
        "nitrate": {"metric": "nitrate_mg", "unit": "milligram"},
        "phosphate": {"metric": "phosphate_mg", "unit": "milligram"},
    },
)
```

- **Mapping.** A `resource_metrics` entry wins. Otherwise `energy` and `co2` get
  their defaults (`RESOURCE_METRICS`). Any other counter is recorded in telemetry
  but produces no metric, as before.
- **Manifest rules.** Every `resource_metrics` key must also be in `resources`.
  Metric names are lower-case identifiers. No resource may produce `final_od750`,
  and no two resources may produce the same metric. A name that is already a known
  metric (for example `energy_kwh`) must use that metric's unit. The unit must be a
  valid unit. Telemetry may report the counter in any unit of the same dimension
  (grams for a milligram metric, say); analysis converts it.
- **Compatibility.** `resource_metrics` is optional and is left out of the
  serialised manifest when empty. A manifest that does not use it hashes exactly as
  before, so existing receipts, evidence and resumed runs are unaffected.
- **Campaign config.** An objective, performance constraint or success criterion
  may name a device metric. At load it must be a valid name, minimised (objective)
  or capped with `lte` (constraint), in any valid unit. Assay metrics such as
  `cost_per_test` are refused, because a culture does not produce them.
- **Checked against the device.** When the campaign runs, before any experiment,
  every metric it names must be one the live controller produces (`final_od750` plus
  its mapped resources), in the same unit. Otherwise the run is refused with, for
  example: `metric 'nitrate_mg' is not produced by controller 'ctrl-1' (it produces
  ['energy_kwh', 'final_od750']; declare a resource metric in the controller's
  resource_metrics to add one)`. This also catches a standard metric the device
  lacks, such as `co2_g` on a device without a `co2` counter. Before this check,
  such a campaign failed only after its first experiment.

pH is **not** an independent knob. In a photobioreactor the device doses CO2 to hold
a pH setpoint: CO2 can only lower pH, and photosynthetic carbon uptake raises it. So
pH is a controlled variable and CO2 used is a measured consumption.

## Validation rules

- **Binding**: the compiler is trusted, and the protocol hash, experiment, proposal
  hash and design hash all match. Every replicate's hold command, every sampling
  plan, the telemetry interval and the replicate rule must equal a fresh
  compilation.
- **Policy**: every setpoint is a variable the policy allows (`setpoint_limits`), and
  within its range and resolution. Duration, sample count, sample spacing and the
  replicate count (`maximum_replicates`) are bounded. The final reading falls at the
  end of the hold.
- **Device capability**:
  - every reactor exists on the controller;
  - the setpoints name exactly the device's controlled variables;
  - each setpoint is within its declared range and resolution, and the duration is
    within the device's maximum;
  - each setpoint stays at least `minimum_protection_margins[name]` inside that
    variable's protection limits, for example 2 °C below a 39 °C over-temperature
    trip and 0.3 inside pH trips at 5.5 and 9.8.

The receipt binds the protocol, policy and capability hashes. Before sending
anything, the runner fetches the manifest again and refuses with `receipt_stale` if
it changed.

## Commandable device seam

`CultureEnvironmentController` is the first AutoLab plug-in that can change the
physical world, so it has more obligations than `ReadOnlySensor`:

- `apply_setpoints` returns a `SetpointAcknowledgement` carrying the **applied**
  values. QC fails the replicate if they differ from the requested values.
  - It may also carry `metadata`: adapter-supplied facts about where this
    replicate was set up, such as `{"plate_id": "P3", "well": "B7"}` for a
    randomised plate map. These are JSON scalars with non-blank keys. AutoLab does
    not act on them, but keeps them with the replicate in the journal and the run
    record (`ReplicateEvidence.layout`). Left out when empty, so existing
    acknowledgements keep their hash.
- The adapter re-checks its own limits even after upstream validation passed.
- `read_telemetry` reports only what the device can attest to:
  - `applied` setpoints;
  - `measured` values for tracked variables (`None` when a probe drops out);
  - cumulative `consumption` per resource;
  - protection trips, plus fault codes naming the limit, such as
    `over_temperature_trip`, `ph_low_trip` or `ph_high_trip`.

  It should also report
  `active_command_id`, the command it is holding; without it AutoLab cannot resume
  a hold after a restart and can only end it safely.
- `enter_safe_state` is requested for every reactor that may have received a
  setpoint, on every exit path the AutoLab process lives through (the hold ends,
  a refusal, an error, Ctrl-C), except a deliberate detach (below). If safe state
  is not confirmed, the run fails as `ambiguous_device_state`.
  - The sweep is fault-isolated: any fault on one reactor (an exception of any
    type, a timeout, a journal write failure) never stops the others being asked.
    A journal failure is re-raised once every reactor has been asked.
  - Every controller call is bounded: 60 s for manifest, setpoint and telemetry
    calls, and 30 s per safe-state request. A hung call is abandoned, not awaited.
    A setpoint timeout is ambiguous, and a telemetry timeout is a gap.
  - A second Ctrl-C during the sweep does not cut it short.
  - What no software can cover: if the process is killed or the host loses power,
    no sweep runs. The device's own local protection holds the line, and the
    next `culture run` finds the journalled command and requests safe state
    before anything else (see recovery below).
- A `ControllerError` with `ambiguous=True` (the device may have acted) is never
  retried. Read-only telemetry failures are recorded as gaps.
- Local protection, such as an over-temperature trip, belongs to the device and must
  work with AutoLab disconnected.

Adapters are installed packages exposing a factory in the
`autonomous_lab.culture_controllers` entry-point group. The factory receives
`controller_id`, `settings` and the run's `clock`: simulated adapters advance their
world from the clock, and hardware adapters ignore it. A controller with a built-in
OD probe implements `IntegratedCultureSensor.culture_sensor()`, and the campaign
then omits `execution.sensor`.

`execution.clock: simulated` skips real waiting. The campaign refuses it unless the
controller's manifest declares `is_simulated`. With real hardware it would sample a
culture minutes after it started and record that as 24 hours.

## Long-running state: journal, resume and reconcile

Multi-day cultures must survive AutoLab stopping.

1. **Journal.** Before the first setpoint, the dispatch header is written to
   `execution_runs`. It holds the receipt, every planned command, the sensor
   snapshot and the validation report. From then on every setpoint command (written
   *before* it is sent), acknowledgement, hold start, telemetry sample, reading,
   safe-state result and run event is committed to `action_events` as it happens.
2. **Interrupt policy.** `execution.on_interrupt` decides what a cancelled run
   (Ctrl-C, shutdown) does:
   - `safe_state` (the default) ends the hold;
   - `keep_holding` *detaches*: the device keeps holding under its own local control
     and protection.

   Any other exception always requests safe state.
3. **Recovery on the next `culture run`.** The service rebuilds the run from the
   journal and does one of the following:
   - **No setpoint was journalled**: nothing reached a device. The experiment fails
     as `interrupted_before_dispatch`, and the campaign continues.
   - **A setpoint was sent but the hold never started**: this is ambiguous. Every
     reactor that may have received one is safe-stated, and the run fails.
   - **The hold was running**: each reactor must report `active_command_id` equal
     to its acknowledged command with no trip.
     - Confirmed reactors continue the schedule. A reading whose tolerance window
       is still open is taken late and counts; one whose window closed during the
       outage is recorded as missing. QC then judges completeness and telemetry
       coverage, counting the outage as a gap.
     - A reactor that cannot confirm is marked `hold_interrupted`, safe-stated, and
       fails the `hold_continuous` check.
   - **The hold had already ended safely** (for example after a crash): the run is
     concluded from the journal without an operator.
   - **The controller cannot be reached**: the campaign pauses with
     `CultureResumeError`. An operator checks the reactor and runs
     `autolab culture reconcile`. That marks the experiment ABORTED (never learned
     from), records who did it and why, and lets the campaign continue.

   After a restart the sensor may report a different calibration. Each reading is
   checked against the calibration its own evidence names, from any recorded sensor
   session.

## Contamination handling

Three automatic screens run per replicate, plus a manual flag for contamination
found later. None of them proves contamination on its own; they make suspicious
runs visible and keep them out of learning.

| Check | Fails when |
| --- | --- |
| `no_contamination_indicator` | the device reports a code in `contamination_fault_codes`, or a reading's metadata says `contamination_suspected` |
| `growth_plausible` | OD drops by more than `maximum_od_drop` between consecutive readings (lysis, grazing, fouling), or the apparent specific growth rate exceeds `maximum_specific_growth_rate_per_hour`. Either limit can be set to `null` to disable it |
| `autolab culture flag-contamination` | an operator later finds contamination (microscopy, plating). This is an append-only audit event. The report lists the flag and drops the run from the Pareto front |

A post-hoc flag does **not** retrain the optimiser: it has already learned from
that observation, and the report says so. Retracting observations from optimisers
is left for a later stage.

## Culture QC (per replicate)

| Check | Fails when |
| --- | --- |
| `setpoint_acknowledged` | the device did not accept the setpoints, or applied different values |
| `hold_continuous` | the device could not confirm it kept holding across a restart |
| `no_protection_trip` | any telemetry sample reports a trip |
| `telemetry_coverage:<variable>` | for each tracked variable, too few samples after that variable's warm-up (against the *expected* count) have a measured value |
| `control:<variable>` | for each tracked variable, the mean absolute deviation from its setpoint after its warm-up (`tracking_warmups`) exceeds `tracking_tolerances` (defaults: temperature 1 °C, pH 0.2). A tracked variable with no tolerance configured fails rather than passing unchecked |
| `readings_complete` | too many plan entries are missing or out of window, or the final reading is missing |
| `no_unexpected_readings` | a reading is a duplicate or matches no plan entry |
| `no_sensor_saturation` | a reading is flagged saturated or sits at the sensor range limit |
| `calibration_valid` | a reading's calibration is unknown, not valid at that time, or mismatched |
| `no_contamination_indicator`, `growth_plausible` | see [Contamination handling](#contamination-handling) |
| `inoculum_in_range` | only with `minimum_inoculum_od`/`maximum_inoculum_od` set: the t = 0 reading is missing, out of window, or outside the range |

A QC failure is terminal and is not learned as a scientific observation, just as
on the assay path.

## Evidence and storage

| Evidence | Where it is stored |
| --- | --- |
| Proposal, protocol, validation report (with the policy and the controller manifest) | `proposals`, `protocols`, `validation_reports` |
| Dispatch header and the run journal | `execution_runs`, `action_events` |
| Each OD reading, with reactor, replicate, sensor, calibration hash and plan entry | `measurements` |
| Culture QC per replicate | `qc_runs` |
| `final_od750` and each resource metric, e.g. `energy_kwh` (mean, with SD, SE, n and per-replicate values) | `derived_metrics`, `experiment_results` |
| Optimiser observation (outbox) | `optimizer_observations` |
| Operator reconciliations and contamination flags | `audit_events` |
| The complete run record (all series, reconciliations, transitions, each replicate's acknowledgement with any adapter layout `metadata`) | a content-addressed JSON artifact, registered in `artifacts` with its SHA-256 |

QC, metrics, the result, later transitions and the optimiser outbox row commit in
**one** transaction.

Dispositions:

- **Rejected**: the optimiser is told, and the campaign continues.
- **QC failed**: the run is excluded from learning, and the campaign continues.
- **Execution failed** (device refusal, stale receipt, sensor not ready, ambiguous
  state): the evidence is persisted and the **campaign pauses**.
- **Aborted** (operator reconcile): excluded, and the campaign can continue.

`autolab campaign run/report` refuse culture campaigns, and `autolab culture ...`
refuses assay campaigns. `autolab campaign status` works for both.

## Deliberately outside stage 6

- Unattended physical culture, and validated thresholds for any real organism or
  device.
- Multi-campaign reactor scheduling: stage 8. Batch proposals within one campaign
  are its first slice; see [Parallel reactor batches](#parallel-reactor-batches).
- Optimiser retraction of observations later flagged as contaminated.
- Inoculum tracking beyond the optional t = 0 reading and its range check,
  growth-rate model fitting, and time-series storage beyond
  per-experiment evidence (a separate data-pipeline project is planned).
- A real (non-simulated) bioreactor adapter.

## Optimiser settings

Culture campaigns use the shared `optimization` block (`random`, `grid`, `bayesian`).

- **Explicit grid.** `optimization.grid_levels: {param: [values]}` lists the levels
  per parameter, in that parameter's own unit. It is valid only with
  `strategy: grid`. The grid is the product of the levels, visited in lexicographic
  order of sorted parameter names (the last name varies fastest), with levels in
  the order listed. At load, every search parameter needs levels, and each level
  must lie inside its parameter's range and on its resolution step. Repeats are
  refused, the product counts against `maximum_grid_size`, and `max_experiments`
  cannot exceed it. The run-time policy ∩ device range check then covers every
  level. Without `grid_levels`, the grid is every resolution step, which is usually
  far over `maximum_grid_size`.
- **Seeds.** `bayesian` builds a fresh Optuna sampler per trial, seeded with a
  SHA-256 hash of `(campaign seed, suggestion index)` (scheme `sha256-v1`, since
  `176cebc`), so a resume is exact and adjacent campaign seeds are independent.
  The earlier scheme, `seed + index`, made seed *s + 1* replay seed *s*'s start-up
  design shifted by one trial. A campaign checkpointed before the change keeps
  that scheme when resumed (`sampler_seed_scheme` in the checkpoint). `random`
  hashes the seed, strategy and index. `grid` ignores the seed.
- **Sampler.** `bayesian` uses Optuna's GP sampler only when PyTorch can be
  imported, and constrained multivariate TPE otherwise. Pass `prefer_gp=False` to
  pin TPE across environments.
- **What the optimiser sees.** The replicate mean of each metric over
  QC-passing replicates. A campaign seed does not reach the controller; a
  simulator's own noise seed belongs in `execution.controller.settings`.

## Parallel reactor batches

Stage 8's first slice. Decision record: [ADR 0005](adr/0005-parallel-reactor-batches.md).

```yaml
optimization: {strategy: bayesian, startup_experiments: 8, batch_size: 3}
culture_design: {reactor_ids: [r1, r2, r3, r4, r5, r6, r7, r8, r9], minimum_passing_replicates: 2}
```

- **Groups.** `reactor_ids` is split in order into `batch_size` equal groups, so
  [r1–r3], [r4–r6], [r7–r9]. Slot *j* of every round runs on group *j*. The reactor
  count must divide evenly, and `minimum_passing_replicates` applies per group.
  `batch_size: 1` (the default) is the sequential loop, unchanged, and is left out
  of the document hash. Assay campaigns refuse `batch_size > 1`.
- **A round.** Ask `batch_size` proposals (the last round may be smaller to fit
  `max_experiments`) and persist them in one transaction. Then run them
  concurrently and persist and tell each result as it finishes. The next round
  is not asked until every result is told.
- **Round and slot of an experiment.** `round = experiments.ordinal // batch_size`
  and `slot = ordinal % batch_size`. `culture report` lists them per experiment
  under `batching.experiments`, with the reactor group and whether the proposal
  was random start-up.
- **Failures stay in their group.** A rejected or QC-failed experiment is excluded,
  and the campaign continues. An execution failure pauses the campaign, but only
  after the rest of the round has finished and been told.
- **Shared rig.** AutoLab serialises controller and sensor calls with a lock and
  keeps one sensor session open per round, so adapters need not tolerate
  concurrent calls. The one exception is safe state: a safe-state request waits
  at most 5 s for the lock, then goes around it, so a hung call cannot block
  every group's sweep. Under `clock: simulated`, time advances only once every
  running group is waiting.
- **Optimiser.**
  - TPE uses `constant_liar` for batches only, which works with several
    objectives and constraints in Optuna 4.9. GP conditions on running trials
    natively. Random and grid are unaffected.
  - The per-trial sampler seed is a SHA-256 hash of `(seed, ordinal)`. It used to
    be `seed + ordinal`, which made campaign seed *s + 1* replay seed *s*'s
    start-up design shifted by one trial. Campaigns checkpointed before the change
    keep the old scheme when resumed (`sampler_seed_scheme` in the checkpoint).
  - Random start-up runs until `startup_experiments` trials are *complete* when a
    round is asked, so it extends to a round boundary. With startup 8 and k = 3,
    9 proposals are random.
  - `culture report` gives `batching.planned_random_startup` (if every experiment
    is observed) and `batching.random_startup` (actual; failures extend it, as in
    sequential runs).
  - The first `startup_experiments` proposals equal a sequential run's with the
    same seed.
- **Resume.** Only the final round can have interrupted experiments. Each recovers
  as in a sequential campaign (no journal → failed; journal → resume, with the
  device confirming its hold), concurrently. The optimiser replay re-asks each
  round before telling it, so later proposals match an uninterrupted run.

## Reference adapter: algae-sim

The separate `algae-sim` project provides the `algae-sim-reactor` controller: a
simulated photobioreactor bank with an integrated OD750 probe, `is_simulated=True`,
and the simulation advanced from the run's clock. It is what
`configs/culture-algae-sim.yaml` targets. It follows contract v2 (since algae-sim `fe01b0c`); see `STATE.md` (Integrations) for its current pin and
[ADR 0004](adr/0004-culture-controlled-variables.md) for the agreed device facts. Its
biology is illustrative and unvalidated.
