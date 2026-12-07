# Tayyar — Presentation Slide Deck

---

## Slide 1: Motivation

> The project comes from an observation in Cairo: one corridor is heavily congested while the corridor next to it is nearly empty. The signals on each corridor run independently, so the congested corridor receives no information from the empty one. The project tests whether exchanging queue lengths between neighbouring intersections lets traffic redistribute without a central controller.

**Research Question**: Can decentralized neighbour-to-neighbour queue sharing (`cooperative`) reduce network wait (**H1**) without degrading the light corridor by more than 5% (**H2**)?

---

## Slide 2: Minimal Valid Model (2x2 Grid)

- **Why 2x2 instead of 1D?** Cross-corridor demand (`L:W0-I00 -> L:I11-E1`) cannot exist on a single line.
- **4 Autonomous Intersection Agents**: `I00`, `I01` (Corridor A, busy `900 vph/dir`) and `I10`, `I11` (Corridor B, light `200 vph/dir`) joined by two N-S cross streets (`150 vph/dir`).
- **Strictly Controlled v1 Scope**: Fixed shortest paths, single lane per approach, unbounded integer queues, no RL, no central coordinator.

---

## Slide 3: Deterministic Multi-Agent Architecture

- **7-Step Tick Order (`Simulator.step`)**:
  `1. Deliver` (`delay=1` tick) -> `2. Sense` -> `3. Decide` (at end of `ALL_RED`) -> `4. Act` -> `5. Move (5a cross -> 5b transit/exit -> 5c arrivals)` -> `6. Send` -> `7. Record` (per-tick mass balance `N_entered == N_exited + N_queued + N_in_transit`).
- **Control Law**:
  `pressure(p) = sum(own[a]) + w_eff * sum(neighbour_feeding[a])`
  `green_ticks = clip(floor(green_min + k * pressure(chosen) + 0.5), min, max)` with strict hysteresis `>`.
- **Guaranteed Reproducibility**: Single `random.Random(seed)` exclusively for arrivals after decisions; `w_neighbour = 0.0` matches `local` byte-for-byte.

---

## Slide 4: Network-Wide Wait Time (20 Seeds, 95% CI)

| Policy | Mean Wait (s) | 95% CI | vs Fixed | Throughput (v/h) |
| --- | --- | --- | --- | --- |
| `fixed` | `28.92` | `[28.53, 29.31]` | baseline | `3058.4` |
| `local` | `23.35` | `[22.97, 23.73]` | `-19.25%` | `3042.1` |
| `cooperative` | `24.81` | `[24.30, 25.31]` | `-14.22%` | `3041.2` |

![Network-Wide Mean Wait Time](figures/network_wait_ci.png)

---

## Slide 5: Corridor & Cross-Street Breakdown

| Policy | Corridor A (Busy) | Corridor B (Light) | Cross Streets | Switches |
| --- | --- | --- | --- | --- |
| `fixed` | `32.98s` | `20.62s` | `20.49s` | `428.0` |
| `local` | `19.98s` | `22.01s` | `35.60s` | `614.8` |
| `cooperative` | `20.35s` | `25.15s` | `39.62s` | `565.5` |

![Corridor Bucket Breakdown](figures/corridor_buckets.png)

---

## Slide 6: Hypothesis Verdicts & Lessons Learned

- **H1 vs `fixed`**: **PASS** (`-4.11s`, 95% CI `[-4.82, -3.41]`).
- **H1 vs `local`**: **FAIL** (`+1.46s`, 95% CI `[+0.75, +2.16]`).
- **H2 (Light-Corridor 5% Guard)**: **FAIL** (`+21.97%` vs `fixed`, `+14.29%` vs `local`).
- **Takeaway**: Naive upstream queue weighting (`w=0.5`) without transit-delay discounting over-holds greens and shifts delay onto Corridor B and cross streets—demonstrating exactly why per-corridor guardrails (`H2`) are essential alongside network averages (`H1`).
