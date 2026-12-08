# Tayyar

### Four autonomous traffic signals that talk to each other, and an honest measurement of whether it helps

[![Python >=3.10](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg)](pyproject.toml) [![Managed with uv](https://img.shields.io/badge/packaging-uv-6e40c9.svg)](uv.lock) [![Tests](https://img.shields.io/badge/pytest-41%20passed-2ea44f.svg)](tests/) [![H1 vs fixed](https://img.shields.io/badge/H1_vs_fixed--14.22%25-brightgreen.svg)](#the-finding) [![H2 guard](https://img.shields.io/badge/H2_guard-FAIL_%2B21.97%25-critical.svg)](#the-finding) [![Deterministic](https://img.shields.io/badge/simulation-deterministic-0969da.svg)](docs/design_notes.md)

<p align="center">
  <img src="./docs/figures/network_map.png" alt="Tayyar 2x2 network: Corridor A busy, Corridor B light, cross streets, directed links with travel times and the neighbour queue channel" width="100%">
</p>

Two parallel arterials, one saturated and one nearly empty: the imbalance Cairo's east-west corridors live with every evening. **Tayyar** models it as a 2x2 grid of four intersections where each intersection is an independent agent. No central controller, no shared mutable state. Neighbours exchange queue lengths over a one-tick-delayed channel and every agent sets its own green duration.

Twenty seeds later the result is mixed, and the mixed part is the interesting part. Cooperation beats a fixed-time plan by **14.22%** network-wide. It loses to a greedy local rule by **1.46 s**. And it breaks its own light-corridor guard by **21.97%**. All three numbers are reproducible with the commands in this file.

---

## Contents

- [Watch it run](#watch-it-run)
- [The network](#the-network)
- [Results](#results)
  - [The finding](#the-finding)
  - [Where the wait goes](#where-the-wait-goes)
  - [Per-vehicle wait](#per-vehicle-wait)
  - [Kaggle cross-check](#kaggle-cross-check)
- [How an agent decides](#how-an-agent-decides)
- [Architecture](#architecture)
- [Quickstart](#quickstart)
- [Reproducibility](#reproducibility)
- [Repository layout](#repository-layout)
- [Documentation](#documentation)
- [Limitations](#limitations)

---

## Watch it run

<p align="center">
  <img src="./docs/figures/demo.gif" alt="Tayyar animation: four intersections switching phases, vehicles crossing, queue counters updating" width="720">
</p>

Fifteen seconds of the cooperative policy at seed 7, rendered from a real `trace.csv` by `tayyar animate`. Each green box is an intersection with its current phase (`NS` or `EW`), the small numbers at each approach are queue lengths, and the dots are vehicles in transit. The red frames are the three-tick clearance interval between phases.

Four moments from the same run, at ticks 96, 400, 760 and 1120:

<p align="center">
  <img src="./docs/figures/sim_storyboard.png" alt="Four frames of the simulation at ticks 96, 400, 760 and 1120 showing phase changes and queue build-up" width="760">
</p>

---

## The network

<p align="center">
  <img src="./docs/figures/network_map.png" alt="Network diagram: Corridor A on top with 1150 and 900 vehicles per hour, Corridor B below with 200 and 200, cross streets at 150 each" width="100%">
</p>

| | Corridor A (busy) | Corridor B (light) | Cross streets |
| --- | --- | --- | --- |
| Intersections | `I00`, `I01` | `I10`, `I11` | the four links between them |
| Entry demand | `1150` + `900` v/h | `200` + `200` v/h | `150` + `150` v/h |
| Link travel time | 12 ticks internal, 6 ticks on entry links | same | same |
| Phases | `NS` then `EW`, 3-tick clearance between | same | same |

Every road in the figure is a pair of directed links from `configs/network_grid2x2.json`, drawn by `experiments/make_figures.py` straight from that file. A phase serves both of its approaches, so through and turning vehicles on those approaches discharge together. Routes are Dijkstra shortest paths over the directed graph, so a vehicle entering at `W0` and leaving at `E1` runs the whole of Corridor A and then turns south at `I01`.

One tick is one second. Each agent measures its own four approach queues, then sends the snapshot to its neighbours over a bus that delivers it one tick later. A view older than five ticks is treated as stale and contributes nothing.

---

## Results

Twenty independent seeds (`0..19`), `3600` ticks each with a `300`-tick warm-up, 95% confidence intervals from Student's t with `df = n - 1`:

| Policy | Mean wait | Corridor A | Corridor B | Cross streets | Throughput | Phase switches |
| --- | --- | --- | --- | --- | --- | --- |
| `fixed` | `28.92s` `[28.53, 29.31]` | `32.98s` | `20.62s` | `20.49s` | `3058.4` v/h | `428.0` |
| `local` | **`23.35s`** `[22.97, 23.73]` | `19.98s` | `22.01s` | `35.60s` | `3042.1` v/h | `614.8` |
| `cooperative` | `24.81s` `[24.30, 25.31]` | `20.35s` | `25.15s` | `39.62s` | `3041.2` v/h | `565.5` |

<p align="center">
  <img src="./docs/figures/network_wait_ci.png" alt="Bar chart: fixed 28.92s, local 23.35s, cooperative 24.81s with 95% confidence intervals" width="82%">
</p>

### The finding

| Claim | Verdict | Evidence |
| --- | --- | --- |
| **H1** Cooperation lowers network-wide mean wait against a fixed-time plan | **PASS** | `-4.1112s`, 95% CI `[-4.8158, -3.4067]`, `-14.22%` |
| **H1** Cooperation lowers it against a greedy local rule | **FAIL** | `+1.4552s`, 95% CI `[+0.7460, +2.1644]` |
| **H2** The light corridor is not degraded beyond `+5%` | **FAIL** | `+21.97%` vs `fixed`, `+14.29%` vs `local` |

Cooperation pays off against the plan it was designed to beat, and does not pay off against the cheapest possible alternative. The gap is explainable and it is in the code: with `w_neighbour = 0.5` and no travel-time discount, an agent treats an upstream queue as its own problem and holds its green longer. Cooperative switches phase `565.5` times against local's `614.8`, so it serves Corridor A a little better (`20.35s` against `19.98s`) and leaves Corridor B and the cross streets carrying the difference.

The honest summary is that the simulator measures a real effect and the messaging has not yet earned its place. Beating a fixed plan is not enough when a rule that never talks beats both. What the experiment establishes is that the difference is large enough to detect at 95% confidence on 20 seeds, which is the precondition for tuning the weight rather than guessing at it.

### Where the wait goes

<p align="center">
  <img src="./docs/figures/corridor_buckets.png" alt="Grouped bars: Corridor A wait falls from 32.98 to about 20 for both adaptive policies, Corridor B and cross streets rise for cooperative" width="88%">
</p>

Read the middle group: Corridor B goes `20.62s` (fixed) to `22.01s` (local) to `25.15s` (cooperative). The adaptive policies buy Corridor A's improvement by moving delay onto everyone else, and cooperation moves more of it. That is the H2 failure, visible without the statistics.

### Per-vehicle wait

<p align="center">
  <img src="./docs/figures/wait_distribution.png" alt="Density curves of per-vehicle wait for the three policies over 60,000 vehicles each" width="88%">
</p>

Across all 20 seeds and about 60,000 completed vehicles per policy, the whole distribution shifts rather than a tail being clipped. `fixed` has a spike just under 40 s, which is what a 28-second fixed green plus clearance does to a saturated approach. Both adaptive policies flatten that spike. Above roughly 45 s, cooperative sits above local: the same Corridor B and cross-street cost, seen one vehicle at a time.

### Queues over time

<p align="center">
  <img src="./docs/figures/queues_over_time.png" alt="Queue length at each intersection over 3600 ticks for fixed and cooperative" width="92%">
</p>

The four panels sit where the intersections sit. Corridor A intersections carry queues of 5 to 20 cars and cooperative keeps them slightly lower and steadier. The Corridor B intersections stay under about 10 cars on average, which is why the `+21.97%` on that corridor is a proportional guard rather than a capacity problem.

### Kaggle cross-check

The same policies on demand derived from the public Kaggle Traffic Prediction Dataset, peak hour `2017-06-13 18:00:00` (`J1=119, J3=112` against `J2=41, J4=19`), scaled `7x` by `experiments/prepare_kaggle_sample.py` to reach arterial saturation while preserving the empirical ratios:

| Policy | Mean wait | H1 vs fixed | H1 vs local | H2 vs fixed |
| --- | --- | --- | --- | --- |
| `fixed` | `26.81s` `[26.51, 27.10]` | | | |
| `local` | **`22.76s`** `[22.45, 23.08]` | | | |
| `cooperative` | `23.46s` `[23.01, 23.90]` | **PASS** `-3.35s` | **FAIL** `+0.69s` | **FAIL** `+11.19%` |

The ranking is the same on data that was not invented for this project: local first, cooperative second, fixed last. The H2 failure travels with it.

---

## How an agent decides

Each intersection runs the same four-state machine and the same control law, and differs only in what it is allowed to see.

- **State cycle**: `GREEN_NS` → `ALL_RED_AFTER_NS` → `GREEN_EW` → `ALL_RED_AFTER_EW`, with `clearance_s = 3` ticks of all-red and `lost_time_s = 3` leading ticks inside each green.
- **Pressure**: `pressure(p) = sum(own[a] for a in phase p) + w_eff * sum(view[n].queues[a] for feeding approaches)`, where `w_eff = 0` for `fixed` and `local`, and `w_eff = w_neighbour` for `cooperative`. A neighbour view older than `stale_after_ticks = 5` contributes zero.
- **Green duration**: `clip(green_min_s + k_s_per_vehicle * pressure(chosen) + 0.5, 10, 45)` seconds, with strict hysteresis: the phase changes only when the other phase's pressure exceeds the current one by more than `hysteresis_vehicles = 1`.
- **Per-tick cycle**: deliver queued messages, sense pre-movement queues, decide if the state ended, move and serve, then send the snapshot and check mass balance.

```mermaid
flowchart LR
    subgraph Grid["2x2 grid: 8 messages per tick"]
        direction TB
        I00["Agent I00<br/>Corridor A west"]
        I01["Agent I01<br/>Corridor A east"]
        I10["Agent I10<br/>Corridor B west"]
        I11["Agent I11<br/>Corridor B east"]
        I00 <-->|"L:I00-I01 / L:I01-I00"| I01
        I10 <-->|"L:I10-I11 / L:I11-I10"| I11
        I00 <-->|"L:I00-I10 / L:I10-I00"| I10
        I01 <-->|"L:I01-I11 / L:I11-I01"| I11
    end

    subgraph Loop["Per-agent tick"]
        direction TB
        S1["1. Deliver: bus hands over messages sent 1 tick ago"]
        S2["2. Sense: capture pre-movement queue lengths"]
        S3["3. Decide: pressure + hysteresis at the end of all-red"]
        S4["4. Act and move: serve green past lost time, advance transit, arrive"]
        S5["5. Send and record: emit queues and state, check mass balance"]
        S1 --> S2 --> S3 --> S4 --> S5
    end

    Grid <-->|"MessageBus: FIFO, 1-tick delay, 5-tick staleness"| Loop
```

---

## Architecture

```mermaid
flowchart TB
    CF["configs/*.json<br/>network, demand, experiment"] --> CL["config.py<br/>schema and cross-validation"]
    CL --> NW["network.py<br/>graph, Dijkstra routes, feeding approaches"]
    CL --> AR["arrivals.py<br/>seeded Knuth Poisson"]
    NW --> SIM["simulator.py<br/>7-phase tick loop, mass balance"]
    AR --> SIM
    SIM --> AG["agent.py<br/>4-state FSM, 9-step message validation"]
    AG <--> PL["policies.py<br/>fixed, local, cooperative"]
    AG <--> MB["messages.py + bus.py<br/>delayed FIFO channel"]
    SIM --> MT["metrics.py<br/>warm-up, buckets, Student's t CIs, H1/H2"]
    MT --> CLI["cli.py<br/>run, compare, animate"]
    CLI --> AN["animate.py<br/>MP4 / GIF renderer"]
```

Eleven modules, `2,669` lines of source and `1,448` lines of tests, no circular imports. The simulator never reads a policy's internals and an agent never touches the network: it receives an observation and returns a decision.

---

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) and Python `3.11` (or `>=3.10`, `uv` reads `.python-version`).

```bash
git clone https://github.com/tarekdorgam127-gif/Tayyar.git
cd Tayyar
uv sync

# 41 tests, including a byte-for-byte comparison against the committed reference
uv run pytest -q

# one run, with the vehicle-level trace the animation needs
uv run tayyar run \
  --experiment configs/experiment_default.json \
  --policy cooperative --seed 7 --trace-vehicles \
  --out /tmp/tayyar_run7

# the full 60-run comparison (20 seeds x 3 policies, about 16 s)
uv run tayyar compare \
  --experiment configs/experiment_default.json \
  --out /tmp/tayyar_cmp

# the animation above
uv run tayyar animate \
  --trace /tmp/tayyar_run7/trace.csv \
  --out /tmp/tayyar_demo.mp4 --stride 10

# every figure in this README, regenerated from the simulator
uv run python experiments/make_figures.py
```

`tayyar animate` uses `ffmpeg` when it is on `PATH` and falls back to a GIF through Pillow when it is not. On a network that is not the default 2x2 grid, pass `--network configs/network_single.json`.

---

## Reproducibility

The simulator is deterministic for a given seed and config. Two runs of the same seed produce byte-identical `summary.csv`, `cars.csv`, `queues.csv`, `trace.csv` and `positions.csv`, and the 60-run comparison reproduces the committed reference exactly:

```bash
uv run tayyar compare --experiment configs/experiment_default.json --out /tmp/cmp
cmp /tmp/cmp/summary.csv results/reference/summary.csv   # no output, files are identical
```

That comparison is also a test: `tests/test_end_to_end.py` runs the full comparison and asserts the reference file byte for byte. The figures are generated by `experiments/make_figures.py` from fresh runs, so a change in the simulator shows up in the pictures rather than only in a diff.

---

## Repository layout

```text
Tayyar/
├── configs/                        # network, demand (Cairo and Kaggle), experiment configs
├── src/tayyar/
│   ├── config.py                   # JSON loaders, strict schema and cross-reference validation
│   ├── network.py                  # topology, feeding approaches, Dijkstra shortest paths
│   ├── arrivals.py                 # seeded Knuth Poisson OD arrivals
│   ├── messages.py, bus.py         # message dataclass, tick-delayed FIFO bus
│   ├── policies.py, agent.py       # control policies, 4-state signal FSM, message validation
│   ├── simulator.py                # 7-phase tick engine, mass balance
│   ├── metrics.py                  # warm-up window, corridor buckets, Student's t, H1/H2
│   ├── animate.py                  # matplotlib MP4/GIF renderer
│   └── cli.py                      # run, compare, animate
├── experiments/
│   ├── make_figures.py             # every figure in this README, from real runs
│   ├── prepare_kaggle_sample.py    # the 7x scaled demand sample, documented
│   └── plot_results.py             # summary charts from an existing comparison
├── tests/                          # 41 tests: unit, determinism, conservation, statistics, end to end
├── results/reference/summary.csv   # committed byte-exact 60-run baseline
├── docs/
│   ├── TECHNICAL_SPECIFICATION.md  # full v2.1 mathematical and interface spec
│   ├── findings.md                 # statistics, CIs, the 60-run per-seed appendix
│   ├── design_notes.md             # tick-level invariants and rejected alternatives
│   ├── project_steps.md            # build steps M0 to M6
│   ├── presentation.md             # slide deck summary
│   └── figures/                    # the images in this README
├── TODO.md                         # state, what is done, what is deliberately out of scope
└── pyproject.toml, uv.lock         # packaging and the locked dependency graph
```

---

## Documentation

| Document | What is in it |
| --- | --- |
| [`docs/TECHNICAL_SPECIFICATION.md`](docs/TECHNICAL_SPECIFICATION.md) | The full v2.1 spec: dataclasses, tick ordering, message semantics, metric definitions |
| [`docs/findings.md`](docs/findings.md) | Every result with its interval, the H1/H2 evaluation, and a 60-row per-seed appendix |
| [`docs/design_notes.md`](docs/design_notes.md) | Why the tick loop is ordered the way it is, and the alternatives that were rejected |
| [`docs/project_steps.md`](docs/project_steps.md) | The six build milestones and what each one verified |
| [`docs/presentation.md`](docs/presentation.md) | The summary deck: motivation, model, verdicts |
| [`TODO.md`](TODO.md) | Current state and what is out of scope for v1 |

---

## Limitations

- **The 2x2 grid is the whole claim.** One topology, one demand profile, four intersections. The single-intersection network exists for tests and for the animation, not for results.
- **Static routes.** No rerouting, no lane changing, no queue spillback. Signal timing is the only lever, which is why the effect sizes are modest.
- **`w_neighbour = 0.5` is a single point, not a sweep.** The H2 failure is explained by the weight and the missing travel-time discount, but no sensitivity sweep is committed to show where the guard would pass. That is the next experiment, not a conclusion.
- **One second per tick.** Green durations are in seconds and vehicles move one link per 6 or 12 seconds. Nothing is calibrated against a real signal plan or a real detector count.
- **Kaggle demand is scaled `7x`.** The public dataset counts single detectors, so the raw hourly counts are multiplied to reach saturation. The factor is in `experiments/prepare_kaggle_sample.py` and in `docs/findings.md`, and the ranking of the three policies does not depend on it, but the absolute waits do.
- **No learning baseline.** Three hand-written policies. An RL agent or an adaptive Webster-style plan would be a stronger comparison than `fixed`.
