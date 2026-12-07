# Tayyar — Planning Specification (`SPEC.md`)

**Scope & Integrity Notice**: This is a planning-only specification for the **Tayyar** multi-agent traffic signal control project in `/home/ae/ME/study/College/3rd-Year/sem1/Intro_to_Algorithms/projects/Tayyar`. No repository source, config, test, or result files have been created or modified (only `.git/` and `README.md` exist at commit `9199dd7` on `main`), no simulations have been executed, and no Conda environments have been created or altered.

---

## 1. Non-Negotiable Constraints (from `ORIGINAL_REQUEST.md` & `README.md`)

1. **Planning-only execution for this stage**: Do not create `src/tayyar/*`, `tests/*`, `configs/*`, run simulations, or create/modify any Conda environment during planning.
2. **Direct inspection only**: All Conda environment and workspace claims must come from direct read-only inspection (verified below).
3. **Analytical breakdown, not verbatim copying**: Dissect architecture, data contracts, dependencies, invariants, and checkpoints rather than copying `README.md` prose.
4. **No unmotivated external dependencies**: Do not add external libraries or tools beyond `README.md` (`Python >= 3.10`, `setuptools >= 68`, `wheel`, `matplotlib >= 3.7`, `pytest >= 7`, `ffmpeg`/Pillow) unless a concrete, documented specification gap requires one.
5. **Strictly sequential 5–6 step plan**: Zero parallel tracks; every step must define its input prerequisite, concrete deliverables, pause/resume checkpoint, and at least one objective verification command.
6. **Scientific & determinism integrity**: All three policies (`fixed`, `local`, `cooperative`) must receive identical arrival streams per seed; H1 and H2 must both be evaluated and reported honestly (including failures); out-of-scope v1 confounders (dynamic rerouting, lane changing, spillback, central controllers, RL) remain excluded.

---

## 2. Architecture & Design Breakdown

### 2.1 Research Motivation, Scope Boundaries, and Hypotheses
- **Problem Model**: A 2x2 grid of four signalised intersections (`I00`, `I01`, `I10`, `I11`) forming two parallel E-W corridors (Corridor A row 0 = busy; Corridor B row 1 = light) connected by two N-S cross streets (Cross Street 0 col 0; Cross Street 1 col 1). A linear corridor cannot represent cross-corridor spillover/redistribution (`L:W0-I00` -> `L:I11-E1`), making the 2x2 grid the minimal valid research topology.
- **Explicit v1 Exclusions**: Fixed OD routes (no dynamic vehicle rerouting, which would confound signal-control comparisons), single lane per approach (no lane changing), unbounded integer queues (no spillback/capacity blocking), no pedestrians, no central coordinator, and no RL.
- **Hypotheses**:
  - **H1 (Network Wait Reduction)**: Cooperative control reduces network-wide `mean_wait_s` vs `fixed` (primary) and vs `local` (secondary) on identical demand and seed sets (`seeds = 0..19`). Evaluated via paired differences `d_s = policy_mean_wait_s - baseline_mean_wait_s`; passes iff the 95% CI upper bound (`mean(d) + 2.093 * sd(d) / sqrt(20)`) is `< 0`.
  - **H2 (Light-Corridor Non-Degradation Guard)**: Cooperative control does not buy Corridor A gains by starving Corridor B. Evaluated via the 20-seed mean ratio: `mean(coop.mean_wait_b_s) <= mean(baseline.mean_wait_b_s) * (1 + h2_tolerance_pct / 100)` (default `h2_tolerance_pct = 5.0`), checked against `fixed` (primary) and `local` (secondary). Both H1 and H2 verdicts are reported independently even if H1 passes and H2 fails.

### 2.2 Network Topology, Approaches, and Routing
- **Graph Entities**:
  - **4 Intersections**: `I00`, `I01`, `I10`, `I11`.
  - **24 Directed Links**:
    - 8 internal bidirectional pairs (`travel_ticks = 12` in default config): `L:I00-I01` (E), `L:I01-I00` (W), `L:I10-I11` (E), `L:I11-I10` (W), `L:I00-I10` (S), `L:I10-I00` (N), `L:I01-I11` (S), `L:I11-I01` (N).
    - 8 entry boundary links (`from = null`, `travel_ticks = 6`): Corridor A (`L:W0-I00` E, `L:E0-I01` W), Corridor B (`L:W1-I10` E, `L:E1-I11` W), Cross 0 (`L:N0-I00` S, `L:S0-I10` N), Cross 1 (`L:N1-I01` S, `L:S1-I11` N).
    - 8 exit boundary links (`to = null`, `travel_ticks = 6`): symmetric counterparts (`L:I00-W0`, `L:I01-E0`, `L:I10-W1`, `L:I11-E1`, `L:I00-N0`, `L:I10-S0`, `L:I01-N1`, `L:I11-S1`).
  - **16 Approaches**: `<intersection>:<direction>` where `<direction>` is the travel direction of vehicles arriving at that approach (e.g., `I00:E` is fed by incoming link `L:W0-I00`). Each approach is fed by exactly one incoming link.
  - **Phases**: `NS` serves `{N, S}` approaches; `EW` serves `{E, W}` approaches. Right, left, and straight movements from a served approach are all permitted during its green phase.
  - **`Network.feeding_approaches(i, p)`**: For each sorted neighbour `n` of intersection `i`, returns a tuple of approach IDs at `n` whose outgoing internal link feeds one of the approaches served by phase `p` at `i`. Never returns link IDs.
  - **Precomputed Routing**: One shortest path per origin-destination pair over the directed link graph, breaking ties deterministically by lexicographic link ID.

### 2.3 Vehicle Lifecycle & Service Discipline
- **States**: `QUEUED` (at an approach stop line, FIFO position `0 = head`), `IN_TRANSIT` (on a link with `remaining > 0`), `EXITED` (terminal; `exited_tick` recorded). Crossing is an instantaneous transition (`QUEUED -> IN_TRANSIT`) in sub-step 5a, not a state.
- **Timing Invariants**:
  - Vehicles arriving in tick `t` (step 5c) or joining a downstream queue upon link completion in tick `t` (step 5b) **cannot** cross in tick `t` because 5a precedes 5b and 5c. Earliest crossing is `t + 1` (minimum queue wait = 1 tick).
  - A vehicle entering `IN_TRANSIT` in step 5a of tick `t` with `remaining = travel_ticks` is **exempt** from step 5b's decrement on tick `t`. Thus, `travel_ticks = 3` reaches `remaining == 0` at step 5b of tick `t + 3`.
  - **Service counter per approach**: At start of step 5a, any positive counter decrements by 1. Crossing occurs only if `counter == 0`, the approach's phase is green, and `lost_time_s` has elapsed. Upon crossing, `counter` resets to `service_ticks_per_vehicle - 1` (at default `1`, 1 vehicle/tick/served approach).

### 2.4 Signal State Machine & Exact 7-Phase Tick Order
- **Signal States**: `GREEN_NS` -> `ALL_RED_AFTER_NS` -> `GREEN_EW` -> `ALL_RED_AFTER_EW` (always traversing `ALL_RED_AFTER_<prev>` for `clearance_s` ticks even when the same phase is kept on adaptive policies; `fixed` strictly alternates).
- **Phase Timing**:
  - Green starting at tick `s` with duration `g` spans `s .. s + g - 1`. Lost time spans `s .. s + lost_time_s - 1`; crossings are allowed on `s + lost_time_s .. s + g - 1`.
  - `ALL_RED` spans `clearance_s` ticks; the decision occurs on the last tick of `ALL_RED` and takes effect on the next tick (`t + 1`).
  - Tick `0` initializes in `GREEN_NS` with duration computed from the tick-0 snapshot as if decided at tick `-1`.
  - Reference timeline (`lost_time_s=3, clearance_s=3, g_ns=12, g_ew=9`): `0..11 GREEN_NS` (cross `3..11`), `12..14 ALL_RED_AFTER_NS` (decide at `14`), `15..23 GREEN_EW` (cross `18..23`), `24..26 ALL_RED_AFTER_EW` (decide at `26`), `27..38 GREEN_NS` (cross `30..38`).
- **`Simulator.step(t)` Exact Sequence**:
  1. **Deliver**: `MessageBus.deliver(t)` delivers messages stamped `t - message_delay_ticks` to recipients in sorted agent order, preserving send order.
  2. **Sense**: Each agent captures pre-movement queue lengths of its own approaches (`Observation`).
  3. **Decide**: Agents on the final tick of `ALL_RED` execute the decision sequence (§2.5); others decrement remaining ticks.
  4. **Act**: Agents expose active signal state/served approaches for tick `t`.
  5. **Move**:
     - `5a`: Decrement service counters; cross head vehicle on served approaches in sorted `approach_id` order.
     - `5b`: Decrement `remaining` for vehicles already `IN_TRANSIT` prior to tick `t`'s 5a; move `remaining == 0` vehicles on internal links to downstream `QUEUED` and on exit links to `EXITED`.
     - `5c`: Generate Poisson arrivals for tick `t` via `ArrivalProcess` and append to entry queues.
  6. **Send**: Each agent emits one `Message` per neighbour stamped `t`, carrying step-2 `queues` and step-4 `state`/`state_remaining`.
  7. **Record**: Increment `stopped_ticks` for all currently `QUEUED` vehicles, record tick metrics and `trace.csv` row (plus `positions.csv` if `--trace-vehicles`), and assert mass balance `N_entered == N_exited + N_queued + N_in_transit`.

### 2.5 Decision Formulas, Rounding, and Hysteresis
- **Pressure**:
  $$\text{pressure}(p) = \sum_{a \in \text{approaches\_of}(i, p)} \text{own}[a] + w_{\text{eff}} \sum_{n \in \text{neighbours}(i)} \sum_{a \in \text{feeding\_approaches}(i, p)[n]} \text{view}[n].\text{queues}[a]$$
  where $w_{\text{eff}} = 0.0$ for `fixed`/`local`, $w_{\text{eff}} = w_{\text{neighbour}}$ for `cooperative`, and stale neighbours (`t - v.tick > stale_after_ticks`) contribute `0`.
- **Phase Selection (Hysteresis)**: Switch to `other` iff `pressure(other) - pressure(current) > hysteresis_vehicles` (strict `>`); equality keeps `current`.
- **Green Duration & Rounding**:
  $$\text{green\_ticks} = \text{clip}\big(\lfloor \text{green\_min\_s} + k_{\text{s\_per\_vehicle}} \cdot \text{pressure}(\text{chosen}) + 0.5 \rfloor,\; \text{green\_min\_s},\; \text{green\_max\_s}\big)$$
  Uses `math.floor(x + 0.5)` (`round_half_up`), explicitly forbidding Python's banker's rounding `round()`.
- **Verified Numeric Vectors** (`w_eff=0, hysteresis=1, k=2.0, min=10, max=45`):
  - `(NS=10, EW=5, cur=NS) -> NS, 30`; `(5, 10, NS) -> EW, 30`; `(10, 10, NS) -> NS, 30`; `(10, 11, NS) -> NS, 30`; `(10, 12, NS) -> EW, 34`; `(3, 3, EW) -> EW, 16`; `(0, 0, EW) -> EW, 10`.
  - Cooperative (`w_neighbour=0.5`, own `NS=6`, feeding neighbour `8`) -> `pressure(NS) = 10.0 -> green_ticks = 30`.

### 2.6 Determinism Rules (D1–D8)
- **D1–D2**: Single `random.Random(seed)` owned by `Simulator` and passed solely to `ArrivalProcess`. Zero `random`, `time`, `os.urandom`, `uuid`, or order-dependent `set` iteration in agents, policies, messages, or metrics.
- **D3**: Arrivals happen in step 5c after step 3 decisions, guaranteeing identical arrival streams across all policies for a given seed.
- **D4–D5**: Sorted iteration everywhere (`agent_id`, `approach_id`, `link_id`); lexicographic link-id tie-breaking for routes; step-1 FIFO message delivery before step-2 sensing.
- **D6–D8**: Integer counters, `%.6f` float serialization, per-tick mass balance check (`MassBalanceError` on failure), and byte-identical `summary.csv`, `cars.csv`, `queues.csv`, `trace.csv` across reruns.

### 2.7 Message Schema, Staleness & 9-Step Validation
- **Payload**: `{tick: int>=0, sender: str, recipient: str, queues: dict[str, int>=0], state: str, state_remaining: int>=0}`.
- **Staleness**: View accepted while `t - v.tick <= stale_after_ticks` (default 5: `t - 5` used, `t - 6` ignored).
- **Ordered Validation Pipeline (first match wins)**:
  1. Missing required field -> fatal `MessageError`.
  2. Wrong field/value type (e.g., bool/float instead of int) -> fatal `MessageError`.
  3. Negative queue length -> fatal `MessageError`.
  4. `sender` not in network intersections -> fatal `MessageError`.
  5. `sender` not a neighbour of recipient -> drop + log once per sender.
  6. `tick > current_tick` -> drop + log once per sender (checked before #7).
  7. `tick <= stored_view.tick` (duplicate/older) -> drop + debug log.
  8. Unknown approach ID in `queues` -> ignore that key + log once per `(sender, approach)`.
  9. `state` not in `{GREEN_NS, ALL_RED_AFTER_NS, GREEN_EW, ALL_RED_AFTER_EW}` -> drop + log once per sender.

### 2.8 Module Contracts, Public Types, and Policies
- **Public Dataclasses (`README.md` §10)**:
  - Frozen: `Approach`, `Link`, `Route`, `Network`, `Observation`, `NeighbourView`, `Decision`, `Message`, `AgentConfig`, `PolicyConfig`, `SimConfig`, `CarRecord`, `ExperimentConfig`, `RunSummary`, `RunResult`.
  - Mutable: `Car` (`id`, `route`, `entered_tick`, `exited_tick`, `stopped_ticks`, `state`, `link`, `remaining`, `next_index`).
- **`Policy` Protocol**: `name: str` and pure `choose(obs, neighbours, network, cfg) -> Decision` returning `green_ticks` within `[green_min_s, green_max_s]` with zero side effects or argument mutation.
- **Policies**:
  - `fixed`: alternates `NS` and `EW`, always returns `fixed_green_s`, ignores queues/hysteresis/neighbours.
  - `local` & `cooperative`: parameterized single logic (`w_eff = 0.0` vs `w_eff = w_neighbour`). Equivalence at `w_neighbour = 0.0` validates shared wiring; non-zero neighbour-queue tests validate cooperative actuation.
- **Package Structure**: `src/tayyar/{__init__, __main__, config, network, agent, policies, messages, bus, arrivals, simulator, metrics, animate, cli}.py`, `experiments/{run_comparison, plot_results}.py`, `configs/*.json`, `tests/test_*.py` (12 test files), `results/reference/summary.csv`, `docs/{design_notes, findings}.md`, `TODO.md`.

### 2.9 Metrics, Bucket Attribution, Statistics & Outputs
- **Measured Window**: `warmup_ticks .. ticks - 1` (`measured_ticks = ticks - warmup_ticks`). Vehicles qualify via `warmup_ticks <= exited_tick <= ticks - 1`; `stopped_ticks` accumulates from entry.
- **Corridor Buckets (by entry link)**:
  - `A`: `L:W0-I00`, `L:E0-I01`.
  - `B`: `L:W1-I10`, `L:E1-I11`.
  - `cross`: `L:N0-I00`, `L:S0-I10`, `L:N1-I01`, `L:S1-I11`.
- **CSV Outputs**: `summary.csv` (17 cols, 1 row/policy/seed), `cars.csv`, `queues.csv` (tick `ticks - 1`), `trace.csv` (per intersection per tick), `positions.csv` (live vehicles per tick when `--trace-vehicles` or `compare` seed 7).
- **Statistics (`n = 20`, `t = 2.093`)**: Per-policy mean, 95% CI (`mean +/- 2.093 * sd / sqrt(20)`), relative improvement vs `fixed`, paired H1 difference CI (`d_s`), H2 ratio check (`<= 1 + h2_tolerance_pct / 100`), plus `results/hypothesis.json` booleans (`h1_pass_vs_fixed`, `h1_pass_vs_local`, `h2_pass_vs_fixed`, `h2_pass_vs_local`).

### 2.10 Milestones (M0–M6) & Edge Cases
- **Milestone Dependency Chain**: `M0` (packaging/CLI/config) -> `M1` (network/arrivals/movement/mass-balance) -> `M2` (signal state machine/phase selection/hysteresis) -> `M3` (bus/messages/staleness/cooperative & `w=0` equivalence) -> `M4` (metrics/warm-up/CSV/determinism) -> `M5` (60-run comparison/aggregation/H1+H2) -> `M6` (animation/reference summary/findings report/presentation).
- **Critical Edge Cases (§20)**: Empty queue runs full green (no early gap-out); saturated queues grow unbounded; silent neighbours go stale cleanly; `completed_cars == 0` yields empty `mean_wait_s` and `0.000000` throughput without `ZeroDivisionError`; mid-green end truncates cleanly at `ticks - 1`; arrivals/in-transit at `ticks - 1` populate `cars_left_queued` / `cars_left_in_transit`; non-neighbour/duplicate/out-of-order/future messages drop safely; single-link route supported cleanly.

---

## 3. External Research & Specification Gap Assessment

### 3.1 Is External Research Needed?
**No external research beyond `README.md` is required.** `README.md` (specification v2) already completely defines the research problem, hypotheses, 2x2 grid topology, discrete-tick signal/vehicle mechanics, exact pressure/rounding/hysteresis formulas, message protocol and 9-step validation order, all 16 public dataclasses, module APIs, CSV schemas, statistical formulas (`n=20, t=2.093`), milestones, and 25+ test matrix properties. Adding external algorithms (e.g., max-pressure variants, RL, dynamic rerouting) would violate the v1 scope boundaries and confound the controlled comparison.

### 3.2 Internal Specification & Contract Checks for Step 1
Instead of external research, **Step 1 must verify and lock down 8 concrete internal contract details** before any simulation code is written, documenting the choices in `docs/design_notes.md`:

1. **`IntersectionAgent` vs `PolicyConfig` & Tick-0 Initialization Wiring**:
   - *Gap*: `IntersectionAgent(cfg: AgentConfig, network: Network, policy: Policy)` does not take `PolicyConfig`, whereas `Policy.choose(obs, neighbours, network, cfg: PolicyConfig)` requires it, and tick `0` starts in `GREEN_NS` using a decision as if taken at tick `-1`.
   - *Resolution to verify*: Bind `PolicyConfig` cleanly (e.g., passed into `IntersectionAgent` via optional kwarg or bound on the `Policy` object / `Simulator` wiring while keeping `IntersectionAgent(cfg, network, policy)` and `Policy.choose(..., cfg: PolicyConfig)` intact); initialize tick-0 `GREEN_NS` inside `Simulator` at tick 0 using the step-2 snapshot without falsely counting tick-0 init as a `GREEN -> ALL_RED` switch in `switches_total`.
2. **State `state_remaining` Countdown & `switches_total` Boundary**:
   - *Gap*: Verify exact integer values of `state_remaining` on each tick so `GREEN_NS` of duration `12` spans `0..11`, `ALL_RED_AFTER_NS` spans `12..14`, and decision occurs at `14`.
   - *Resolution to verify*: Lock exact decrement-vs-transition invariant for `Message.state_remaining`, `trace.csv`, and `switches_total` (incremented only on `GREEN_* -> ALL_RED_*` transition when the transition tick falls in `[warmup_ticks, ticks - 1]`).
3. **Seeded Poisson Arrival Generation (`random.Random` only)**:
   - *Gap*: `pyproject.toml` lists no `numpy`/`scipy`.
   - *Resolution to verify*: Use Knuth's exact Poisson algorithm (`L = math.exp(-lam)`, `k = 0`, `p = 1.0`, loop `k += 1; p *= rng.random()` while `p > L`, returning `k - 1`) over sorted `(origin, destination)` pairs with `lam = rate_vph / 3600.0` (short-circuiting `lam == 0.0 -> 0`). Since `rate_vph <= 3600`, `lam <= 1.0`, so Knuth's loop is fast, exact, and avoids `exp(-lam)` underflow.
4. **`configs/network_single.json` Schema & Single-Link Route Reconciliation**:
   - *Gap*: `network_single.json` is referenced in §16 and M1 (`test_movement.py`) without an inline JSON example; §12 validation says `links[].to` is not null when `from` is null, whereas §20 mentions a "route with a single link: a vehicle entering and exiting on the same boundary link exits after `travel_ticks`; supported by the loader, not used by the default demand."
   - *Resolution to verify*: Define `configs/network_single.json` (`intersections: ["I00"]`, `phases`, 4 entry + 4 exit links so `I00` has all 4 approaches and `neighbours("I00") == ()`). Reconcile §12 vs §20 in `load_network`: reject `from=None and to=None` per §10, and support single-link `Route(origin, destination, (link_id,))` traversal cleanly in `Simulator`.
5. **Shortest-Path Metric & `feeding_approaches` Mapping**:
   - *Gap*: §2.2 specifies "one shortest path per non-zero origin-destination pair over the directed link graph, ties broken by link id in lexicographic order", while `load_network(path: str) -> Network` takes no demand file.
   - *Resolution to verify*: `load_network` precomputes shortest paths for all reachable `(entry_link, exit_link)` pairs. Confirm edge weight convention (hop count vs `travel_ticks` sum — identical on uniform `travel_ticks=12` internal links; Dijkstra on `travel_ticks` with lexicographic link-id tuple tie-breaking generalizes cleanly and should be documented in `docs/design_notes.md`). Also confirm `feeding_approaches(i, p)` geometric rule: each tuple in the 2x2 grid holds the single approach at neighbour `n` aligned with the outgoing link from `n` into `i` (e.g., `I00:E` feeds `L:I00-I01` -> `I01:E`).
6. **`animate` Data Flow (`positions.csv` + `travel_ticks` + Signature)**:
   - *Gap*: `positions.csv` columns (`policy,seed,tick,car_id,link,remaining,state`) omit `travel_ticks`, while §21 positions dots at `(travel_ticks - remaining) / travel_ticks`, and `animate(trace_path: str, out_path: str)` has a 2-arg public signature while CLI supports `--stride`.
   - *Resolution to verify*: Keep `animate(trace_path: str, out_path: str, *, stride: int = 10, network_path: str = "configs/network_grid2x2.json") -> None` compatible with 2-arg calls while supporting `--stride` and loading `travel_ticks`/grid layout from `configs/network_grid2x2.json`. Missing sibling `positions.csv` raises `FileNotFoundError` naming the expected path.
7. **Empty-Completion CSV Formatting vs `RunSummary` Types**:
   - *Gap*: §20 states `completed_cars = 0` gives empty `mean_wait_s` and `0.000000` throughput, whereas `RunSummary` types `mean_wait_s` as `float`.
   - *Resolution to verify*: Define exact `RunSummary` representation (e.g., `math.nan` or `None` serialized as `""` when `completed_* == 0`) so `summary.csv` matches §20 and `experiments/plot_results.py` handles zero-completion buckets safely.
8. **`results/hypothesis.json` Schema & Presentation Deliverable Format**:
   - *Gap*: §18 specifies `h1_pass_vs_fixed`, `h1_pass_vs_local`, `h2_pass_vs_fixed`, `h2_pass_vs_local` as booleans in `results/hypothesis.json`, and Deliverables lists "A presentation that opens with the motivation above" without specifying `.md`/`.html`/`.pdf`/`.pptx`.
   - *Resolution to verify*: Lock `hypothesis.json` schema (booleans + CIs/ratios) and produce the presentation as a dependency-free Markdown/HTML slide deck (`docs/presentation.md`) paired with `matplotlib`-rendered comparison plots (`docs/figures/`), requiring **zero** external packages beyond `README.md`.

---

## 4. Tech Stack & Read-Only Conda Environment Audit

### 4.1 Required Tech Stack (from `README.md`)
| Requirement | Specification in `README.md` | Role in Tayyar |
| --- | --- | --- |
| Python | `>= 3.10` | Runtime, stdlib (`random`, `math`, `csv`, `json`, `argparse`, `dataclasses`, `pathlib`, `logging`, `typing`) |
| Build backend | `setuptools >= 68`, `wheel` | PEP 517 editable install (`src/` layout via `pyproject.toml`) |
| Visualization | `matplotlib >= 3.7` | `animate` subcommand (`FuncAnimation`) and comparison plots |
| Video / GIF export | `ffmpeg` on `PATH` (primary) + `Pillow` (fallback) | `FFMpegWriter` for `.mp4`, `PillowWriter` for `.gif` |
| Testing | `pytest >= 7` | Unit, integration, determinism, statistical, and hypothesis tests |

**Zero-Extra-Library Justification**: No external packages beyond `README.md` are warranted. Knuth Poisson sampling (`random.Random` + `math.exp`), directed graph shortest paths (BFS/Dijkstra), `t = 2.093` CIs (`math.sqrt`), CSV/JSON I/O, and CLI parsing are trivially and deterministically handled by the Python standard library.

### 4.2 Read-Only Audit of Local Conda Environments & System Tools
Directly observed system binary: `/usr/bin/ffmpeg` (`ffmpeg version 8.0.1-3ubuntu2`).  
Directly observed Conda environments (`conda env list`):

| Environment | Path | Python | Observed Key Packages | Inferred Purpose / Usage | Tayyar Suitability Verdict |
| --- | --- | --- | --- | --- | --- |
| `base` | `/home/ae/miniconda3` | `3.13.13` | 144 pkgs: `conda 26.3.2`, `conda-libmamba-solver`, `pip 26.0.1`, `setuptools 82.0.1`, `wheel 0.46.3`, `requests 2.33.1`, `httpx 0.28.1`, `python-dotenv 1.2.1` | Base Conda package manager & solver | **Unsuitable** — missing `matplotlib`, `pillow`, and `pytest` |
| `cv-cad` | `/home/ae/miniconda3/envs/cv-cad` | `3.11.16` | 72 pkgs: `ezdxf 1.4.4`, `opencv-python 5.0.0.93`, `opencv-contrib-python 5.0.0.93`, `matplotlib 3.11.2`, `pillow 12.3.0`, `numpy 2.4.6`, `scipy 1.17.1`, `ipykernel 7.4.0`, `setuptools 83.0.0`, `wheel 0.47.0` | Computer vision & DXF/CAD geometry processing | **Unsuitable** — missing `pytest` |
| `main` | `/home/ae/miniconda3/envs/main` | `3.11.15` | 389 pkgs: `pytest 9.1.1`, `matplotlib 3.10.9` (conda-forge `matplotlib-base` despite `3.11.0` pypi metadata entry), `pillow 12.3.0`, env-local `ffmpeg 8.0.1`, `setuptools 81.0.0`, `wheel 0.47.0`, `torch 2.4.1+cu121`, `opencv 4.13.0`, `pandas 3.0.3`, `scipy 1.17.1`, `scikit-learn 1.9.0`, `plotly 6.8.0`, `seaborn 0.13.2`, `python-pptx 1.0.2`, `jupyter 1.1.1` | General-purpose ML, data science & notebook workspace | **Suitable (Fallback only)** — meets all requirements (`FFMpegWriter` & `PillowWriter` available), but carries 389 packages and a pip/conda `matplotlib` (`3.11.0` vs `3.10.9`) metadata discrepancy |
| `rag` | `/home/ae/miniconda3/envs/rag` | `3.11.15` | 482 pkgs: `langchain`, `chromadb 1.5.9`, `openai 2.53.0`, `fastapi 0.141.1`, `streamlit 1.61.1`, `transformers 4.46.3`, `torch 2.5.1+cu121`, `matplotlib 3.11.1`, `pillow 12.3.0`, `pandas 3.0.5`, `setuptools 84.0.0`, `wheel 0.47.0` | LLM / RAG / web API & Streamlit app development | **Unsuitable** — missing `pytest` |
| `scientific-visualization` | `/home/ae/miniconda3/envs/scientific-visualization` | `3.11.15` | 85 pkgs: `matplotlib 3.11.1`, `pillow 12.3.0`, `pytest 9.1.1`, `setuptools 83.0.0`, `wheel 0.47.0`, `numpy 2.4.6`, `scipy 1.17.1`, `scikit-learn 1.9.0`, `opencv-contrib-python 5.0.0.93`, `mediapipe 1.0.1`, `panda3d 1.10.16`, `ipykernel 7.4.0`; uses `/usr/bin/ffmpeg` (`FFMpegWriter.isAvailable() == True`, `PillowWriter.isAvailable() == True`) | Scientific plotting, animation & 3D/CV visualization | **Recommended Primary** — meets every `README.md` constraint cleanly with zero pip/conda `matplotlib` collision |
| `scraping` | `/home/ae/miniconda3/envs/scraping` | `3.11.15` | 105 pkgs: `selenium 4.47.0`, `beautifulsoup4 4.15.0`, `lxml 6.1.2`, `pandas 3.0.5`, `numpy 2.4.6`, `requests 2.34.2`, `setuptools 84.0.0`, `wheel 0.48.0` | Web scraping & HTML/XML parsing | **Unsuitable** — missing `matplotlib`, `pillow`, and `pytest` |

### 4.3 Recommended Environment & Offline Editable Install Note
- **Primary Choice**: `scientific-visualization` (`/home/ae/miniconda3/envs/scientific-visualization`).
- **Fallback Choice**: `main` (`/home/ae/miniconda3/envs/main`).
- **Editable Install Consideration**: Because `setuptools >= 68` and `wheel` are already installed in `scientific-visualization`, use `python -m pip install --no-build-isolation --no-deps -e .` instead of `pip install -e ".[dev]"` if working offline or without PyPI access, avoiding build-isolation network calls while keeping `src/tayyar` editable on `sys.path`.

---

## 5. Strictly Sequential 6-Step Execution Plan

No parallel tracks exist; Step $k$ begins only after Step $k-1$'s checkpoint is persisted and its verification command exits `0`.

### Step 1: Specification Gap Resolution, Environment Selection & M0 Packaging/Config Baseline
- **Input Prerequisite**: Clean `main` repository containing `README.md`; read-only Conda audit (§4.2) identifying `scientific-visualization` as primary.
- **Concrete Deliverables**:
  - `docs/design_notes.md` (locking resolutions to all 8 internal spec checks in §3.2)
  - `.gitignore`, `pyproject.toml`, `TODO.md`
  - `configs/network_grid2x2.json`, `configs/network_single.json`, `configs/demand_busy_corridor.json`, `configs/experiment_default.json`
  - `src/tayyar/{__init__.py, __main__.py, config.py, cli.py}` (M0 `run`/`compare`/`animate` subcommand stub + config loaders & validation)
  - `tests/test_config.py`
  - Editable install inside `scientific-visualization` (`--no-build-isolation --no-deps -e .`)
- **Pause/Resume Checkpoint**: Update `TODO.md` (Step 1 / M0 complete, next = Step 2), commit on a working branch (`git commit`).
- **Verification Commands**:
  ```bash
  conda run -n scientific-visualization python -m pip install --no-build-isolation --no-deps -e .
  conda run -n scientific-visualization python -c "import tayyar; print(tayyar.__file__)"
  conda run -n scientific-visualization tayyar --help
  conda run -n scientific-visualization python -m tayyar.cli --help
  test -s docs/design_notes.md && test -s configs/network_single.json && test -s configs/network_grid2x2.json
  conda run -n scientific-visualization pytest -q tests/test_config.py
  ```
  *Pass criteria*: All commands exit `0`; both `tayyar --help` (console script entrypoint per §16.1) and `python -m tayyar.cli --help` list `run`, `compare`, `animate`; `docs/design_notes.md`, `configs/network_single.json`, and `configs/network_grid2x2.json` exist and are non-empty; `test_config.py` validates `configs/*.json` and verifies every fatal validation rule from §12 raises an error naming the offending key.

### Step 2: Topology, Seeded Arrivals, Vehicle Lifecycle & Core Recorder Types (M1)
- **Input Prerequisite**: Step 1 committed; `test_config.py` passing; `docs/design_notes.md` locked.
- **Concrete Deliverables**:
  - `src/tayyar/network.py` (dataclasses `Approach`, `Link`, `Route`, `Network`; `load_network`; sorted `neighbours`, `approaches_of`, `feeding_approaches`; shortest-path routing with lexicographic link-id tie-break)
  - `src/tayyar/arrivals.py` (`ArrivalProcess` using single `random.Random` & Knuth Poisson over sorted OD pairs)
  - `src/tayyar/metrics.py` (core public types & recorder interface needed by `Simulator`: `CarRecord`, `RunSummary`, `MetricsRecorder` with `record_arrival`, `record_exit`, `record_tick`, `summary`, and step-7 mass balance check)
  - `src/tayyar/simulator.py` (M1 core: `Car`, `SimConfig`, `RunResult`, step 5a/5b/5c vehicle lifecycle, service counter, step-7 mass balance check raising `MassBalanceError`)
  - `tests/test_network.py`, `tests/test_arrivals.py`, `tests/test_movement.py`
- **Pause/Resume Checkpoint**: Update `TODO.md` (Step 2 / M1 complete, next = Step 3), `git commit`.
- **Verification Commands**:
  ```bash
  conda run -n scientific-visualization pytest -q tests/test_config.py tests/test_network.py tests/test_arrivals.py tests/test_movement.py
  ```
  *Pass criteria*: Exits `0`; crossing at `t` on `travel_ticks = 3` link queues at `t + 3`; tick-0 arrival is unserved at tick `0`; 600-tick run preserves `N_entered == N_exited + N_queued + N_in_transit` on every tick and returns valid `RunResult`; 3600-tick OD arrival counts fall within 4 SDs.

### Step 3: Signal State Machine, Message Bus & Control Policies (M2 + M3 Core)
- **Input Prerequisite**: Step 2 committed; all M1 tests passing.
- **Concrete Deliverables**:
  - `src/tayyar/messages.py` (`Message`, `MessageError`, `to_json`/`from_json`, 9-step ordered validation)
  - `src/tayyar/bus.py` (`MessageBus` delayed FIFO delivery in sorted recipient order)
  - `src/tayyar/policies.py` (`Policy` Protocol, `FixedPolicy`, `LocalCooperativePolicy` implementing `local` and `cooperative` with `math.floor(x + 0.5)`, hysteresis `>`, `[green_min_s, green_max_s]` clipping)
  - `src/tayyar/agent.py` (`IntersectionAgent` 4-state machine, `lost_time_s`, `clearance_s`, tick-0 initial green, staleness bound `<= stale_after_ticks`, `observe`/`receive`/`decide`/`apply`/`outbox`/`stale_neighbours`)
  - `src/tayyar/metrics.py` (wire `switches_total` counting on `GREEN_* -> ALL_RED_*` transitions inside measured window into `MetricsRecorder` & `RunSummary`)
  - `src/tayyar/simulator.py` (full 7-step tick loop integrating `MessageBus`, `IntersectionAgent`, and `MetricsRecorder`)
  - `tests/test_signals.py`, `tests/test_phase_selection.py`, `tests/test_messages.py`, `tests/test_policies.py`
- **Pause/Resume Checkpoint**: Update `TODO.md` (Step 3 / M2+M3 core complete, next = Step 4), `git commit`.
- **Verification Commands**:
  ```bash
  conda run -n scientific-visualization pytest -q tests/test_signals.py tests/test_phase_selection.py tests/test_messages.py tests/test_policies.py
  ```
  *Pass criteria*: Exits `0`; §5 numeric timeline reproduced exactly and `switches_total` matches cycle count; all 7 §8.1 vectors pass under both starting phases; `round_half_up(2.5) == 3`; staleness `t - 5` kept vs `t - 6` dropped; 1000-observation purity/bounds test passes; non-zero `w_neighbour` increases green exclusively for fed phase; `w_neighbour = 0.0` matches `local` in memory.

### Step 4: Full Metrics Serialization, `run` CLI, `w=0` CSV Equivalence & Determinism (M3 CLI + M4)
- **Input Prerequisite**: Step 3 committed; M2/M3 unit test suites passing.
- **Concrete Deliverables**:
  - `src/tayyar/metrics.py` (complete warm-up window `[warmup_ticks, ticks - 1]` filtering, entry-link corridor buckets `A`/`B`/`cross`, edge-case formatting for zero completed cars, and CSV writers `write_summary`, `write_cars`, `write_queues`, `trace.csv`, `positions.csv`)
  - `src/tayyar/cli.py` (full `run` subcommand supporting `--experiment`, `--network`, `--demand`, `--policy`, `--seed`, `--out`, `--w-neighbour`, `--ticks`, `--warmup-ticks`, `--trace-vehicles`)
  - `tests/test_metrics.py`, `tests/test_determinism.py`
- **Pause/Resume Checkpoint**: Update `TODO.md` (Step 4 / M3+M4 complete, next = Step 5), `git commit`.
- **Verification Commands**:
  ```bash
  conda run -n scientific-visualization pytest -q tests/test_signals.py tests/test_policies.py tests/test_metrics.py tests/test_determinism.py
  conda run -n scientific-visualization tayyar run --network configs/network_grid2x2.json --demand configs/demand_busy_corridor.json --policy local --seed 1 --out /tmp/tayyar_a
  conda run -n scientific-visualization tayyar run --network configs/network_grid2x2.json --demand configs/demand_busy_corridor.json --policy cooperative --w-neighbour 0.0 --seed 1 --out /tmp/tayyar_b
  conda run -n scientific-visualization python -c "import csv; rd = lambda p: [r[1:] for r in csv.reader(open(p))]; assert all(rd(f'/tmp/tayyar_a/{n}') == rd(f'/tmp/tayyar_b/{n}') for n in ('summary.csv','cars.csv','queues.csv','trace.csv'))"
  ```
  *Pass criteria*: Exits `0`; hand-computed metrics and warm-up boundaries match; two runs of same seed produce byte-identical CSVs (`cmp` clean); `local` vs `cooperative --w-neighbour 0.0` match both in-memory (`test_policies.py`) and across all 4 exported CSVs once the `policy` column is dropped.

### Step 5: 60-Run Comparison, Statistical Aggregation & Hypothesis Evaluation (M5)
- **Input Prerequisite**: Step 4 committed; `tayyar run` and all M0–M4 tests passing.
- **Concrete Deliverables**:
  - `src/tayyar/metrics.py` (shared statistical aggregation with `t = 2.093`, relative improvements, paired H1 CI check, H2 corridor-B ratio check, aggregate table formatter, and `hypothesis.json` writer)
  - `src/tayyar/cli.py` (`compare` subcommand writing 60-row `summary.csv`, `results/runs/<policy>_seed<N>/` per-run CSVs, `positions.csv` for seed 7, and directly calling package aggregation to print the aggregate table and write `<out>/hypothesis.json`)
  - `experiments/run_comparison.py`, `experiments/plot_results.py` (thin experiment drivers wrapping/reusing `tayyar` package aggregation/comparison logic with zero duplicated simulation/statistical code per §16)
  - `tests/test_aggregation.py`, `tests/test_hypothesis.py`
- **Pause/Resume Checkpoint**: Update `TODO.md` (Step 5 / M5 complete, next = Step 6), `git commit`.
- **Verification Commands**:
  ```bash
  conda run -n scientific-visualization tayyar compare --experiment configs/experiment_default.json --out results/
  test -s results/summary.csv && test -s results/hypothesis.json
  conda run -n scientific-visualization python -c "import csv, json; rows = list(csv.DictReader(open('results/summary.csv'))); assert len(rows) == 60 and len(rows[0]) == 17; h = json.load(open('results/hypothesis.json')); assert all(isinstance(h[k], bool) for k in ('h1_pass_vs_fixed','h1_pass_vs_local','h2_pass_vs_fixed','h2_pass_vs_local'))"
  conda run -n scientific-visualization pytest -q tests/test_aggregation.py tests/test_hypothesis.py
  conda run -n scientific-visualization python experiments/plot_results.py --summary results/summary.csv --out results/hypothesis.json
  ```
  *Pass criteria*: Exits `0`; `tayyar compare` itself produces 60-row, 17-column `results/summary.csv`, `results/runs/<policy>_seed7/positions.csv` for all 3 policies, printed aggregate table, and `results/hypothesis.json` with boolean `h1_pass_vs_fixed`, `h1_pass_vs_local`, `h2_pass_vs_fixed`, `h2_pass_vs_local`; `experiments/plot_results.py` wraps the same package logic consistently; aggregation CIs (`t=2.093`) match to `1e-9`.

### Step 6: Animation Renderer, Reference Summary, Findings Report & Presentation (M6)
- **Input Prerequisite**: Step 5 committed; `results/summary.csv` and `results/hypothesis.json` generated and verified.
- **Concrete Deliverables**:
  - `src/tayyar/animate.py` & `cli.py` (`animate` subcommand: 2x2 grid, intersection squares green/red + `NS`/`EW`, approach queue counts, link vehicle dots at `(travel_ticks - remaining) / travel_ticks`, caption with tick/policy/seed, corridor legend, `--stride` default `10`, `10 fps`, `FFMpegWriter` MP4 with `PillowWriter` GIF fallback)
  - `results/reference/summary.csv` (committed known-good comparison run)
  - `docs/findings.md` (opens with Cairo motivation, network + 3-bucket tables with CIs, completed/leftover counts, H1 & H2 verdicts, honest failure/trade-off interpretation)
  - Presentation artifact (`docs/presentation.md` slide deck opening with Cairo motivation + `matplotlib` summary charts in `docs/figures/`, requiring zero extra dependencies)
  - Final `TODO.md` update marking M0–M6 complete, clean merge/commit on `main`.
- **Pause/Resume Checkpoint**: Final `TODO.md` & `git commit` on `main` (all deliverables complete and reproducible).
- **Verification Commands**:
  ```bash
  conda run -n scientific-visualization pytest -q
  conda run -n scientific-visualization tayyar compare --experiment configs/experiment_default.json --out results/
  cmp results/summary.csv results/reference/summary.csv
  conda run -n scientific-visualization tayyar animate --trace results/runs/cooperative_seed7/trace.csv --out /tmp/tayyar_demo.mp4
  test -s /tmp/tayyar_demo.mp4
  ```
  *Pass criteria*: Full `pytest -q` (all 12 test suites) exits `0`; `cmp` produces empty output (byte-identical `summary.csv`); `/tmp/tayyar_demo.mp4` exists and is non-empty; `docs/findings.md` and presentation contain the motivation, network & bucket tables, and both H1/H2 verdicts.
