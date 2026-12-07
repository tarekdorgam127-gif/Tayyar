# Tayyar — Design Notes & Internal Spec Verification

This document locks the 8 internal contract and wiring decisions verified against `docs/TECHNICAL_SPECIFICATION.md` (v2) before implementing simulation modules, along with the Conda environment selection and rejected alternatives.

## 1. Environment & Stack Selection

- **Dependency Management**: Managed reproducibly via `uv` (`pyproject.toml`, `.python-version` pinned to `3.11`, and `uv.lock`), without a `requirements.txt` file.
- **Core Stack**: Python `>= 3.10` (`3.11` locked), `matplotlib >= 3.7`, `pytest >= 7` (dev dependency group), and `ffmpeg` on `PATH` (with `Pillow` GIF fallback).
- **No Unnecessary External Libraries**: Knuth Poisson sampling (`random.Random` + `math.exp`), Dijkstra shortest-path routing (`heapq`), `t = 2.093` CIs, CSV/JSON I/O, and CLI parsing all use the Python standard library.

## 2. Locked Design Resolutions (8 Internal Contract Checks)

### 2.1 `IntersectionAgent` vs `PolicyConfig` & Tick-0 Initialization
- **Contract**: `IntersectionAgent(cfg: AgentConfig, network: Network, policy: Policy, *, policy_cfg: PolicyConfig | None = None)` preserves the positional 3-argument signature in `docs/TECHNICAL_SPECIFICATION.md` §10 while allowing `Simulator` (or callers) to bind `PolicyConfig`. If `policy_cfg` is omitted, default `PolicyConfig` values (`green_min_s=10, green_max_s=45, fixed_green_s=28, k_s_per_vehicle=2.0, w_neighbour=0.5, hysteresis_vehicles=1`) apply.
- **Tick-0 Initialization**: Tick `0` invokes `policy.choose` on `Observation(tick=0, queues=..., state="INIT", state_remaining=0)` and applies the policy's returned `Decision(phase=chosen.phase, green_ticks=chosen.green_ticks, at_tick=-1)`. Under `INIT`, both `FixedPolicy` and `LocalCooperativePolicy` (on empty tick-0 queues) naturally choose `"NS"`, so tick `0` begins in `GREEN_NS` without forcing or discarding the policy's choice and without counting tick-0 init in `switches_total`.

### 2.2 `state_remaining` Countdown & `switches_total` Boundary
- **Invariant**: `state_remaining` counts ticks remaining in the current state *after* the current tick (reaching `0` on the final tick of the state):
  - When `GREEN_<phase>` starts with duration `g` at tick `s`, tick `s` sets `state_remaining = g - 1` and `elapsed = 0`; tick `s + g - 1` reaches `state_remaining = 0` and `elapsed = g - 1`. Crossings are permitted whenever `elapsed >= lost_time_s` (i.e., ticks `s + lost_time_s .. s + g - 1`).
  - On the next tick (`s + g`), step 3 transitions `GREEN_<phase> -> ALL_RED_AFTER_<phase>` with `state_remaining = clearance_s - 1` and `elapsed = 0`.
  - On the final tick of `ALL_RED` (when `state_remaining` reaches `0`), step 3 runs `decide(obs)` and `apply(decision)` stores the pending decision so `state` remains `ALL_RED_AFTER_<phase>` through step 4 and step 6 of that decision tick, then transitions to `GREEN_<chosen>` on tick `t + 1`.
  - **Reference Check (`lost_time_s=3, clearance_s=3, g_ns=12, g_ew=9`)**: `0..11` `GREEN_NS` (`remaining` `11..0`, crossings `3..11`), `12..14` `ALL_RED_AFTER_NS` (`remaining` `2..0`, decision at `14`), `15..23` `GREEN_EW` (`remaining` `8..0`, crossings `18..23`), `24..26` `ALL_RED_AFTER_EW` (`remaining` `2..0`, decision at `26`), `27..38` `GREEN_NS`.
  - **`switches_total`**: Incremented once per intersection on each `GREEN_* -> ALL_RED_*` transition when the transition tick falls inside `[warmup_ticks, ticks - 1]`.

### 2.3 Seeded Poisson Arrival Generation (`random.Random` Only)
- **Implementation**: `ArrivalProcess` iterates OD pairs in sorted `(origin, destination)` order and samples counts using Knuth's exact Poisson algorithm with `lam = rate_vph / 3600.0`:
  - If `lam <= 0.0`, emit `0`.
  - Otherwise compute `limit = math.exp(-lam)`, set `k = 0`, `prod = 1.0`, loop `k += 1; prod *= rng.random()` while `prod > limit`, and emit `k - 1`.
- Since validated `rate_vph <= 3600.0`, `lam <= 1.0`, so `math.exp(-lam) >= 0.3678` (no underflow, exact Poisson distribution, single `random.Random(seed)` shared across zero other modules).

### 2.4 `configs/network_single.json` & Single-Link Route Reconciliation
- `configs/network_single.json` defines `intersections: ["I00"]`, `phases: {"NS": ["N", "S"], "EW": ["E", "W"]}`, 4 entry links (`from: null, to: "I00"`) and 4 exit links (`from: "I00", to: null`) with `travel_ticks: 3`, giving `I00` all 4 approaches and `neighbours("I00") == ()`.
- `load_network` enforces `not (from is None and to is None)` and `to is not None when from is None` per §12. For §20's edge case ("route with a single link"), `Route(origin, destination, (link_id,))` is supported when `next_index == len(route.links)` upon crossing: the vehicle transitions `QUEUED -> IN_TRANSIT` on `route.links[0]` with `remaining = travel_ticks` and transitions `IN_TRANSIT -> EXITED` when `remaining == 0` in step 5b.

### 2.5 Shortest-Path Metric & `feeding_approaches` Orientation
- **Shortest Path**: `load_network` precomputes shortest paths for all reachable `(entry_link, exit_link)` pairs using Dijkstra weighted by `link.travel_ticks` (identical to hop count on uniform internal links), breaking path cost ties deterministically by lexicographic comparison of link ID tuples.
- **`feeding_approaches(intersection, phase)`**: For each sorted neighbour `n` in `network.neighbours(intersection)`, collects approach IDs `f"{n}:{link.direction}"` for internal links from `n` to `intersection` whose `direction` is in `phases[phase]`. Every neighbour key is present in the returned dict (with `()` if `n`'s link into `intersection` belongs to the orthogonal phase).

### 2.6 `animate` Data Flow & Signature
- **Public Signature**: `animate(trace_path: str, out_path: str, *, stride: int = 10, network_path: str = "configs/network_grid2x2.json") -> None` preserves 2-positional-argument compatibility while supporting `--stride`.
- Loads `positions.csv` from `Path(trace_path).with_name("positions.csv")`, raising `FileNotFoundError` naming the expected path if missing.
- Obtains `travel_ticks` per link and grid coordinates from `network_path` (`configs/network_grid2x2.json`), and derives per-approach queue counts at each traced tick from `positions.csv` (`state == "QUEUED"`, mapping entry/internal link to its downstream approach `<link.to>:<link.direction>`).

### 2.7 Zero-Completion `RunSummary` Representation
- When `completed_cars == 0` (or `completed_a == 0`, `completed_b == 0`, `completed_cross == 0`), the corresponding `mean_wait_*_s` / `mean_trip_time_s` field on `RunSummary` holds `math.nan` (checked with `math.isnan`), serialized as `""` (empty string) in `summary.csv` and skipped safely during aggregate/plot calculations, while `throughput_per_hour` is `0.0` (`"0.000000"`).

### 2.8 `results/hypothesis.json` Schema & Presentation Format
- `results/hypothesis.json` stores `h1_pass_vs_fixed`, `h1_pass_vs_local`, `h2_pass_vs_fixed`, `h2_pass_vs_local` as booleans alongside aggregate per-policy statistics, CIs, paired H1 differences, and H2 ratios.
- The presentation deliverable is produced in `docs/presentation.md` paired with `matplotlib`-generated charts in `docs/figures/`, requiring zero additional dependencies.
