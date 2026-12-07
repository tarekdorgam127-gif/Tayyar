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
| `cooperative` | `24.81` [`24.30`, `25.31`] | `+14.22%` [`+11.78%`, `+16.65%`] | `43.76` [`43.25`, `44.28`] | `3041.2` [`3016.2`, `3066.3`] | `20.98` | `2787.8` | `22.4` | `14.7` | `565.5` |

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
   - Adding upstream neighbour queue pressure (`w_neighbour = 0.5`) at `I11` and `I01` counts vehicles waiting at upstream neighbours (such as `I00:E` and `I01:S`/`I10:E`) before they arrive (`travel_ticks = 12`), inflating computed green durations and reducing phase switches (`565.5` vs `614.8` switches). Those longer green holds raise wait on Corridor B (`25.15s`, `+21.97%` vs `fixed`) and cross streets (`39.62s`) without reducing Corridor A wait below `local`.
3. **Scientific Conclusion**: On the v2 specification and default parameters (`configs/experiment_default.json`), **H1 passes against `fixed`**, while **H1 fails against `local`** and **H2 fails against both baselines** (`+21.97%` and `+14.29%`, exceeding the `5.0%` guard). Cooperative queue-exchange improves substantially over fixed timing but—under `w_neighbour = 0.5` without phase-aware downstream/travel-time discounting—buys Corridor A gains partly at the expense of Corridor B and cross-street traffic.

---

## 6. Limitations

- **Constant `w_neighbour = 0.5` pays a Corridor B & Cross-Street cost**: Under the v1 linear pressure law, upstream neighbour queues enter with fixed weight `0.5` regardless of transit time (`travel_ticks = 12`) or downstream congestion, so Corridor B and Cross-Street traffic absorb longer green holds on Corridor A.
- **No dynamic rerouting or spillback in v1**: Routes are static OD shortest paths and queues are unbounded integers (`README` / `TECHNICAL_SPECIFICATION.md` §1); therefore signal control affects delay only through phase duration and switching, not route redistribution.
- **Cross-street fairness is unguarded by H2**: H2 guards Corridor B (`+5.0%` tolerance) but does not constrain Cross-Street delay, which rises from `20.49s` (`fixed`) to `35.60s` (`local`) and `39.62s` (`cooperative`).
- **Kaggle sample scaling**: `configs/demand_kaggle_sample.json` scales single-lane hourly counts (`2017-06-13 18:00:00`, `J1=119, J3=112, J2=41, J4=19`) by `7x` via `experiments/prepare_kaggle_sample.py` to match multi-lane arterial saturation.

---

## Appendix: Per-Seed Results (60 Runs, `results/reference/summary.csv`)

| Policy | Seed | Wait (s) | Trip (s) | Thru (v/h) | Queue | Comp | Q_left | T_left | Sw | Wait A | Wait B | Wait Cross |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| fixed | 0 | 28.84 | 47.76 | 3052.4 | 24.44 | 2798 | 21 | 12 | 428 | 32.78 | 20.84 | 20.55 |
| fixed | 1 | 27.53 | 46.42 | 3054.5 | 23.27 | 2800 | 23 | 7 | 428 | 31.30 | 20.30 | 20.54 |
| fixed | 2 | 28.36 | 47.33 | 3040.4 | 23.90 | 2787 | 18 | 9 | 428 | 32.16 | 20.29 | 20.27 |
| fixed | 3 | 28.26 | 47.18 | 3043.6 | 23.65 | 2790 | 18 | 7 | 428 | 32.07 | 19.96 | 20.67 |
| fixed | 4 | 28.93 | 48.07 | 3108.0 | 25.00 | 2849 | 24 | 7 | 428 | 33.19 | 21.32 | 19.56 |
| fixed | 5 | 30.05 | 49.00 | 3213.8 | 26.62 | 2946 | 18 | 10 | 428 | 34.57 | 20.86 | 20.83 |
| fixed | 6 | 27.96 | 46.86 | 3030.5 | 23.30 | 2778 | 14 | 12 | 428 | 32.00 | 19.98 | 20.08 |
| fixed | 7 | 27.23 | 46.07 | 2996.7 | 22.75 | 2747 | 29 | 10 | 428 | 30.61 | 21.04 | 19.80 |
| fixed | 8 | 28.64 | 47.61 | 3037.1 | 23.95 | 2784 | 25 | 11 | 428 | 32.71 | 20.78 | 20.52 |
| fixed | 9 | 29.15 | 48.06 | 3001.1 | 24.28 | 2751 | 23 | 10 | 428 | 33.31 | 20.80 | 20.51 |
| fixed | 10 | 29.49 | 48.42 | 3046.9 | 24.81 | 2793 | 18 | 8 | 428 | 33.69 | 21.27 | 20.07 |
| fixed | 11 | 30.26 | 49.13 | 3045.8 | 25.35 | 2792 | 27 | 12 | 428 | 34.67 | 20.01 | 20.89 |
| fixed | 12 | 28.55 | 47.54 | 3018.5 | 23.79 | 2767 | 29 | 11 | 428 | 32.56 | 19.79 | 21.13 |
| fixed | 13 | 29.85 | 48.91 | 3114.5 | 25.66 | 2855 | 13 | 11 | 428 | 33.97 | 21.49 | 21.40 |
| fixed | 14 | 29.95 | 48.81 | 3113.5 | 25.79 | 2854 | 15 | 12 | 428 | 34.53 | 20.19 | 20.02 |
| fixed | 15 | 29.23 | 48.15 | 3052.4 | 24.70 | 2798 | 22 | 10 | 428 | 33.29 | 21.69 | 19.90 |
| fixed | 16 | 28.81 | 47.79 | 3007.6 | 23.89 | 2757 | 12 | 6 | 428 | 32.62 | 20.57 | 21.82 |
| fixed | 17 | 29.48 | 48.41 | 3109.1 | 25.45 | 2850 | 29 | 12 | 428 | 33.62 | 20.84 | 19.93 |
| fixed | 18 | 28.24 | 47.22 | 3006.5 | 23.49 | 2756 | 16 | 7 | 428 | 32.23 | 19.72 | 20.44 |
| fixed | 19 | 29.54 | 48.52 | 3075.3 | 25.03 | 2819 | 16 | 9 | 428 | 33.83 | 20.65 | 20.77 |
| local | 0 | 23.42 | 42.36 | 3045.8 | 19.84 | 2792 | 19 | 15 | 611 | 19.91 | 22.14 | 36.08 |
| local | 1 | 23.72 | 42.63 | 3044.7 | 19.99 | 2791 | 29 | 2 | 613 | 20.57 | 20.31 | 35.77 |
| local | 2 | 24.71 | 43.69 | 3031.6 | 20.79 | 2779 | 23 | 9 | 607 | 21.44 | 23.42 | 37.08 |
| local | 3 | 23.23 | 42.13 | 3022.9 | 19.49 | 2771 | 26 | 3 | 629 | 19.65 | 23.75 | 34.77 |
| local | 4 | 22.74 | 41.89 | 3099.3 | 19.63 | 2841 | 17 | 10 | 606 | 19.03 | 21.96 | 35.77 |
| local | 5 | 22.83 | 41.78 | 3181.1 | 20.25 | 2916 | 21 | 18 | 601 | 19.61 | 22.56 | 34.01 |
| local | 6 | 24.67 | 43.57 | 3004.4 | 20.54 | 2754 | 16 | 13 | 612 | 21.92 | 22.53 | 34.56 |
| local | 7 | 22.31 | 41.17 | 2981.5 | 18.61 | 2733 | 24 | 16 | 630 | 18.83 | 21.08 | 35.00 |
| local | 8 | 23.22 | 42.20 | 3022.9 | 19.44 | 2771 | 23 | 16 | 611 | 19.91 | 22.46 | 33.87 |
| local | 9 | 22.31 | 41.23 | 2986.9 | 18.57 | 2738 | 21 | 17 | 625 | 18.61 | 20.39 | 36.57 |
| local | 10 | 23.58 | 42.51 | 3027.3 | 19.83 | 2775 | 13 | 21 | 613 | 20.26 | 21.78 | 36.57 |
| local | 11 | 22.71 | 41.58 | 3017.5 | 19.08 | 2766 | 32 | 16 | 622 | 18.66 | 22.73 | 36.91 |
| local | 12 | 21.85 | 40.83 | 2990.2 | 18.25 | 2741 | 28 | 20 | 630 | 18.28 | 21.22 | 34.02 |
| local | 13 | 23.65 | 42.73 | 3091.6 | 20.33 | 2834 | 29 | 4 | 608 | 20.74 | 21.41 | 35.09 |
| local | 14 | 23.68 | 42.55 | 3098.2 | 20.40 | 2840 | 24 | 9 | 615 | 20.17 | 21.42 | 37.44 |
| local | 15 | 22.70 | 41.64 | 3038.2 | 19.12 | 2785 | 28 | 8 | 627 | 19.37 | 22.22 | 34.15 |
| local | 16 | 23.38 | 42.36 | 2994.5 | 19.44 | 2745 | 20 | 0 | 617 | 19.70 | 22.30 | 35.86 |
| local | 17 | 24.34 | 43.29 | 3102.5 | 21.07 | 2844 | 28 | 13 | 609 | 21.69 | 22.40 | 34.96 |
| local | 18 | 24.63 | 43.63 | 3003.3 | 20.46 | 2753 | 13 | 6 | 602 | 20.99 | 23.77 | 37.16 |
| local | 19 | 23.38 | 42.36 | 3056.7 | 19.79 | 2802 | 10 | 14 | 608 | 20.34 | 20.26 | 36.33 |
| cooperative | 0 | 24.88 | 43.82 | 3040.4 | 21.12 | 2787 | 16 | 21 | 567 | 20.42 | 24.89 | 39.94 |
| cooperative | 1 | 25.25 | 44.16 | 3046.9 | 21.22 | 2793 | 14 | 23 | 553 | 21.11 | 24.62 | 38.72 |
| cooperative | 2 | 23.60 | 42.58 | 3030.5 | 19.92 | 2778 | 20 | 9 | 573 | 18.87 | 24.81 | 39.69 |
| cooperative | 3 | 24.75 | 43.67 | 2988.0 | 20.97 | 2739 | 32 | 22 | 574 | 20.36 | 25.15 | 38.87 |
| cooperative | 4 | 26.65 | 45.81 | 3098.2 | 23.03 | 2840 | 16 | 21 | 552 | 22.52 | 26.58 | 40.72 |
| cooperative | 5 | 26.54 | 45.48 | 3198.5 | 23.49 | 2932 | 17 | 22 | 545 | 22.40 | 24.90 | 41.82 |
| cooperative | 6 | 25.84 | 44.75 | 3001.1 | 21.55 | 2751 | 22 | 9 | 560 | 21.30 | 25.84 | 40.10 |
| cooperative | 7 | 24.55 | 43.43 | 2980.4 | 20.46 | 2732 | 47 | 2 | 574 | 19.81 | 24.20 | 40.51 |
| cooperative | 8 | 26.07 | 45.03 | 3014.2 | 21.82 | 2763 | 31 | 18 | 559 | 21.75 | 27.03 | 38.91 |
| cooperative | 9 | 25.22 | 44.14 | 2990.2 | 20.96 | 2741 | 26 | 10 | 567 | 20.74 | 24.99 | 41.02 |
| cooperative | 10 | 22.54 | 41.49 | 3027.3 | 18.93 | 2775 | 16 | 12 | 583 | 18.02 | 24.32 | 37.38 |
| cooperative | 11 | 24.04 | 42.92 | 3033.8 | 20.11 | 2781 | 37 | 10 | 578 | 19.86 | 24.48 | 38.59 |
| cooperative | 12 | 24.58 | 43.57 | 3010.9 | 20.43 | 2760 | 20 | 16 | 569 | 20.20 | 23.61 | 39.72 |
| cooperative | 13 | 23.32 | 42.39 | 3086.2 | 20.06 | 2829 | 9 | 28 | 562 | 18.57 | 24.90 | 38.20 |
| cooperative | 14 | 24.44 | 43.31 | 3099.3 | 21.08 | 2841 | 8 | 22 | 570 | 19.58 | 24.44 | 41.45 |
| cooperative | 15 | 25.54 | 44.48 | 3042.5 | 21.51 | 2789 | 25 | 15 | 565 | 21.01 | 26.37 | 40.34 |
| cooperative | 16 | 25.54 | 44.52 | 2995.6 | 21.20 | 2746 | 18 | 7 | 559 | 20.83 | 27.43 | 39.64 |
| cooperative | 17 | 23.37 | 42.31 | 3101.5 | 20.23 | 2843 | 27 | 9 | 575 | 18.98 | 25.16 | 37.66 |
| cooperative | 18 | 24.96 | 43.96 | 2992.4 | 20.75 | 2743 | 23 | 9 | 562 | 20.22 | 25.57 | 40.15 |
| cooperative | 19 | 24.46 | 43.43 | 3046.9 | 20.72 | 2793 | 23 | 9 | 564 | 20.45 | 23.69 | 39.05 |
