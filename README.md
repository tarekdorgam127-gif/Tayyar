# Tayyar

> Decentralized multi-agent traffic signal control on a 2x2 urban corridor grid, inspired by Cairo's parallel arterial imbalance.

[![Python >=3.10](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg)](pyproject.toml)
[![Managed with uv](https://img.shields.io/badge/packaging-uv-6e40c9.svg)](uv.lock)
[![Tests: 41 passed](https://img.shields.io/badge/pytest-41%20passed-2ea44f.svg)](tests/)
[![Deterministic](https://img.shields.io/badge/simulation-deterministic-0969da.svg)](docs/design_notes.md)

---

## Overview & Motivation

Urban traffic networks frequently exhibit severe corridor asymmetry: a primary arterial corridor saturates while an adjacent parallel corridor operates well below capacity. When intersections run isolated schedules, upstream and parallel intersections have no visibility into downstream or cross-corridor congestion.

**Tayyar** models a minimal valid **2x2 grid** of four autonomous signalised intersections (`I00`, `I01`, `I10`, `I11`) forming a congested **Corridor A**, a light **Corridor B**, and two connecting **Cross Streets**. It evaluates whether lightweight, delayed neighbour-to-neighbour queue messaging (`cooperative`) reduces network-wide delay (**H1**) without degrading the light corridor beyond a configurable tolerance (**H2**, default `+5.0%`).

---

## Project Architecture

The simulation pipeline separates configuration loading, static topology & routing, discrete-tick orchestration, autonomous agent control, and statistical/visual outputs with zero circular dependencies:

```mermaid
flowchart TB
    subgraph Config["1. Configuration & Data"]
        CF["configs/*.json (Network, Demand, Experiment)"]
        CL["config.py (Schema & Cross-Validation)"]
        CF --> CL
    end

    subgraph Core["2. Simulation Engine"]
        NW["network.py (2x2 Graph, Dijkstra Routes, Feeding Approaches)"]
        AR["arrivals.py (Single-RNG Knuth Poisson)"]
        SIM["simulator.py (7-Phase Tick Loop & Mass Balance)"]
        CL --> NW
        CL --> AR
        NW --> SIM
        AR --> SIM
    end

    subgraph Agents["3. Multi-Agent Control Layer"]
        AG["agent.py (4-State Signal FSM & 9-Step Msg Validator)"]
        PL["policies.py (Fixed, Local, Cooperative Pressure)"]
        MB["bus.py & messages.py (Delayed FIFO Channel)"]
        AG <--> PL
        AG <--> MB
    end

    SIM <--> AG

    subgraph Outputs["4. Verification & Deliverables"]
        MT["metrics.py (Warm-Up, Buckets, t=2.093 CIs, H1/H2)"]
        CLI["cli.py (run / compare / animate)"]
        AN["animate.py (MP4 / GIF Renderer)"]
        SIM --> MT
        MT --> CLI
        CLI --> AN
    end
```

---

## Agent Architecture & Collaboration

Each intersection operates as an independent agent (`I00`–`I11`) with no central coordinator. Agents share no mutable state—coordination happens exclusively over delayed (`1`-tick), staleness-bounded (`<= 5`-tick) neighbour messages carrying pre-movement queue snapshots:

```mermaid
flowchart LR
    subgraph Grid["2x2 Grid Neighbour Messaging (8 msgs/tick)"]
        direction TB
        I00["Agent I00 (Corridor A West)"]
        I01["Agent I01 (Corridor A East)"]
        I10["Agent I10 (Corridor B West)"]
        I11["Agent I11 (Corridor B East)"]

        I00 <-->|"L:I00-I01 / L:I01-I00"| I01
        I10 <-->|"L:I10-I11 / L:I11-I10"| I11
        I00 <-->|"L:I00-I10 / L:I10-I00"| I10
        I01 <-->|"L:I01-I11 / L:I11-I01"| I11
    end

    subgraph Loop["Per-Agent 7-Phase Tick Cycle"]
        direction TB
        S1["1. Deliver: Bus hands t-delay msgs to inbox"]
        S2["2. Sense: Capture pre-move queue lengths"]
        S3["3. Decide: Pressure + hysteresis at end of ALL_RED"]
        S4["4. Act & Move: Serve green past lost_time, transit, arrive"]
        S5["5. Send & Record: Emit queues/state, check mass balance"]
        S1 --> S2 --> S3 --> S4 --> S5
    end

    Grid <-->|"MessageBus (FIFO, delay=1)"| Loop
```

### Control Law & Signal State Machine

- **State Cycle**: `GREEN_NS` -> `ALL_RED_AFTER_NS` -> `GREEN_EW` -> `ALL_RED_AFTER_EW` (always traversing `clearance_s = 3` ticks of `ALL_RED`, with `lost_time_s = 3` leading ticks per green).
- **Pressure Formula**:
  `pressure(p) = sum(own[a]) + w_eff * sum(view[n].queues[a] for feeding approaches)`
  where `w_eff = 0.0` for `fixed`/`local` and `w_eff = w_neighbour` for `cooperative` (stale views `t - v.tick > stale_after_ticks` contribute `0`).
- **Green Duration**: `clip(floor(green_min_s + k_s_per_vehicle * pressure(chosen) + 0.5), green_min_s, green_max_s)` with strict hysteresis `pressure(other) - pressure(current) > hysteresis_vehicles`.

---

## Quick Start (`uv`)

Tayyar uses [`uv`](https://docs.astral.sh/uv/) with Python `3.11` and a committed [`uv.lock`](uv.lock) for reproducible environments.

### 1. Install Dependencies
```bash
uv sync
```

### 2. Run the Full Test Suite (`41` tests)
```bash
uv run pytest -q
```

### 3. Run a Single Simulation
```bash
uv run tayyar run \
  --experiment configs/experiment_default.json \
  --policy cooperative \
  --seed 7 \
  --trace-vehicles \
  --out /tmp/tayyar_run7
```

### 4. Run the Full 60-Run Policy Comparison (`20` seeds x `3` policies)
```bash
uv run tayyar compare \
  --experiment configs/experiment_default.json \
  --out results/
```

To evaluate the real-world-derived Kaggle 4-junction demand sample (`configs/demand_kaggle_sample.json`):
```bash
uv run tayyar compare \
  --experiment configs/experiment_kaggle_sample.json \
  --out /tmp/tayyar_kaggle
```

### 5. Render Traffic Simulation Animation (`.mp4` or `.gif`)
```bash
uv run tayyar animate \
  --trace results/runs/cooperative_seed7/trace.csv \
  --out /tmp/tayyar_demo.mp4 \
  --stride 10
```
*(Uses `ffmpeg` when available on `PATH`, or falls back automatically to `PillowWriter` GIF output.)*

---

## Key Experimental Results

Across `20` independent seeds (`0..19`, `3600` ticks with `300`-tick warm-up, `t = 2.093` 95% CIs):

### Default Cairo Scenario ([`configs/experiment_default.json`](configs/experiment_default.json))

| Policy | Mean Wait `[95% CI]` | Corridor A (Busy) | Corridor B (Light) | Cross Streets | Throughput |
| --- | --- | --- | --- | --- | --- |
| `fixed` | `28.92s` `[28.53, 29.31]` | `32.98s` | `20.62s` | `20.49s` | `3058.4 v/h` |
| `local` | `23.35s` `[22.97, 23.73]` | `19.98s` | `22.01s` | `35.60s` | `3042.1 v/h` |
| `cooperative` | `24.81s` `[24.30, 25.31]` | `20.35s` | `25.15s` | `39.62s` | `3041.2 v/h` |

- **H1 vs `fixed`**: **PASS** (`-4.1112s`, 95% CI `[-4.8158, -3.4067]`, `-14.22%` wait reduction).
- **H1 vs `local`**: **FAIL** (`+1.4552s`, 95% CI `[+0.7460, +2.1644]`).
- **H2 (Light Corridor `<= +5.0%` Guard)**: **FAIL** (`+21.97%` vs `fixed`, `+14.29%` vs `local`). Un-discounted upstream queue pressure (`w_neighbour = 0.5`) over-holds green durations, reducing phase switches (`565.5` vs `614.8`) and shifting delay onto Corridor B and cross streets.

### Kaggle 4-Junction Validation ([`configs/experiment_kaggle_sample.json`](configs/experiment_kaggle_sample.json))

Derived from peak hour `2017-06-13 18:00:00` of Kaggle's `Traffic Prediction Dataset` (`J1=119, J3=112` vs `J2=41, J4=19`):
- `fixed`: `26.81s` | `local`: `22.76s` | `cooperative`: `23.46s` (Corridor A drops to `18.82s`, outperforming `local`'s `19.20s`; `H1 vs fixed = PASS` `-3.35s`, `H2 vs fixed = FAIL` `+11.19%`).

---

## Repository Structure

```text
Tayyar/
├── pyproject.toml                  # Package metadata, uv dependency groups & tayyar CLI script
├── uv.lock                         # Locked dependency graph for reproducible uv sync
├── .python-version                 # Pinned Python 3.11 runtime
├── configs/                        # Network, demand (Cairo & Kaggle sample), and experiment configs
├── src/tayyar/                     # Core multi-agent simulation package
│   ├── config.py                   # JSON loaders & strict schema/cross-reference validation
│   ├── network.py                  # Topology, feeding approaches & Dijkstra shortest paths
│   ├── arrivals.py                 # Seeded Knuth Poisson OD arrival generator
│   ├── messages.py & bus.py        # Message dataclass & tick-delayed FIFO delivery bus
│   ├── policies.py & agent.py      # Control policies, 4-state signal FSM & 9-step validation
│   ├── simulator.py                # 7-phase discrete-tick engine & mass balance enforcement
│   ├── metrics.py                  # Warm-up metrics, CSV serialization & H1/H2 statistics
│   ├── animate.py                  # Matplotlib MP4/GIF traffic visualizer
│   └── cli.py                      # Entry points: run, compare, animate
├── experiments/                    # Thin drivers for 60-run comparison & summary charts
├── tests/                          # 41 unit, end-to-end, determinism, conservation, and statistical tests
├── results/reference/              # Committed byte-exact 60-run reference summary.csv
└── docs/                           # Project documentation, steps summary & experimental findings
```

---

## Documentation

- [Project Steps & Milestones Summary](docs/project_steps.md) — Concise walkthrough of the 6 build steps and outcomes.
- [Experimental Findings Report](docs/findings.md) — Full statistical tables, confidence intervals, charts, and trade-off analysis.
- [Design Notes](docs/design_notes.md) — Architectural decisions, tick-level state invariants, and rejected alternatives.
- [Technical Specification](docs/TECHNICAL_SPECIFICATION.md) — Complete v2 mathematical and interface specification.
- [Presentation Slide Deck](docs/presentation.md) — Summary slides covering motivation, model, and verdicts.
