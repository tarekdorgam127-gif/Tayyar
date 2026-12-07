# Tayyar — Step-by-Step Execution Log (`PROGRESS.md`)

**Conda Environment**: `scientific-visualization` (`/home/ae/miniconda3/envs/scientific-visualization`, Python `3.11.15`, `matplotlib 3.11.1`, `pillow 12.3.0`, `pytest 9.1.1`, `/usr/bin/ffmpeg`).
**Working Branch**: `feat/implementation`

---

## Step 1: Spec Verification, Conda Selection & M0 Packaging/Config Baseline — DONE
1. **Locked Internal Design Resolutions (`docs/design_notes.md`)**:
   - Bound `PolicyConfig` to `IntersectionAgent` without breaking the 3-argument signature, and specified tick-0 `GREEN_NS` initialization as if decided at tick `-1` (without counting tick-0 init in `switches_total`).
   - Locked `state_remaining` tick-by-tick countdown invariant (`0..11` `GREEN_NS`, `12..14` `ALL_RED_AFTER_NS`, decision on final `ALL_RED` tick `14`, taking effect on `15`), and `switches_total` counting `GREEN_* -> ALL_RED_*` inside `[warmup_ticks, ticks - 1]`.
   - Specified Knuth exact Poisson sampler (`math.exp(-lam)`) using stdlib `random.Random` only, Dijkstra shortest paths with lexicographic link-id tie-breaking, `feeding_approaches` orientation, `configs/network_single.json` + single-link route handling, `animate` signature, `math.nan` zero-completion `RunSummary` formatting, and `hypothesis.json` + `docs/presentation.md` format.
2. **Created Project Scaffolding & Configuration Files**:
   - `.gitignore`, `pyproject.toml`, `TODO.md`, and `configs/{network_grid2x2,network_single,demand_busy_corridor,experiment_default}.json`.
   - `src/tayyar/{__init__,__main__,config,cli}.py` implementing full JSON schema & cross-reference validation (`ConfigError`) and CLI parser (`run`, `compare`, `animate`).
   - `tests/test_config.py` covering default configs and fatal validation errors.
3. **Verification Results (`PASS`)**:
   - `conda run -n scientific-visualization python -m pip install --no-build-isolation --no-deps -e .` -> `tayyar-0.1.0` installed cleanly.
   - `tayyar --help` and `python -m tayyar.cli --help` both list `run`, `compare`, `animate`.
   - `conda run -n scientific-visualization pytest -q tests/test_config.py` -> `3 passed in 0.02s`.

---

## Step 2: Topology, Seeded Arrivals, Vehicle Lifecycle & Core Recorder Types (M1) — DONE
1. **Network Topology & Shortest-Path Routing (`src/tayyar/network.py`)**:
   - Implemented frozen dataclasses `Approach`, `Link`, `Route`, `Network` and `load_network(path)`.
   - Added sorted `neighbours`, `approaches_of`, and `feeding_approaches` (returning sorted neighbour -> tuple of feeding approach IDs, never link IDs).
   - Added Dijkstra shortest-path precomputation with lexicographic link-ID tuple tie-breaking (`L:W0-I00 -> L:I11-E1` routes east on Corridor A then south via Cross 1) and §20 single-link boundary route support.
2. **Seeded Arrivals, Core Metrics & M1 Vehicle Lifecycle (`arrivals.py`, `metrics.py`, `simulator.py`)**:
   - Built `ArrivalProcess` using Knuth exact Poisson sampling over sorted OD pairs with stdlib `random.Random`.
   - Implemented `CarRecord`, `RunSummary`, `MassBalanceError`, and `MetricsRecorder` (arrival/exit/tick accounting + step-7 mass balance check).
   - Implemented `Car`, `AgentConfig`, `PolicyConfig`, `SimConfig`, `RunResult`, and `Simulator` step `5a`/`5b`/`5c` (minimum 1-tick queue stay, `5a` exemption from `5b` decrement so `travel_ticks=3` completes at `t+3`, service counters).
3. **Verification Results (`PASS`)**:
   - Added `tests/test_network.py`, `tests/test_arrivals.py`, and `tests/test_movement.py`.
   - `conda run -n scientific-visualization pytest -q tests/test_config.py tests/test_network.py tests/test_arrivals.py tests/test_movement.py` -> `12 passed in 0.10s`.

---

## Step 3: Signal State Machine, Message Bus & Control Policies (M2 + M3 Core) — DONE
1. **Message Schema & Delayed Bus (`src/tayyar/messages.py`, `src/tayyar/bus.py`)**:
   - Implemented `Message`, `MessageError`, `to_json`/`from_json` (checks 1–3).
   - Implemented `MessageBus` with tick-delayed FIFO delivery in sorted recipient order.
2. **Policies & Autonomous Agent (`src/tayyar/policies.py`, `src/tayyar/agent.py`)**:
   - Implemented `Observation`, `NeighbourView`, `Decision`, `Policy` protocol, `round_half_up` (`math.floor(x + 0.5)`), `FixedPolicy`, and shared `LocalCooperativePolicy` (`w_eff = 0.0` vs `w_neighbour`).
   - Implemented `IntersectionAgent` 4-state signal machine (`GREEN_NS -> ALL_RED_AFTER_NS -> GREEN_EW -> ALL_RED_AFTER_EW`), `lost_time_s`, `clearance_s`, tick-0 `GREEN_NS` init, `stale_after_ticks` (`<= 5`), and the 9-step ordered message validation pipeline (1–4 fatal `MessageError`, 5–9 non-fatal drops/ignores with rate-limited logging).
3. **Verification Results (`PASS`)**:
   - Added `tests/test_signals.py`, `tests/test_phase_selection.py`, `tests/test_messages.py`, and `tests/test_policies.py`.
   - `conda run -n scientific-visualization pytest -q tests/test_signals.py tests/test_phase_selection.py tests/test_messages.py tests/test_policies.py` -> `16 passed in 0.23s`.

---

## Step 4: Full Metrics Serialization, `run` CLI, `w=0` CSV Equivalence & Determinism (M3 CLI + M4) — DONE
1. **Metrics CSV Serialization & Warm-up Filtering (`src/tayyar/metrics.py`)**:
   - Implemented `[warmup_ticks, ticks - 1]` measurement window filtering, entry-link corridor buckets (`A`, `B`, `cross`), zero-completion `math.nan -> ""` & `0.000000` formatting, and deterministic (`lineterminator="\n"`, `%.6f`) CSV writers: `write_summary`, `write_cars`, `write_queues`, `write_trace`, `write_positions`.
2. **CLI `run` Subcommand & Trace Hooks (`src/tayyar/cli.py`, `src/tayyar/simulator.py`)**:
   - Wired step 7 `state_remaining` and `--trace-vehicles` live vehicle snapshots into `MetricsRecorder`.
   - Implemented `tayyar run` supporting `--experiment`, `--network`, `--demand`, `--policy`, `--seed`, `--out`, `--w-neighbour`, `--ticks`, `--warmup-ticks`, and `--trace-vehicles`.
3. **Verification Results (`PASS`)**:
   - Added `tests/test_metrics.py` and `tests/test_determinism.py`.
   - `conda run -n scientific-visualization pytest -q tests/test_signals.py tests/test_policies.py tests/test_metrics.py tests/test_determinism.py` -> `9 passed in 0.38s`.
   - `tayyar run` `local` vs `cooperative --w-neighbour 0.0` (seed 1) -> `W0_EQUIV_OK` (all 4 CSVs match byte-for-byte after dropping `policy` column).

---

## Step 5: 60-Run Comparison, Statistical Aggregation & Hypothesis Evaluation (M5) — DONE
1. **Shared Statistical Aggregation & Hypothesis Engine (`src/tayyar/metrics.py`)**:
   - Implemented `MetricAggregate`, `load_summary_csv`, `compute_aggregate` (`n=20, t=2.093`), `evaluate_hypotheses` (paired H1 difference CI `mean(d) + 2.093*sd/sqrt(20) < 0`, H2 Corridor B mean ratio `<= 1 + h2_tolerance_pct/100`), `format_aggregate_table`, and `write_hypothesis_json`.
2. **Comparison CLI & Experiment Drivers (`cli.py`, `experiments/{run_comparison,plot_results}.py`)**:
   - Implemented `tayyar compare` running all 3 policies across `seeds=0..19` (60 runs, writing `positions.csv` for seed 7), generating 60-row `results/summary.csv` and `results/hypothesis.json`.
   - Created thin wrappers `experiments/run_comparison.py` and `experiments/plot_results.py` (with `matplotlib` chart rendering) reusing `tayyar.metrics`.
3. **Verification Results (`PASS`)**:
   - Added `tests/test_aggregation.py` and `tests/test_hypothesis.py` (`4 passed in 0.04s`).
   - 60-run results (`configs/experiment_default.json`):
     - `fixed`: Wait `28.92s [28.53, 29.31]`, A `32.98s`, B `20.62s`, Cross `20.49s`, Trip `47.86s`, Thru `3058.4 v/h`, Comp `2804`.
     - `local`: Wait `23.35s [22.97, 23.73]`, A `19.98s`, B `22.01s`, Cross `35.60s`, Trip `42.31s`, Thru `3042.1 v/h`, Comp `2789`.
     - `cooperative`: Wait `24.81s [24.30, 25.31]`, A `20.35s`, B `25.15s`, Cross `39.62s`, Trip `43.76s`, Thru `3041.2 v/h`, Comp `2788`.
     - Verdicts: `h1_pass_vs_fixed=True` (`-4.1112s [-4.8158, -3.4067]`), `h1_pass_vs_local=False` (`+1.4552s [0.7460, 2.1644]`), `h2_pass_vs_fixed=False` (`+21.97%`), `h2_pass_vs_local=False` (`+14.29%`).




