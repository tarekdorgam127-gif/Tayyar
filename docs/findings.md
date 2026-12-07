# Tayyar — Experimental Findings Report

## Motivation

The project comes from an observation in Cairo: one corridor is heavily congested while the corridor next to it is nearly empty. The signals on each corridor run independently, so the congested corridor receives no information from the empty one. The project tests whether exchanging queue lengths between neighbouring intersections lets traffic redistribute without a central controller.

---

## 1. Experiment Setup & Protocol

- **Topology**: 2x2 grid (`configs/network_grid2x2.json`) with Corridor A (`I00`, `I01`, busy) and Corridor B (`I10`, `I11`, light) linked by Cross Street 0 (`I00-I10`) and Cross Street 1 (`I01-I11`), `travel_ticks = 12` on internal links and `6` on boundary links.
- **Demand**: `configs/demand_busy_corridor.json` (`900 vph` each way on Corridor A, `200 vph` each way on Corridor B, `250 vph` cross-corridor demand `L:W0-I00 -> L:I11-E1`, and `150 vph` on each N/S cross-street OD pair).
- **Policies**: `fixed` (`fixed_green_s = 28`), `local` (`w_eff = 0.0`), and `cooperative` (`w_neighbour = 0.5`, `message_delay_ticks = 1`, `stale_after_ticks = 5`, `k_s_per_vehicle = 2.0`, `green_min_s = 10`, `green_max_s = 45`, `hysteresis_vehicles = 1`).
- **Horizon & Seeds**: `3600` ticks (`warmup_ticks = 300`, `measured_ticks = 3300`), `seeds = 0..19` (`n = 20`, 60 total runs). Confidence intervals use `mean +/- 2.093 * sd / sqrt(20)`.

---

## 2. Network-Wide Aggregate Results (20 Seeds)

| Policy | Mean Wait (s) [95% CI] | Rel. vs Fixed (%) | Mean Trip (s) [95% CI] | Throughput (v/h) [95% CI] | Mean Total Queue | Completed | Left Queued | Left Transit | Switches |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fixed` | `28.92` [`28.53`, `29.31`] | `0.00%` | `47.86` [`47.47`, `48.26`] | `3058.4` [`3034.0`, `3082.8`] | `24.46` | `2803.6` | `20.5` | `9.7` | `428.0` |
| `local` | `23.35` [`22.97`, `23.73`] | `+19.25%` [`+17.25%`, `+21.25%`] | `42.31` [`41.92`, `42.69`] | `3042.1` [`3018.4`, `3065.7`] | `19.75` | `2788.6` | `22.2` | `11.5` | `614.8` |
| `cooperative` | `24.81` [`24.30`, `25.31`] | `+14.22%` [`+11.78%`, `+16.65%`] | `43.76` [`43.25`, `44.28`] | `3041.2` [`3016.2`, `3066.3`] | `20.98` | `2787.8` | `22.4` | `14.7` | `565.6` |

![Network-Wide Mean Wait Time with 95% CI](figures/network_wait_ci.png)

---

## 3. Per-Corridor Bucket Breakdown (Entry-Link Attribution)

| Policy | Corridor A Wait (s) [95% CI] | Completed A | Corridor B Wait (s) [95% CI] | Completed B | Cross Streets Wait (s) [95% CI] | Completed Cross |
| --- | --- | --- | --- | --- | --- | --- |
| `fixed` | `32.98` [`32.48`, `33.49`] | `1886.3` | `20.62` [`20.35`, `20.89`] | `363.3` | `20.49` [`20.22`, `20.75`] | `554.0` |
| `local` | `19.98` [`19.50`, `20.47`] | `1872.7` | `22.01` [`21.52`, `22.49`] | `359.8` | `35.60` [`35.06`, `36.14`] | `556.1` |
| `cooperative` | `20.35` [`19.79`, `20.91`] | `1872.6` | `25.15` [`24.66`, `25.64`] | `359.2` | `39.62` [`39.06`, `40.19`] | `556.1` |

![Corridor Wait Breakdown by Entry Bucket](figures/corridor_buckets.png)

---

## 4. Hypothesis Verdicts

| Check | Metric / Rule | Observed Value | Verdict |
| --- | --- | --- | --- |
| **H1 vs `fixed`** | Paired `d_s = coop - fixed` 95% CI upper `< 0` | `mean = -4.1112s`, 95% CI `[-4.8158, -3.4067]` | **PASS** |
| **H1 vs `local`** | Paired `d_s = coop - local` 95% CI upper `< 0` | `mean = +1.4552s`, 95% CI `[+0.7460, +2.1644]` | **FAIL** |
| **H2 vs `fixed`** | `mean(coop.wait_b) <= mean(fixed.wait_b) * 1.05` | `25.1501 / 20.6205 = 1.2197` (`+21.97% > +5.0%`) | **FAIL** |
| **H2 vs `local`** | `mean(coop.wait_b) <= mean(local.wait_b) * 1.05` | `25.1501 / 22.0060 = 1.1429` (`+14.29% > +5.0%`) | **FAIL** |

---

## 5. Interpretation & Trade-offs

1. **Both adaptive policies cut Corridor A congestion substantially**: Relative to `fixed`, `local` drops Corridor A wait from `32.98s` to `19.98s` (`-39.4%`) and `cooperative` drops it to `20.35s` (`-38.3%`), lowering network-wide wait by `19.25%` (`local`) and `14.22%` (`cooperative`) with nearly identical throughput (`~3041–3042 v/h` vs `3058 v/h`).
2. **Why `H2` fails and `cooperative` trails `local` under default parameters (`w_neighbour=0.5, k=2.0`)**:
   - Under both adaptive controllers, giving priority to heavy Corridor A E-W demand shifts delay onto cross streets (`20.49s -> 35.60s` for `local`, `39.62s` for `cooperative`).
   - Adding upstream neighbour queue pressure (`w_neighbour = 0.5`) at `I11` and `I01` counts vehicles waiting at upstream neighbours (such as `I00:E` and `I01:S`/`I10:E`) before they arrive (`travel_ticks = 12`), inflating computed green durations and reducing phase switches (`565.6` vs `614.8` switches). Those longer green holds raise wait on Corridor B (`25.15s`, `+21.97%` vs `fixed`) and cross streets (`39.62s`) without reducing Corridor A wait below `local`.
3. **Scientific Conclusion**: On the v2 specification and default parameters (`configs/experiment_default.json`), **H1 passes against `fixed`**, while **H1 fails against `local`** and **H2 fails against both baselines** (`+21.97%` and `+14.29%`, exceeding the `5.0%` guard). Cooperative queue-exchange improves substantially over fixed timing but—under `w_neighbour = 0.5` without phase-aware downstream/travel-time discounting—buys Corridor A gains partly at the expense of Corridor B and cross-street traffic.
