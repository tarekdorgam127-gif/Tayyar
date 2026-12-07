# Tayyar — Project Steps & Milestones Summary

This document summarizes what **Tayyar** is, the sequential steps taken to build and verify it, and the quantitative results achieved.

## Project Overview

**Tayyar** is a deterministic, discrete-tick multi-agent traffic signal control simulation modeled on a **2x2 grid** of four autonomous intersections (`I00`, `I01`, `I10`, `I11`) inspired by Cairo's parallel corridors:
- **Corridor A (row 0: `I00`, `I01`)**: High-demand arterial (`900 vph/dir`) with `250 vph` cross-corridor demand (`L:W0-I00 -> L:I11-E1`).
- **Corridor B (row 1: `I10`, `I11`)**: Lighter parallel corridor (`200 vph/dir`).
- **Cross Streets (col 0 & col 1)**: Connecting streets (`150 vph/dir`).

Three signal control policies are compared under identical arrival streams (`seeds = 0..19`, `3600` ticks, `300` warm-up ticks):
1. **`fixed`**: Fixed alternating `NS`/`EW` phases (`28s` green, `3s` all-red clearance, `3s` lost time).
2. **`local`**: Pressure-based green allocation using only each intersection's own queue lengths (`w_eff = 0.0`).
3. **`cooperative`**: Pressure-based green allocation combining own queues with delayed (`1`-tick), staleness-bounded (`5`-tick) neighbour queue messages (`w_neighbour = 0.5`).

---

## Sequential Build Steps & Checkpoints

| Step | Milestone | Key Deliverables | Verification |
| --- | --- | --- | --- |
| **1** | **M0 — Packaging & Configs** | `pyproject.toml`, `configs/*.json`, `src/tayyar/config.py`, `src/tayyar/cli.py`, `docs/design_notes.md`, `tests/test_config.py` | Schema & cross-reference validation (`3 passed`) |
| **2** | **M1 — Topology & Movement** | `network.py` (Dijkstra routing + `feeding_approaches`), `arrivals.py` (seeded Knuth Poisson), `simulator.py` (`5a`/`5b`/`5c` lifecycle + mass balance), `tests/{test_network,test_arrivals,test_movement}.py` | Crossing timing (`t+3`), 4-SD Poisson rates, 600-tick mass conservation (`12 passed`) |
| **3** | **M2 + M3 Core — Signals & Bus** | `messages.py` (9-step validation), `bus.py` (delayed FIFO), `policies.py` (`round_half_up`, hysteresis), `agent.py` (4-state FSM), `tests/{test_signals,test_phase_selection,test_messages,test_policies}.py` | Exact §5 timeline, §8.1 vectors, staleness `t-5` vs `t-6`, `w=0` parity (`16 passed`) |
| **4** | **M3 CLI + M4 — Metrics & Determinism** | `metrics.py` (warm-up window, `A`/`B`/`cross` buckets, CSV writers), `tayyar run`, `tests/{test_metrics,test_determinism}.py` | Byte-identical CSV reruns, `local` vs `cooperative --w-neighbour 0.0` CSV equivalence (`9 passed`) |
| **5** | **M5 — 60-Run Comparison & Hypotheses** | `tayyar compare`, `t = 2.093` CIs, independent H1/H2 evaluation, `experiments/{run_comparison,plot_results}.py`, `tests/{test_aggregation,test_hypothesis}.py` | 60-row `summary.csv`, `hypothesis.json`, `1e-9` aggregation accuracy (`4 passed`) |
| **6** | **M6 — Animation, Kaggle Sample & Reports** | `animate.py` (`FFMpegWriter` MP4 / `PillowWriter` GIF, `--network`), `results/reference/summary.csv`, `configs/demand_kaggle_sample.json`, `experiments/prepare_kaggle_sample.py`, `docs/findings.md` (with 60-row appendix), `docs/figures/*.png`, `uv.lock`, `TODO.md` | Full `uv run pytest -q` (`41 passed`), end-to-end `compare` vs reference CSV, non-2x2 `animate` test |

---

## Outcomes Reached

### Default Cairo Scenario (`configs/experiment_default.json`, 20 Seeds)
- **`fixed`**: `28.92s` mean wait `[28.53, 29.31]` | Corridor A `32.98s` | Corridor B `20.62s` | Cross `20.49s`
- **`local`**: `23.35s` mean wait `[22.97, 23.73]` (`-19.25%` vs `fixed`) | Corridor A `19.98s` | Corridor B `22.01s` | Cross `35.60s`
- **`cooperative`**: `24.81s` mean wait `[24.30, 25.31]` (`-14.22%` vs `fixed`) | Corridor A `20.35s` | Corridor B `25.15s` | Cross `39.62s`
- **Hypotheses**: `H1 vs fixed = PASS` (`-4.11s`), `H1 vs local = FAIL` (`+1.46s`), `H2 vs fixed = FAIL` (`+21.97% > 5%`), `H2 vs local = FAIL` (`+14.29% > 5%`).

### Kaggle 4-Junction Validation (`configs/experiment_kaggle_sample.json`, 20 Seeds)
- Derived from peak hour `2017-06-13 18:00:00` of Kaggle's `Traffic Prediction Dataset` (`J1=119, J3=112, J2=41, J4=19`, scaled 7x to arterial vph).
- **`fixed`**: `26.81s` | **`local`**: `22.76s` | **`cooperative`**: `23.46s` (Corridor A `18.82s` vs `local` `19.20s`, `H1 vs fixed = PASS` `-3.35s`, `H2 vs fixed = FAIL` `+11.19%`).

See [findings.md](findings.md) for the complete statistical tables, figures, and trade-off analysis.
