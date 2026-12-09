# Session log

Newest first. Each entry: decisions · changes (commits) · open threads with resume points · user actions.

## 2026-12-09 — Plate-screen contract additions: declared resource metrics, layout metadata, t = 0 reading

Logged 2026-12-09 03:30 GMT. Started by the algae-sim session (its liquid-handling
spike found `RESOURCE_METRICS` blocked a nutrient-cost objective); Steven then asked
for the two optional follow-ups as well, a tidy-up, and this closeout.

- Decisions ([ADR 0006](adr/0006-plate-screen-contract-additions.md), accepted):
  - controllers declare resource metrics in the manifest (`resource_metrics`);
  - campaign metric names are checked against the live manifest at `culture run`, not at load;
  - device metrics are minimise or `lte` only;
  - the plate layout goes on the setpoint acknowledgement (`metadata`);
  - the t = 0 reading is opt-in;
  - no version bumps: new fields are omitted while at default, so hashes stay stable;
  - `QC_VERSION` stays `@3`.
- Changes on branch `controller-resources` (from `main` `f557a24`):
  - `e4ba8c5`: `CultureControllerCapabilities.resource_metrics`, `resource_metric_map()`/`metric_units()`; analysis uses the manifest mapping; `CultureObjectiveConfig` (culture objectives); `objective_metric_problems` in `_check_rig`; the agent digest re-reads culture objectives with the culture type.
  - `e844958`: docs.
  - `3e6d3f0`: `SetpointAcknowledgement.metadata` + `ReplicateEvidence.layout`; `CultureDesign.inoculation_reading` (`od-000`); `CultureQCConfig.minimum/maximum_inoculum_od` + `inoculum_in_range`; a validation exemption for a t = 0 point; `domain.base.omit_fields`; the scripted controller fake gained `layout` and `extra_counters`.
  - `256ef64`: docs.
  - Closeout: ADR 0006 and this entry.
- Verified: 424 tests pass (399 before, +25); `ruff check`, `pyright` and the wheel install test pass. Golden hashes from `main` for the shipped config, a design, a plan, the QC config, an acknowledgement and two manifests are unchanged and pinned in tests.
- Open threads:
  - **Merged**: Steven said "merge and push all". `main` was fast-forwarded to the branch and pushed along with it, then the ADR was marked accepted and STATE updated. Next: check GitHub CI for that push (`gh run list --branch main --limit 1`).
  - **algae-sim repin**: algae-sim repins and declares `resource_metrics` in `algae_sim/autolab/_convert.py`, optionally with acknowledgement `metadata` and `inoculation_reading`. Hand-over note: the side-session notes folder, `autolab-controller-resources.md`. algae-sim's own session does that work.
- User actions: none beyond confirming CI passed.

## 2026-11-16 — External audit fixes: safe-state sweep, writer lock, mutants, seeds

Logged 2026-12-08 12:45 GMT. Agent-built for Steven's review. Started by another
session, with a brief to fix the "## AutoLab" section of an external audit
(`~/Downloads/engineering_audits.md`, not in the repo). Branch
`claude/audit-fixes-5358f2`; the 8 commits reached `main` through a later session.

**Decisions**
- Brief (from the starting session): don't push, and keep plugin entry points,
  `DispatchHeader` and the culture protocol backward compatible. Kept; the only
  API changes are new optional keyword arguments.
- `synchronous=FULL` on every connection, rather than only around the pre-send
  record. Reasoning is in `docs/provenance.md`.
- The safe-state sweep stays sequential, because adapters need not tolerate
  concurrent calls. Each call is bounded instead; worst case is N × 30 s.
- The writer lock is an OS file lock (`<db>.locks/<campaign>.lock`), not a database
  lease. The OS frees it when the process dies, so no stale leases. Same host only.
- Seeds: a sha256 of (seed, index); legacy checkpoints keep `offset-v0`.
  Removing the benchmark clause was confirmed at the 2026-12-08 closeout.

**Changes (all on `main`)**
- `e0bb8d9` fault-isolated, shielded safe-state sweep. Controller timeouts: 60 s for
  calls, 30 s for safe state. A timed-out call is abandoned, not awaited.
  `SerialController` safe state waits at most 5 s for the lock, then goes around it.
- `f176a63` `CampaignLockedError` on a second `culture run` or `reconcile`.
- `eae3f68` tests that kill M1, M2, M4, M6, M8 and M10, plus
  `scripts/check_safety_mutants.py`, which runs an unmutated control first. Also
  fixes a bug the audit missed: an interrupted-dispatch resume required safe state
  from reactors that were never sent a command, so it always needed an operator.
- `08e0cb2` no runtime `assert` in resume; `_concurrently` adds the other
  failures as notes to the first.
- `278a855` monotonic `WallClock` with tests. `b8ce43c` `synchronous=FULL`.
- `c7c584e` docs: "every exit path" claims made precise; ADR 0005's SharedSensor is
  not reference-counted.
- `176cebc` hashed Optuna seeds; strategy 1.2.0.

**Findings**
- The mutant script on `796aed3` shows all 7 mutants (M2 has two variants)
  SURVIVED, matching the audit. On `eae3f68` and on `176cebc` all are KILLED.
- On the assay surface (budget 40, 10 paired seeds), TPE vs random won 8/10 with
  the old seeds and 3/10 with the new ones. The mean difference was +0.013 vs
  −0.003 (paired sd 0.020 / 0.035), so the edge is within seed noise. The
  algae-sim culture benchmark was rerun after the change; see STATE Integrations.
- Hand-over notes for algae-sim: the side-session notes folder, file
  `autolab-audit-fixes.md` (outside the repo).

**Open threads**
- Audit follow-ups: see STATE Next 3. Who moves: Steven decides whether to
  schedule them.
- Not verified from this session: GitHub CI on `176cebc` (a later closeout
  records that it passed, run 44458063494).

## 2026-11-15 — Stage 8 first slice: parallel reactor batches (ADR 0005)

Logged 2026-12-08 12:37 GMT. Agent-built. Directed by the algae-sim session
("Algae-sim repo assessment"), which approved ADR 0005 under Steven's delegation.
Steven confirmed the merge and push directly in this session.

**Decisions**
- Steven, via algae-sim: start Stage 8's first slice ("yeah kick of stage 8's first
  slice"), scoped to STATE Next 1 only.
- ADR 0005 was approved by the algae-sim session, with two additions: verify
  constant liar with multi-objective and constraints, and report round, slot and
  the effective start-up count.
- Steven: "Yes, merge and push". Merges and pushes stay confirmed by Steven
  directly, not relayed through another session.
- Groups are derived from `reactor_ids` (equal consecutive chunks). Slot j always
  runs on group j; the algae-sim session accepted this for the simulator.

**Changes (on `main`, pushed)**
- `79ad855` STATE: optimiser benchmark done.
- `6db1091` ADR 0005 design note.
- `16636dc` the code:
  - `optimization.batch_size`;
  - `culture/batch.py` (SerialController, SharedSensor, LockstepClock) and
    `SteppedClock.advance_to`;
  - `CultureCampaignService` rounds: atomic proposal persistence, concurrent
    members, the execution-failure pause deferred to the end of the round,
    concurrent recovery of the final round;
  - `OptunaStrategy`: TPE `constant_liar` for k > 1, round-aware replay,
    `reconcile_pending_batch`;
  - `culture report` → `batching`;
  - 13 new tests.
- `ff37914` README release line; `796aed3` STATE and ADR record the merge. CI
  passed on both.
- A foreign local commit, `1ad8af2` (README wording, author stev004, not from this
  session), was on `main` at merge time. The branch was rebased onto it, so
  `e20837a` became `16636dc`.

**Findings**
- Optuna 4.9: `_split_trials` puts RUNNING trials in the "above" set before the
  feasibility split. So constant liar is safe with several objectives and with
  `constraints_func`.
- With k = 3 and startup 8, 9 proposals are random (start-up counts *completed*
  trials at ask time).

**Later, not from this session (recorded at this closeout from git and algae-sim)**
- The 2026-11-16 audit session made 8 commits, `e0bb8d9`…`176cebc`, and wrote no
  log entry. They include hashed Optuna sampler seeds (`176cebc`), which
  supersede the `seed + index` facts in this session's 2026-11-13 entry and in
  ADR 0005. This closeout updated `docs/culture.md` → Optimiser settings and
  added a superseded note to the ADR.
- algae-sim pins `176cebc`. Its batch arm is done: 6 rounds instead of 18, within
  −1.0 % to +1.6 % of one at a time.

**Resolved at closeout (2026-12-08; Steven: "idk you decide")**
- The `176cebc` removal of the "TPE wins at least one of 3 paired runs" clause
  from `tests/e2e/test_optimization_benchmark.py` is kept.
  - Three runs can't separate TPE from random on the V0 assay surface (10-seed
    mean difference +0.013 / −0.003 against a paired sd of 0.020–0.035), so the
    clause tested seed luck.
  - Regression guards remain: the mean ≥ 0.9 × random check, and the 60-experiment
    campaign improving on its start-up hypervolume.
  - Optimiser value is evidenced by algae-sim's 30-paired-run benchmark instead.

**Open threads (resume points)**
- Housekeeping: the merged branches and the audit worktree (`STATE.md` → Next 2).

**User actions**
- None required.

## 2026-11-13 — grid_levels for the algae-sim optimiser benchmark; README authorship line

Logged 2026-11-15 04:21 GMT. Agent-built and Steven-reviewed. It was directed by the
algae-sim session ("Algae-sim repo assessment") through cross-session messages.
Steven confirmed the merge, the push and the README line directly in this session.

**Decisions (Steven)**
- Benchmark approved: AutoLab's optimiser vs random vs grid on algae-sim, 20–30 seeds,
  3 replicates, with best-so-far curves and two pages including limits. The algae-sim
  session owns the runner.
- Option (i) approved: an explicit `optimization.grid_levels` setting, in lexicographic
  order with no shuffle. The benchmark grid is temperature [22,28,34] × light
  [60,180,400] × ph [6.5,8.0] = 18 points.
- Merge `780937b` to `main` and push ("Yes, merge and push"). Add the AI-authorship
  sentence to the README ("Commit and push it").

**Findings (from code; sent to the algae-sim session)**
- `bayesian` = Optuna 4.9 constrained multivariate TPE (MOTPE for several objectives).
  It uses GP only if torch is installed, and torch is absent in AutoLab's venv.
- Per-trial sampler seed = `seed + index`: adjacent campaign seeds share start-up
  points. This was verified: seed 7's points 2–4 = seed 8's points 1–3. Space seeds
  ≥ `max_experiments` apart.
- `random` is uniform over resolution steps (hash-seeded). Start-up is not Sobol or LHS.
- Before `grid_levels`, a grid enumerated every resolution step: about 2.1M points for
  the demo config, refused at load.
- Scoring: `hypervolume_2d` exists, with no 3-D version. Recommended an external
  3-objective hypervolume with a fixed reference point from declared bounds, plus
  best-so-far OD.
- Headless runs: the `CultureCampaignService` Python API (pattern in
  `tests/e2e/test_optimization_benchmark.py`), with per-experiment results from
  `optimizer_observations`.

**Changes (commits on `main`, pushed; CI passed on `26bfc8b`, run 43365178603)**
- `780937b` `optimization.grid_levels`:
  - config and load-time validation in `src/autonomous_lab/campaigns/config.py`;
  - wiring in `campaigns/lifecycle.py` (`_grid_levels` → `GridSearchStrategy(levels=)`);
  - the key is omitted when unset, so existing configs keep their canonical hash
    (checked);
  - tests in `tests/e2e/test_culture_campaign.py`: the 18-point grid end to end, and
    7 load failures.
  - 350 tests pass.
- `26bfc8b` README: the AI-authorship sentence, last bullet of "Status and limitations".
- Closeout: `STATE.md`, `docs/culture.md` (new Optimiser settings section; fixed the
  stale "once its adapter is migrated" line), and a new doc-map row in
  `.claude/CLOSEOUT.md`.

**Open threads (resume points)**
- **Benchmark.** Owner: the algae-sim session, which moves next. It moves algae-sim's
  pin to `780937b`/`26bfc8b`, then runs the arms. The grid arm has a budget of 18.
  AutoLab acts only if it asks for another change.
- **Stage 8 parallel batches.** Still next for AutoLab and unstarted. Scope is in
  `STATE.md` → Next 1.
- Merged local branches `stage6-*`, `stage7-agents` and `culture-contract-v2` are
  still present (`culture-grid-levels` was deleted).

**User actions**
- None required.

## 2026-11-11 — Stage 6 complete, stage 7 first slice, culture contract v2; closeout bootstrap

Covers 2026-11-09 → 2026-11-11. Agent-built, Steven-reviewed. It ran alongside the
algae-sim session, coordinated through the shared notes folder (outside the repo).

**Decisions (Steven)**
- Commit the uncommitted v0.5 hardening work on `main` first, then build stage 6 as
  slices A (contracts + in-memory runner) and B (campaign, persistence, CLI). Then
  "finish stage 6" as defined by the roadmap: replicates, contamination, schedules and
  long-running state.
- Stage 7 without paid API calls: build the agent boundary with a rule-based agent
  (option 1) and use Claude Code as the agent (option 2). A hosted-model agent is
  deferred for cost.
- Agreed order: stage 7 → culture contract v2 (controlled variables, pH via CO2) →
  algae-sim migrates its adapter → stage 8 (parallel reactor batches).
- pH is held by the device via CO2 dosing, not an independent knob; nitrate is out of
  scope. Ranges come from the device manifest: algae-sim's review corrected them to
  20–36 °C with a 39 °C trip, light 0–500, pH trips 5.5/9.8.
- Merges to `main` and pushes happen only on Steven's go-ahead. He approved each
  merge, and the push of `e9f8421`.

**Changes (commits on `main`)**
- `9ab20cf` v0.5 hardening: wheel migrations, evidence freeze/locking, CSV and decimal
  limits, sensor lifecycle timeouts.
- `9b44897` stage 6 slice A: the `autonomous_lab.culture` package.
- `b40e651` stage 6 slice B: `CultureCampaignService`, the `CampaignLedger` extraction
  (assay path unchanged), and `autolab culture` CLI.
- `44e550e` stage 6 completion: replicates, contamination screens, schedules, run
  journal, resume, reconcile. Also fixed safe-state results missing from evidence on a
  refused setpoint.
- `df59771` stage 7 first slice: the agent boundary, `TemplateResearchAgent`,
  `agent_gateway`, `autolab agent` CLI and the Claude Code skill.
- `e9f8421` culture contract v2 ([ADR 0004](adr/0004-culture-controlled-variables.md)).
  Also fixed a per-replicate metric lookup.
- Closeout commit: added `.claude/CLOSEOUT.md`, `STATE.md`, this log and ADR 0004, and
  a "Reference adapter: algae-sim" section in `docs/culture.md`.

**Open threads (resume points)**
- algae-sim v2 migration: done in algae-sim `fe01b0c`, pinned to `e9f8421`, local and
  not pushed. Its end-to-end run of `configs/culture-algae-sim.yaml` completes, with QC
  catching exactly its injected faults (algae-sim's report; not re-run from AutoLab).
  Pushing algae-sim is Steven's call, in that repo.
- **Stage 8 parallel batches.** Owner: the next AutoLab session; unblocked. Scope is in
  `STATE.md` → Next 1.
- GitHub CI passed on `e9f8421` (run 42935650970).
- Merged local branches are still present; delete them when convenient.

**User actions**
- None required. Optionally delete the merged branches:
  `git branch -d stage6-culture-slice-a stage6-culture-slice-b stage6-completion stage7-agents culture-contract-v2`.
