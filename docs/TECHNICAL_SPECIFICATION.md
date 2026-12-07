# Tayyar

Multi-agent traffic signal control inspired by Cairo's corridors.

## Motivation

The project comes from an observation in Cairo: one corridor is heavily congested while the corridor next to it is nearly empty. The signals on each corridor run independently, so the congested corridor receives no information from the empty one. The project tests whether exchanging queue lengths between neighbouring intersections lets traffic redistribute without a central controller. This paragraph opens the report and the presentation.

Status: specification, v2. No implementation exists at this revision.

## Deliverables

- The simulation package and its tests, in this repository.
- A written report drafted in `docs/findings.md`.
- A presentation that opens with the motivation above.
- A rendered animation of one run, produced by the `animate` subcommand.

## Hypothesis

H1. Cooperative control reduces network-wide mean wait per vehicle compared with fixed timing and with local-only control, on the same demand and the same seed.

H2. The reduction on the busy corridor is not bought by degrading the light corridor: mean wait for traffic entering on the light corridor does not rise by more than `h2_tolerance_pct` percent relative to fixed timing.

The guard exists because a policy can lower a network average by giving the busy corridor more green while the light corridor starves. That is not a fix, it moves the problem. If cooperative control only shifts queue from one corridor to the other, that is a finding and it is reported; H2 fails and the finding stands.

`h2_tolerance_pct` is a config key, default 5.0, so the rule is checkable rather than rhetorical. Section 13 defines how the per-corridor values are computed, section 15 defines the two checks, and section 18 requires both verdicts in the comparison milestone.

## 1. Scope and research model

The model is a 2x2 grid of four signalised intersections: two parallel corridors joined by two cross streets. Vehicles may go straight or turn at every intersection, so a share of demand enters on the busy corridor and leaves on the light one through a cross street.

This grid is the research model, not a simplification of it. A line of intersections was rejected because vehicles on a line cannot move between corridors: the scenario in the motivation, traffic redistributing from a congested corridor to a parallel empty one, is not representable on a line at all. The grid is the smallest network in which the question can be asked.

In scope: four intersections, one lane per approach, straight and turn movements, two phases per intersection, Poisson demand on an origin-destination matrix, three policies, the metrics of section 13, a matplotlib animation.

Out of scope for v1: dynamic rerouting by vehicles (routes are fixed per origin-destination pair; rerouting would add a second mechanism and confound the signal comparison), lane changing, pedestrians, queue spillback and capacity limits, larger grids, reinforcement learning, any central controller.

Each intersection is an autonomous agent. It holds its own queues, phase and timer, computes its own green duration from its own measurement plus messages from its neighbours, and receives no schedule. The only coupling between agents is the message channel.

## 2. Network topology

```
                N0: in S, out N               N1: in S, out N
                       |  ^                          |  ^
                       v  |                          v  |
W0: in E  ---->     +------+  L:I00-I01           +------+  ---->  E0: out E
W0: out W <----     | I00  |  <-------->          | I01  |  <----  E0: in W
                    +------+                      +------+
          L:I00-I10    |  ^             L:I01-I11    |  ^
          L:I10-I00    v  |             L:I11-I01    v  |
W1: in E  ---->     +------+  L:I10-I11           +------+  ---->  E1: out E
W1: out W <----     | I10  |  <-------->          | I11  |  <----  E1: in W
                    +------+                      +------+
                       |  ^                          |  ^
                       v  |                          v  |
                S0: out S, in N               S1: out S, in N

corridor A (busy) = row 0: I00, I01     corridor B (light) = row 1: I10, I11
cross street 0 = column 0: I00, I10    cross street 1 = column 1: I01, I11
message links = the four internal link pairs I00-I01, I10-I11, I00-I10, I01-I11
```

Internal links, both directions, each with its own `travel_ticks`:

| Link | From | To | Direction of travel |
| --- | --- | --- | --- |
| `L:I00-I01` | I00 | I01 | E |
| `L:I01-I00` | I01 | I00 | W |
| `L:I10-I11` | I10 | I11 | E |
| `L:I11-I10` | I11 | I10 | W |
| `L:I00-I10` | I00 | I10 | S |
| `L:I10-I00` | I10 | I00 | N |
| `L:I01-I11` | I01 | I11 | S |
| `L:I11-I01` | I11 | I01 | N |

Boundary links. Each intersection has two entry links and two exit links, so the grid has eight of each.

| Entry link | At | Direction | Corridor | Exit link | At | Direction | Corridor |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `L:W0-I00` | I00 | E | A (busy) | `L:I00-W0` | I00 | W | A |
| `L:E0-I01` | I01 | W | A (busy) | `L:I01-E0` | I01 | E | A |
| `L:W1-I10` | I10 | E | B (light) | `L:I10-W1` | I10 | W | B |
| `L:E1-I11` | I11 | W | B (light) | `L:I11-E1` | I11 | E | B |
| `L:N0-I00` | I00 | S | cross 0 | `L:I00-N0` | I00 | N | cross 0 |
| `L:S0-I10` | I10 | N | cross 0 | `L:I10-S0` | I10 | S | cross 0 |
| `L:N1-I01` | I01 | S | cross 1 | `L:I01-N1` | I01 | N | cross 1 |
| `L:S1-I11` | I11 | N | cross 1 | `L:I11-S1` | I11 | S | cross 1 |

Totals: 4 intersections, 24 directed links (8 internal, 8 entry, 8 exit), 16 approaches, 4 message links, 8 messages per tick (each agent sends one per neighbour).

### 2.1 Approaches, phases and identifiers

- Approach id is `<intersection>:<direction>`, for example `I00:E`, where direction is the direction of travel of the vehicles on that approach. Sixteen approaches exist, four per intersection.
- An approach is fed by exactly one link, the incoming link whose direction matches.
- Phase `NS` serves the `N` and `S` approaches of an intersection; phase `EW` serves `E` and `W`. Both phases serve two approaches each, always.
- Link ids are unique strings. Queue lengths in messages and the pressure computation are keyed by approach id; link ids identify links in the network file, the demand matrix and the per-vehicle records.
- `feeding_approaches(i, p)` returns, for each neighbour `n` of `i`, the approach ids at `n` whose outgoing link feeds one of the approaches that phase `p` serves at `i`. The value is a tuple, because a neighbour can feed a phase through more than one approach; with this topology each tuple holds one id.

### 2.2 Demand and routes

Demand is an origin-destination matrix over entry and exit links, in vehicles per hour. `configs/demand_busy_corridor.json` makes corridor A busy and corridor B light, and includes pairs that cross from A to B, for example `L:W0-I00` to `L:I11-E1`, which routes east along A and then south on cross street 1.

Routes are precomputed at load time: one shortest path per non-zero origin-destination pair over the directed link graph, ties broken by link id in lexicographic order. A vehicle follows its route; at each intersection the next link on the route determines whether it goes straight or turns. Turns are allowed at every intersection and are not restricted by phase: a right turn and a left turn are served by the same phase as the straight movement from that approach.

## 3. Vocabulary and units

| Term | Definition | Unit |
| --- | --- | --- |
| tick | simulation step; one tick is 1 s of simulated time | s |
| tick index | integer from 0 to `ticks - 1` | none |
| queue length | vehicles in `QUEUED` state on one approach | vehicles |
| green | interval in which one phase is served | ticks |
| clearance | `ALL_RED` interval between two greens | ticks |
| lost time | leading part of each green in which no vehicle crosses | ticks |
| pressure | numeric priority of a phase, defined in section 8 | vehicles |
| service | one vehicle crosses per green approach per `service_ticks_per_vehicle` ticks | vehicles/tick |
| throughput | completed vehicles per hour of measured window | vehicles/h |

## 4. Vehicle lifecycle

A vehicle has three states: `QUEUED`, `IN_TRANSIT`, `EXITED`. Crossing is not a state; it is the transition from `QUEUED` to `IN_TRANSIT` inside step 5a of the tick.

| State | Meaning | Enters at | Leaves at |
| --- | --- | --- | --- |
| `QUEUED` | at the stop line of one approach, with a position, 0 being the head | step 5c, on arrival, with `entered_tick = t`; or step 5b, when a link completes | step 5a, on crossing |
| `IN_TRANSIT` | on one link, with `remaining` ticks of travel | step 5a, on crossing, with `remaining = travel_ticks` of the next link | step 5b, when `remaining` reaches 0 |
| `EXITED` | removed from the network | step 5b, when a link with `to = null` completes, with `exited_tick = t` | never |

Transitions and their tick:

1. Arrival: step 5c of tick `t` creates the vehicle in `QUEUED` on its entry approach, `entered_tick = t`.
2. Crossing: step 5a of tick `t`, the head vehicle of a served approach moves to `IN_TRANSIT` on the next link of its route.
3. Travel: step 5b of tick `t` decrements `remaining` by 1 for every vehicle that entered `IN_TRANSIT` on an earlier tick. A vehicle placed on a link in step 5a of tick `t` is exempt from the decrement of tick `t`, so a link with `travel_ticks = 3` completes at `t + 3`.
4. Queue join: step 5b of tick `t`, a vehicle whose `remaining` reaches 0 on an internal link moves to `QUEUED` on the downstream approach.
5. Exit: step 5b of tick `t`, a vehicle whose `remaining` reaches 0 on an exit link moves to `EXITED`; the exit is recorded at that moment, inside step 5.

A vehicle that joins a queue during tick `t`, by arrival or by completing a link, cannot cross during tick `t`. Step 5a runs before 5b and 5c, so the earliest crossing is tick `t + 1`. Minimum time in a queue is one tick, and minimum trip time is `travel_ticks` plus at least one tick per approach.

Service on one approach is limited by `service_ticks_per_vehicle`. At the start of step 5a every positive service counter is decremented and no crossing occurs on that approach during a tick in which its counter was decremented; a crossing is allowed only when the counter was already 0 and the approach is green and past its lost time. After a crossing the counter is set to `service_ticks_per_vehicle - 1`. With the default of 1, one vehicle crosses per served approach per tick; with `2`, one vehicle crosses every 2 ticks.

## 5. Signal state machine

Each intersection holds one of four states: `GREEN_NS`, `ALL_RED_AFTER_NS`, `GREEN_EW`, `ALL_RED_AFTER_EW`.

| State | Duration | Crossings allowed |
| --- | --- | --- |
| `GREEN_NS` | `green_ticks`, chosen at the decision point | on `N` and `S` approaches, from the tick after `lost_time_s` has elapsed |
| `ALL_RED_AFTER_NS` | `clearance_s` | none |
| `GREEN_EW` | `green_ticks`, chosen at the decision point | on `E` and `W` approaches, from the tick after `lost_time_s` has elapsed |
| `ALL_RED_AFTER_EW` | `clearance_s` | none |

A green that starts at tick `s` with duration `g` occupies ticks `s .. s + g - 1`. Lost time covers `s .. s + lost_time_s - 1`, so crossings are allowed on `s + lost_time_s .. s + g - 1`. `ALL_RED` occupies the next `clearance_s` ticks, and the next decision point is the last tick of that `ALL_RED`. Cycle length is `g_ns + clearance_s + g_ew + clearance_s`.

A decision takes effect on the tick after it is taken. Tick 0 is the initial case: the state at tick 0 is `GREEN_NS` with a duration computed from the tick-0 snapshot, as if the decision had been taken at tick -1. Every later decision is taken on the last tick of an `ALL_RED` and starts the next green on the following tick, which is why the decision at tick 14 starts `GREEN_EW` at 15.

Numeric timeline with `lost_time_s = 3`, `clearance_s = 3`, `g_ns = 12`, `g_ew = 9`:

| Ticks | State | Crossings |
| --- | --- | --- |
| 0..11 | `GREEN_NS` | allowed 3..11 |
| 12..14 | `ALL_RED_AFTER_NS` | none |
| 15..23 | `GREEN_EW` | allowed 18..23 |
| 24..26 | `ALL_RED_AFTER_EW` | none |
| 27..38 | `GREEN_NS`, next cycle | allowed 30..38 |

The decision point is tick 14 for the EW green and tick 26 for the next NS green.

## 6. Architecture and tick order

```
    +---------------------------------------------------------------+
    | Simulator: clock, movement, arrivals, bus, metrics, RNG       |
    +------+---------------+---------------+---------------+--------+
      tick |          tick |          tick |          tick |
           |               |               |               |
           v               v               v               v
    + Agent I00 --+ + Agent I01 --+ + Agent I10 --+ + Agent I11 --+
    | queues,state| | queues,state| | queues,state| | queues,state|
    | inbox,policy| | inbox,policy| | inbox,policy| | inbox,policy|
    +-------------+ +-------------+ +-------------+ +-------------+
           |               |               |               |
           +---------------+---------------+---------------+  queue lengths per tick
```

Four agents exist, one per intersection: `I00`, `I01`, `I10`, `I11`. The message links are `I00-I01`, `I10-I11`, `I00-I10`, `I01-I11`; each agent sends one message per neighbour, so eight messages per tick.

`Simulator.step` runs seven phases in order on every tick:

1. Deliver: `MessageBus.deliver(t)` hands each agent the messages stamped `t - message_delay_ticks`.
2. Sense: each agent reads the queue length of each of its own approaches. This reading is the snapshot used in its outgoing message later in the same tick.
3. Decide: agents in `ALL_RED` whose remaining ticks reach 0 run the decision sequence of section 8; all other agents decrement their remaining ticks.
4. Act: agents publish their state, so the simulator knows which approaches are green.
5. Move:
   - 5a: decrement service counters, then let head vehicles cross on served approaches in sorted approach-id order.
   - 5b: decrement `remaining` for vehicles that entered transit on an earlier tick; queue joins and exits happen here.
   - 5c: generate arrivals for tick `t` and append them to entry approach queues.
6. Send: each agent emits one message per neighbour, stamped `t`, carrying the queue lengths sensed at step 2.
7. Record: per-tick counters, `stopped_ticks` for every queued vehicle, the mass balance check, and the per-intersection trace row.

The simulator owns the clock, movement, arrival generation, delivery and recording. It never chooses a green duration. Agents share no mutable state; an agent's knowledge of a neighbour exists only in its inbox.

## 7. Determinism rules

D1. The simulator owns one `random.Random(seed)` and passes it only to `ArrivalProcess`.
D2. No agent, policy, message or metric code calls `random`, `time`, `os.urandom` or `uuid`, and none iterates a `set` where order affects state.
D3. Arrivals for tick `t` are generated in step 5c, after every decision for tick `t`. A policy cannot influence the arrival stream, so all three policies see identical arrivals for a given seed.
D4. Agents iterate in `sorted(agent_id)` order; approaches and links iterate in sorted id order; route ties break on link id.
D5. A recipient processes every message delivered at step 1 before it senses at step 2; per recipient, messages arrive in send order.
D6. No wall clock, locale or platform value affects output. Counters are integers; derived values are formatted `%.6f` at write time.
D7. The mass balance `N_entered = N_exited + N_queued + N_in_transit` is checked at step 7 of every tick and asserted at the end of the run.
D8. Same config and seed produce byte-identical `summary.csv`, `cars.csv`, `queues.csv` and `trace.csv`, enforced by `tests/test_determinism.py`.

## 8. Decision sequence

An agent decides on the last tick of every `ALL_RED`, and once for the initial green at tick 0. A decision takes effect on the next tick. The sequence is fixed:

1. Measure: read `own[a]`, the queue length of each of its own approaches, from the step 2 snapshot.
2. Compute `pressure(NS)` and `pressure(EW)`.
3. Choose the phase. The current phase is the one that just ran. Switch when `pressure(other) - pressure(current) > hysteresis_vehicles`; otherwise keep the current phase.
4. Compute `green_ticks` from the chosen phase's pressure only.
5. Apply: the decision takes effect at `t + 1`, where the agent enters `GREEN_<chosen>` with `remaining = green_ticks`; when that expires it enters `ALL_RED` with `remaining = clearance_s`. Tick 0 is the initial case: the tick-0 green is the result of a decision taken at tick -1.

```
pressure(p) = sum(own[a] for a in approaches_of(i, p))
            + w_eff * sum over neighbours n of
                        sum(view[n].queues[a] for a in feeding_approaches(i, p)[n])

green_ticks = clip(round_half_up(green_min_s + k_s_per_vehicle * pressure(chosen)),
                   green_min_s, green_max_s)
```

`w_eff` is `0.0` for `fixed` and `local`, and `w_neighbour` for `cooperative`. A neighbour contributes only while its view is within the staleness bound of section 9; otherwise it contributes zero.

`round_half_up(x)` is `floor(x + 0.5)`. Python's built-in `round` uses banker's rounding, so `round(2.5) == 2` and `round(0.5) == 0`; a duration would then depend on the parity of the argument and disagree with the arithmetic in this document. The implementation uses `math.floor(x + 0.5)` everywhere a duration is rounded.

### 8.1 Numeric test vectors

Local policy, `w_eff = 0`, `hysteresis_vehicles = 1`, `k_s_per_vehicle = 2.0`, `green_min_s = 10`, `green_max_s = 45`.

| NS queue | EW queue | Current phase | pressure NS | pressure EW | Next phase | green_ticks |
| --- | --- | --- | --- | --- | --- | --- |
| 10 | 5 | NS | 10 | 5 | NS | 30 |
| 5 | 10 | NS | 5 | 10 | EW | 30 |
| 10 | 10 | NS | 10 | 10 | NS | 30 |
| 10 | 11 | NS | 10 | 11 | NS | 30 |
| 10 | 12 | NS | 10 | 12 | EW | 34 |
| 3 | 3 | EW | 3 | 3 | EW | 16 |
| 0 | 0 | EW | 0 | 0 | EW | 10 |

Cooperative policy adds the neighbour term. With `w_neighbour = 0.5`, own NS queue 6 and one neighbour reporting queue 8 on an approach that feeds NS, `pressure(NS) = 6 + 0.5 * 8 = 10` and `green_ticks = 10 + 2 * 10 = 30`.

## 9. Message schema and semantics

```json
{"tick": 1284, "sender": "I00", "recipient": "I01",
 "queues": {"I00:N": 4, "I00:S": 0, "I00:E": 7, "I00:W": 2},
 "state": "GREEN_EW", "state_remaining": 12}
```

| Field | Type | Values | Meaning |
| --- | --- | --- | --- |
| tick | int | >= 0 | tick the sender stamped |
| sender | str | intersection id | sending agent |
| recipient | str | intersection id | receiving agent |
| queues | object | approach id -> int >= 0 | sender's queue lengths, vehicles, from its step 2 snapshot |
| state | str | `GREEN_NS`, `ALL_RED_AFTER_NS`, `GREEN_EW`, `ALL_RED_AFTER_EW` | sender's signal state at `tick` |
| state_remaining | int | >= 0 | ticks left in that state |

The snapshot is taken at step 2 and sent at step 6 of the same tick, so `queues` describes the queues before movement of tick `t`. `state` and `state_remaining` are read after step 4 of the same tick, so they describe the signal state in force during tick `t`, not the state before the decision of that tick. Delivery delay is `message_delay_ticks` (default 1), so a message stamped `t` is available to the recipient at step 3 of tick `t + 1`.

Staleness boundary: a view stamped `v.tick` is used at tick `t` while `t - v.tick <= stale_after_ticks`. At exactly `stale_after_ticks` it is still used; at `stale_after_ticks + 1` it is not. With the default of 5, a view stamped `t - 5` is used at `t`, and one stamped `t - 6` is not.

Malformed messages:

| Order | Condition | Handling |
| --- | --- | --- |
| 1 | missing required field | fatal: `MessageError`, the run aborts |
| 2 | wrong type, for example a non-integer queue | fatal |
| 3 | negative queue length | fatal |
| 4 | `sender` not an intersection in the network | fatal |
| 5 | `sender` is not a neighbour of the recipient | dropped, logged once per sender |
| 6 | `tick` greater than the current tick | dropped, logged once per sender |
| 7 | `tick` not newer than the stored view | dropped, logged at debug level |
| 8 | unknown approach id in `queues` | that key is ignored, logged once per sender and approach |
| 9 | `state` not one of the four values | dropped, logged once per sender |

Checks run in the order given and the first match decides, so a future tick is handled by check 6 before the staleness comparison of check 7.

## 10. Module contracts and public data types

Every dataclass below crosses a module boundary and is part of the public contract. Fields are listed in construction order. All are frozen except `Car`.

| Dataclass | Fields |
| --- | --- |
| `Approach` | `id: str`, `intersection: str`, `direction: str`, `phase: str`, `link: str` |
| `Link` | `id: str`, `from_: str or None`, `to: str or None`, `direction: str`, `travel_ticks: int` |
| `Route` | `origin: str`, `destination: str`, `links: tuple[str, ...]` |
| `Network` | `intersections: tuple[str, ...]`, `approaches: tuple[Approach, ...]`, `links: tuple[Link, ...]`, `routes: tuple[Route, ...]` |
| `Observation` | `tick: int`, `queues: dict[str, int]`, `state: str`, `state_remaining: int` |
| `NeighbourView` | `queues: dict[str, int]`, `tick: int`, `state: str` |
| `Decision` | `phase: str`, `green_ticks: int`, `at_tick: int` |
| `Message` | `tick: int`, `sender: str`, `recipient: str`, `queues: dict[str, int]`, `state: str`, `state_remaining: int` |
| `AgentConfig` | `intersection_id: str`, `clearance_s: int`, `lost_time_s: int`, `stale_after_ticks: int` |
| `PolicyConfig` | `green_min_s: int`, `green_max_s: int`, `fixed_green_s: int`, `k_s_per_vehicle: float`, `w_neighbour: float`, `hysteresis_vehicles: int` |
| `SimConfig` | `seed: int`, `ticks: int`, `warmup_ticks: int`, `message_delay_ticks: int`, `service_ticks_per_vehicle: int`, `policy: str`, `agents: dict[str, AgentConfig]` keyed by intersection id, `policy_cfg: PolicyConfig` |
| `Car` | `id: int`, `route: Route`, `entered_tick: int`, `exited_tick: int or None`, `stopped_ticks: int`, `state: str`, `link: str`, `remaining: int`, `next_index: int` |
| `CarRecord` | `car_id: int`, `entered_tick: int`, `exited_tick: int or None`, `stopped_ticks: int`, `entry_link: str`, `exit_link: str or None`, `completed: bool` |
| `ExperimentConfig` | `network: str`, `demand: str`, `seed: int`, `ticks: int`, `warmup_ticks: int`, `policy: str`, `green_min_s: int`, `green_max_s: int`, `fixed_green_s: int`, `clearance_s: int`, `lost_time_s: int`, `service_ticks_per_vehicle: int`, `k_s_per_vehicle: float`, `w_neighbour: float`, `hysteresis_vehicles: int`, `message_delay_ticks: int`, `stale_after_ticks: int`, `h2_tolerance_pct: float`, `seeds: tuple[int, ...]` |
| `RunSummary` | `policy: str`, `seed: int`, `measured_ticks: int`, `mean_wait_s: float`, `mean_trip_time_s: float`, `throughput_per_hour: float`, `mean_total_queue: float`, `completed_cars: int`, `cars_left_queued: int`, `cars_left_in_transit: int`, `switches_total: int`, `mean_wait_a_s: float`, `mean_wait_b_s: float`, `mean_wait_cross_s: float`, `completed_a: int`, `completed_b: int`, `completed_cross: int` |
| `RunResult` | `summary: RunSummary`, `cars: tuple[CarRecord, ...]`, `final_queues: dict[str, int]`, `mass_balance_ok: bool` |

The policy protocol, complete:

```python
class Policy(Protocol):
    name: str
    def choose(self, obs: Observation,
               neighbours: Mapping[str, NeighbourView],
               network: Network,
               cfg: PolicyConfig) -> Decision: ...
```

`choose` is pure: same inputs give the same decision, no mutation of arguments, no RNG, no clock, no I/O, and `green_ticks` is always within `[green_min_s, green_max_s]`.

Module surfaces:

```python
# network.py
def load_network(path: str) -> Network
Network.neighbours(intersection: str) -> tuple[str, ...]        # sorted
Network.approaches_of(intersection: str, phase: str) -> tuple[str, ...]
Network.feeding_approaches(intersection: str, phase: str) -> dict[str, tuple[str, ...]]

# agent.py
IntersectionAgent(cfg: AgentConfig, network: Network, policy: Policy)
IntersectionAgent.observe(queues: dict[str, int], tick: int) -> Observation
IntersectionAgent.receive(msg: Message) -> None
IntersectionAgent.decide(obs: Observation) -> Decision
IntersectionAgent.apply(decision: Decision) -> None
IntersectionAgent.outbox(tick: int) -> tuple[Message, ...]
IntersectionAgent.stale_neighbours(tick: int) -> tuple[str, ...]

# config.py
def load_demand(path: str) -> dict[tuple[str, str], float]      # (origin, destination) -> vph
def load_experiment(path: str) -> ExperimentConfig

# messages.py, bus.py
class MessageError(Exception)
Message.to_json() -> dict
Message.from_json(data: dict) -> Message
MessageBus(delay_ticks: int = 1)
MessageBus.send(msg: Message) -> None
MessageBus.deliver(tick: int) -> dict[str, tuple[Message, ...]]

# arrivals.py, simulator.py
ArrivalProcess(od: dict[tuple[str, str], float], routes: tuple[Route, ...], rng: random.Random)
ArrivalProcess.arrivals(tick: int) -> tuple[tuple[str, Route], ...]
Simulator(network: Network, agents: dict[str, IntersectionAgent], bus: MessageBus,
          arrivals: ArrivalProcess, cfg: SimConfig, recorder: MetricsRecorder)
Simulator.step() -> None
Simulator.run() -> RunResult

# metrics.py, cli.py, animate.py
MetricsRecorder(policy: str, seed: int, warmup_ticks: int, ticks: int)
MetricsRecorder.record_arrival(car: Car) -> None
MetricsRecorder.record_exit(car: Car) -> None
MetricsRecorder.record_tick(tick: int, queues: dict[str, int],
                            states: dict[str, str], n_transit: int) -> None
MetricsRecorder.summary() -> RunSummary
MetricsRecorder.write_summary(path: str) -> None
MetricsRecorder.write_cars(path: str) -> None
MetricsRecorder.write_queues(path: str) -> None
main(argv: list[str]) -> int
animate(trace_path: str, out_path: str) -> None
```

Guarantees: `load_network` rejects an undeclared intersection, a link whose endpoints are both null, `travel_ticks < 1`, a duplicate link or approach id, and a direction outside `N`, `S`, `E`, `W`. `neighbours` returns sorted ids. `feeding_approaches` returns one entry per neighbour and a tuple of approach ids per neighbour, never a link id. `MessageBus.deliver` returns recipients in sorted order and messages per recipient in send order.

## 11. Policies

| Policy | Reads own queues | Reads neighbour queues | Green duration |
| --- | --- | --- | --- |
| `fixed` | no | no | `fixed_green_s` every green, alternating phases |
| `local` | yes | no (`w_eff = 0.0`) | section 8 formula |
| `cooperative` | yes | yes (`w_eff = w_neighbour`) | section 8 formula |

`fixed` alternates `NS` and `EW` and ignores queues, `hysteresis_vehicles` and `w_neighbour`; it pays the same clearance and lost time. `local` and `cooperative` are one class with `w_eff` as a parameter, so `cooperative` with `w_neighbour = 0.0` reproduces `local` exactly. That equivalence is necessary and not sufficient: it proves the wiring, not the behaviour above zero, so `cooperative` has its own test cases (section 19).

## 12. Configuration schema and files

Three JSON files per experiment: network, demand, experiment. Paths in the experiment file are relative to the repository root.

### 12.1 `configs/network_grid2x2.json`

```json
{
  "intersections": ["I00", "I01", "I10", "I11"],
  "phases": {"NS": ["N", "S"], "EW": ["E", "W"]},
  "links": [
    {"id": "L:W0-I00", "from": null, "to": "I00", "direction": "E", "travel_ticks": 6},
    {"id": "L:E0-I01", "from": null, "to": "I01", "direction": "W", "travel_ticks": 6},
    {"id": "L:W1-I10", "from": null, "to": "I10", "direction": "E", "travel_ticks": 6},
    {"id": "L:E1-I11", "from": null, "to": "I11", "direction": "W", "travel_ticks": 6},
    {"id": "L:N0-I00", "from": null, "to": "I00", "direction": "S", "travel_ticks": 6},
    {"id": "L:S0-I10", "from": null, "to": "I10", "direction": "N", "travel_ticks": 6},
    {"id": "L:N1-I01", "from": null, "to": "I01", "direction": "S", "travel_ticks": 6},
    {"id": "L:S1-I11", "from": null, "to": "I11", "direction": "N", "travel_ticks": 6},
    {"id": "L:I00-W0", "from": "I00", "to": null, "direction": "W", "travel_ticks": 6},
    {"id": "L:I01-E0", "from": "I01", "to": null, "direction": "E", "travel_ticks": 6},
    {"id": "L:I10-W1", "from": "I10", "to": null, "direction": "W", "travel_ticks": 6},
    {"id": "L:I11-E1", "from": "I11", "to": null, "direction": "E", "travel_ticks": 6},
    {"id": "L:I00-N0", "from": "I00", "to": null, "direction": "N", "travel_ticks": 6},
    {"id": "L:I10-S0", "from": "I10", "to": null, "direction": "S", "travel_ticks": 6},
    {"id": "L:I01-N1", "from": "I01", "to": null, "direction": "N", "travel_ticks": 6},
    {"id": "L:I11-S1", "from": "I11", "to": null, "direction": "S", "travel_ticks": 6},
    {"id": "L:I00-I01", "from": "I00", "to": "I01", "direction": "E", "travel_ticks": 12},
    {"id": "L:I01-I00", "from": "I01", "to": "I00", "direction": "W", "travel_ticks": 12},
    {"id": "L:I10-I11", "from": "I10", "to": "I11", "direction": "E", "travel_ticks": 12},
    {"id": "L:I11-I10", "from": "I11", "to": "I10", "direction": "W", "travel_ticks": 12},
    {"id": "L:I00-I10", "from": "I00", "to": "I10", "direction": "S", "travel_ticks": 12},
    {"id": "L:I10-I00", "from": "I10", "to": "I00", "direction": "N", "travel_ticks": 12},
    {"id": "L:I01-I11", "from": "I01", "to": "I11", "direction": "S", "travel_ticks": 12},
    {"id": "L:I11-I01", "from": "I11", "to": "I01", "direction": "N", "travel_ticks": 12}
  ]
}
```

| Key | Type | Required | Validation |
| --- | --- | --- | --- |
| `intersections` | list[str] | yes | non-empty, unique, each id matches `[A-Z][0-9]{2}` |
| `phases` | object | yes | exactly the keys `NS` and `EW`, each a list of two directions |
| `links[].id` | str | yes | unique, non-empty |
| `links[].from` | str or null | yes | null or a declared intersection |
| `links[].to` | str or null | yes | null or a declared intersection; not null when `from` is null |
| `links[].direction` | str | yes | one of `N`, `S`, `E`, `W` |
| `links[].travel_ticks` | int | yes | 1..600 |

### 12.2 `configs/demand_busy_corridor.json`

```json
{
  "od": [
    {"origin": "L:W0-I00", "destination": "L:I01-E0", "rate_vph": 900},
    {"origin": "L:E0-I01", "destination": "L:I00-W0", "rate_vph": 900},
    {"origin": "L:W1-I10", "destination": "L:I11-E1", "rate_vph": 200},
    {"origin": "L:E1-I11", "destination": "L:I10-W1", "rate_vph": 200},
    {"origin": "L:W0-I00", "destination": "L:I11-E1", "rate_vph": 250},
    {"origin": "L:N0-I00", "destination": "L:I10-S0", "rate_vph": 150},
    {"origin": "L:N1-I01", "destination": "L:I11-S1", "rate_vph": 150},
    {"origin": "L:S0-I10", "destination": "L:I00-N0", "rate_vph": 150},
    {"origin": "L:S1-I11", "destination": "L:I01-N1", "rate_vph": 150}
  ]
}
```

| Key | Type | Required | Validation |
| --- | --- | --- | --- |
| `od[].origin` | str | yes | an entry link id, `from` null |
| `od[].destination` | str | yes | an exit link id, `to` null |
| `od[].rate_vph` | float | yes | 0..3600, finite |
| pair uniqueness | | yes | one row per origin-destination pair |

The pair `L:W0-I00` to `L:I11-E1` is the cross-corridor demand: it enters on corridor A and exits on corridor B through cross street 1. It is what makes redistribution representable.

### 12.3 `configs/experiment_default.json`

```json
{
  "network": "configs/network_grid2x2.json",
  "demand": "configs/demand_busy_corridor.json",
  "seed": 0,
  "ticks": 3600,
  "warmup_ticks": 300,
  "policy": "cooperative",
  "green_min_s": 10,
  "green_max_s": 45,
  "fixed_green_s": 28,
  "clearance_s": 3,
  "lost_time_s": 3,
  "service_ticks_per_vehicle": 1,
  "k_s_per_vehicle": 2.0,
  "w_neighbour": 0.5,
  "hysteresis_vehicles": 1,
  "message_delay_ticks": 1,
  "stale_after_ticks": 5,
  "h2_tolerance_pct": 5.0,
  "seeds": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19]
}
```

| Key | Type | Required | Default | Validation |
| --- | --- | --- | --- | --- |
| `network` | str | yes | | existing file, loads as a network |
| `demand` | str | yes | | existing file, loads as demand |
| `seed` | int | yes | | 0..4294967295 |
| `ticks` | int | no | 3600 | 600..86400 |
| `warmup_ticks` | int | no | 300 | 0..ticks-1 |
| `policy` | str | no | `cooperative` | `fixed`, `local`, `cooperative` |
| `green_min_s` | int | no | 10 | 5..60 |
| `green_max_s` | int | no | 45 | green_min_s+1..120 |
| `fixed_green_s` | int | no | 28 | green_min_s..green_max_s |
| `clearance_s` | int | no | 3 | 1..10 |
| `lost_time_s` | int | no | 3 | 0..10, and lost_time_s < green_min_s |
| `service_ticks_per_vehicle` | int | no | 1 | 1..5 |
| `k_s_per_vehicle` | float | no | 2.0 | 0.0..10.0 |
| `w_neighbour` | float | no | 0.5 | 0.0..1.0 |
| `hysteresis_vehicles` | int | no | 1 | 0..10 |
| `message_delay_ticks` | int | no | 1 | 1..10 |
| `stale_after_ticks` | int | no | 5 | 1..60 |
| `h2_tolerance_pct` | float | no | 5.0 | 0.0..100.0 |
| `seeds` | list[int] | no | `[0..19]` | 1..1000 unique seeds |

Fatal validation errors: unknown key; missing required key; `green_min_s >= green_max_s`; `fixed_green_s` outside the bounds; `warmup_ticks >= ticks`; `lost_time_s >= green_min_s`; an origin that is not an entry link; a destination that is not an exit link; a duplicate origin-destination pair; a rate outside 0..3600.

## 13. Metrics

Tick indexing: ticks run `0 .. ticks - 1`. The measured window is `warmup_ticks .. ticks - 1`. A vehicle is included in the metrics when `warmup_ticks <= exited_tick <= ticks - 1`. Its `stopped_ticks` are counted from its entry, so a vehicle that entered before the warm-up and exits inside the window contributes its full queue time; this is stated rather than corrected, and the warm-up is long enough for the effect to be small.

| Metric | Definition | Unit | Role |
| --- | --- | --- | --- |
| `mean_wait_s` | mean `stopped_ticks` over completed vehicles, all corridors | s | primary |
| `mean_trip_time_s` | mean `exited_tick - entered_tick` over completed vehicles | s | secondary |
| `throughput_per_hour` | `completed_cars * 3600 / measured_ticks` | vehicles/h | secondary |
| `mean_total_queue` | mean over measured ticks of the sum of all queue lengths | vehicles | secondary |
| `completed_cars` | vehicles with `exited_tick` in the measured window | vehicles | context |
| `cars_left_queued` | vehicles in `QUEUED` at tick `ticks - 1` | vehicles | context |
| `cars_left_in_transit` | vehicles in `IN_TRANSIT` at tick `ticks - 1` | vehicles | context |
| `switches_total` | count of `GREEN_*` to `ALL_RED_*` transitions summed over intersections, with the transition tick inside the measured window | count | context |
| `mean_wait_a_s` | `mean_wait_s` restricted to vehicles whose entry link is on corridor A | s | secondary |
| `mean_wait_b_s` | same, corridor B (the light corridor) | s | secondary, H2 |
| `mean_wait_cross_s` | same, entry links on cross streets | s | secondary |
| `completed_a`, `completed_b`, `completed_cross` | completed vehicles per bucket | vehicles | context |

Bucket rule: a vehicle belongs to the bucket of its entry link. Corridor A entry links are `L:W0-I00` and `L:E0-I01`; corridor B entry links are `L:W1-I10` and `L:E1-I11`; the four cross-street entry links form the `cross` bucket. Attribution by entry link measures the delay suffered by the demand that entered on that corridor, which is what H2 asks about.

Every reported table shows the network-wide value and the three buckets. A policy is never described as better on the strength of the network average alone.

Mass balance: `N_entered = N_exited + N_queued + N_in_transit` holds at step 7 of every tick, where the right-hand side counts live vehicles in each state and `N_entered` counts vehicles created so far. The check runs every tick; a violation raises `MassBalanceError` at the tick it occurs, and `RunResult.mass_balance_ok` is `True` only when every tick passed.

The H2 guard is computed from the per-seed summaries, not from a single run: for each policy, take `mean_wait_b_s` for each seed, average over the 20 seeds, and compare the cooperative average with the fixed-timing average as `coop <= fixed * (1 + h2_tolerance_pct / 100)`. The same ratio is computed against `local` and reported as a secondary check.

### 13.1 CSV output

```
# summary.csv, one row per (policy, seed)
policy,seed,measured_ticks,mean_wait_s,mean_trip_time_s,throughput_per_hour,mean_total_queue,completed_cars,cars_left_queued,cars_left_in_transit,switches_total,mean_wait_a_s,mean_wait_b_s,mean_wait_cross_s,completed_a,completed_b,completed_cross
# cars.csv, one row per vehicle created
policy,seed,car_id,entered_tick,exited_tick,stopped_ticks,entry_link,exit_link,completed
# queues.csv, one row per approach at tick ticks-1
policy,seed,tick,intersection,approach,queue_len
# trace.csv, one row per intersection per tick
policy,seed,tick,intersection,state,state_remaining,queue_total,n_transit
# positions.csv, one row per live vehicle per tick, written only with --trace-vehicles
policy,seed,tick,car_id,link,remaining,state
```

`measured_ticks = ticks - warmup_ticks`. Integers are written as integers, floats as `%.6f`. `exited_tick`, `exit_link` and `completed` are empty, empty and `0` for a vehicle that did not exit.

## 14. Statistical reporting

Every comparison table has one row per policy and one row per seed beneath it, or a companion per-seed table in the appendix. Aggregates are computed over the 20 seeds.

- Point estimate: mean over seeds.
- Interval: 95 percent confidence interval of the mean, `mean +/- t * sd / sqrt(n)` with `n = 20` and `t = 2.093`.
- Relative improvement against fixed timing: `(fixed_mean - policy_mean) / fixed_mean * 100`, with the same interval propagated.
- H1 verdict: paired by seed. For each seed compute `d_s = policy_mean_wait_s - fixed_mean_wait_s`; average the differences, build the 95 percent interval with `t = 2.093`, and pass H1 only when the upper bound is below zero. The same paired check runs against `local`.
- H2 verdict: the ratio test of section 13, per seed averaged, against `fixed` and against `local`.

A policy can raise throughput while raising mean wait, or lower mean wait by completing fewer vehicles. Both are visible because completed counts and leftover vehicles are reported next to every wait value, and the report states the direction of each change rather than a single headline number.

## 15. Experiment protocol

1. All three policies read the same network, demand and run settings.
2. Seeds are `0..19`; each policy runs on every seed, 60 runs per comparison.
3. The first `warmup_ticks` of each run are excluded from metrics.
4. Aggregates follow section 14; per-seed rows stay in the CSV and `experiments/plot_results.py` prints the aggregate table and writes `results/hypothesis.json`.
5. Tuning of `k_s_per_vehicle`, `w_neighbour`, `green_min_s`, `green_max_s` uses seeds `100..109`; reported numbers use `0..19`.
6. `cooperative` with `w_neighbour = 0.0` reproduces `local`: every column of every per-run CSV matches except `policy`, which differs by construction.
7. A rerun of the same config and seed is byte-identical.
8. H1 and H2 are evaluated as two separate checks, each with an explicit pass or fail, and both verdicts are reported even when they disagree. A pass on H1 with a fail on H2 means the network average improved while the light corridor absorbed the cost, and it is written up that way.

## 16. Repository layout and packaging

```
tayyar/
├── README.md
├── pyproject.toml                build metadata, dependencies, console script
├── .gitignore                    results/ (except results/reference/), __pycache__/, .venv/, *.egg-info
├── TODO.md                       work in flight, where the last person stopped
├── configs/
│   ├── network_grid2x2.json
│   ├── network_single.json       one intersection, for movement tests
│   ├── demand_busy_corridor.json
│   └── experiment_default.json
├── src/tayyar/
│   ├── __init__.py
│   ├── config.py                 loaders for network, demand and experiment files
│   ├── network.py                links, approaches, adjacency, routes, feeding_approaches
│   ├── agent.py                  IntersectionAgent, signal state machine
│   ├── policies.py               fixed, local, cooperative
│   ├── messages.py               Message, JSON conversion, validation
│   ├── bus.py                    tick-delayed delivery
│   ├── arrivals.py               seeded Poisson demand over the OD matrix
│   ├── simulator.py              step order, vehicle lifecycle, mass balance
│   ├── metrics.py                records, aggregation, CSV writing
│   ├── animate.py                matplotlib animation from a trace
│   ├── cli.py                    run, compare, animate; __main__ guard
│   └── __main__.py               python -m tayyar entry point
├── experiments/
│   ├── run_comparison.py         three policies x 20 seeds
│   └── plot_results.py           aggregate table, confidence intervals, hypothesis.json
├── tests/
│   ├── test_arrivals.py          OD rates, stream identity, tick-0 arrivals
│   ├── test_movement.py          lifecycle, queue join, exit tick
│   ├── test_signals.py           state machine, timeline, switches
│   ├── test_phase_selection.py   section 8.1 vectors, hysteresis
│   ├── test_messages.py          delivery tick, staleness boundary, malformed input
│   ├── test_metrics.py           known-input cases, warm-up window, mass balance
│   ├── test_network.py           topology and route validation
│   ├── test_config.py            config validation errors
│   ├── test_policies.py          bounds, purity, w=0 equivalence
│   ├── test_aggregation.py       per-seed to aggregate, confidence interval
│   ├── test_hypothesis.py        H1 and H2 verdicts on a fixture CSV
│   └── test_determinism.py       same seed twice, byte-identical output
├── results/
│   ├── reference/summary.csv     committed known-good run
│   └── (generated output, gitignored)
└── docs/
    ├── design_notes.md           decisions and rejected alternatives
    └── findings.md               comparison tables, H1 and H2 verdicts, report draft
```

`configs/` holds every tunable value; a constant in code is structural. `experiments/` drives the package and holds no simulation logic.

### 16.1 `pyproject.toml`

```toml
[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "tayyar"
version = "0.1.0"
description = "Multi-agent traffic signal control on a 2x2 grid"
requires-python = ">=3.10"
dependencies = ["matplotlib>=3.7"]

[project.optional-dependencies]
dev = ["pytest>=7"]

[project.scripts]
tayyar = "tayyar.cli:main"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

The src layout means the package is importable only after installation. The sequence below is the supported one and does not produce `ModuleNotFoundError`:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -c "import tayyar; print(tayyar.__file__)"
tayyar --help
```

`pip install -e .` puts `src/tayyar` on `sys.path` through an editable install. Running a file from inside `src/` directly, or running `python cli.py`, is not supported.

`main(argv: list[str]) -> int` returns a process exit code, so `cli.py` ends with `if __name__ == "__main__": sys.exit(main(sys.argv[1:]))`, and `src/tayyar/__main__.py` contains `sys.exit(main(sys.argv[1:]))` so that `python -m tayyar` works as well as `python -m tayyar.cli`.

## 17. Commands

```bash
pytest -q
```

```bash
tayyar run --experiment configs/experiment_default.json \
  --policy cooperative --seed 7 --out /tmp/run7
```

`run` loads `--experiment` (default `configs/experiment_default.json`), which supplies the network, the demand, the policy and every timing constant; `--seed` and `--out` are required; `--network`, `--demand` and `--policy` override the file; further overrides are `--w-neighbour`, `--ticks`, `--warmup-ticks`, `--trace-vehicles` (also writes `positions.csv`, the input to `animate`). It writes `summary.csv`, `cars.csv`, `queues.csv` and `trace.csv` into `--out`.

```bash
tayyar compare --experiment configs/experiment_default.json --out results/
```

`compare` writes one `summary.csv` with 60 data rows, and per run a `cars.csv`, `queues.csv` and `trace.csv` under `results/runs/<policy>_seed<N>/`; for seed 7 it also writes `positions.csv`. It then runs the aggregation step.

```bash
tayyar animate --trace /tmp/run7/trace.csv --out /tmp/demo.mp4
```

`animate` reads the trace and the `positions.csv` beside it, and writes a video, or a GIF when the output path ends in `.gif`.

## 18. Milestones and acceptance criteria

| M | Scope | Command | Acceptance |
| --- | --- | --- | --- |
| M0 | packaging, CLI stub, config loader | `python -m pip install -e ".[dev]"` then `python -c "import tayyar"` then `python -m tayyar.cli --help` | all three exit 0; help lists `run`, `compare`, `animate`; `tests/test_config.py` passes |
| M1 | movement, queues, lifecycle, conservation | `pytest -q tests/test_movement.py tests/test_network.py` | exit 0; a vehicle crossing at `t` on a link with `travel_ticks = 3` queues at `t + 3`; a vehicle arriving at `t` is not served at `t`; mass balance holds on every tick of a 600-tick run |
| M2 | signal machine, phase selection, hysteresis | `pytest -q tests/test_signals.py tests/test_phase_selection.py` | exit 0; the seven vectors of section 8.1 match; `switches_total` matches the timeline of section 5; every `green_ticks` inside the bounds |
| M3 | bus, messages, staleness, cooperative | `pytest -q tests/test_messages.py tests/test_policies.py`, then `tayyar run --network configs/network_grid2x2.json --demand configs/demand_busy_corridor.json --policy local --seed 1 --out /tmp/a` and the same with `--policy cooperative --w-neighbour 0.0 --out /tmp/b` | exit 0; staleness boundary cases pass; with the `policy` column dropped, all four CSV files match exactly |
| M4 | metrics, known inputs, warm-up | `pytest -q tests/test_metrics.py` | exit 0; hand-computed cases match `mean_wait_s`, `mean_trip_time_s`, `throughput_per_hour`, `switches_total`; a vehicle exiting before `warmup_ticks` is excluded; a mass-balance violation raises at the offending tick |
| M5 | comparison, aggregation, hypothesis checks | `tayyar compare --experiment configs/experiment_default.json --out results/` then `pytest -q tests/test_aggregation.py tests/test_hypothesis.py` | exit 0; `results/summary.csv` has 60 rows and 17 columns; recomputed aggregates match the printed table to 1e-9; `results/hypothesis.json` contains `h1_pass_vs_fixed`, `h1_pass_vs_local`, `h2_pass_vs_fixed`, `h2_pass_vs_local` as booleans |
| M6 | demo, reference run, findings | `tayyar compare --experiment configs/experiment_default.json --out results/` then `cmp results/summary.csv results/reference/summary.csv` then `tayyar animate --trace results/runs/cooperative_seed7/trace.csv --out /tmp/demo.mp4` | exit 0; `cmp` prints nothing; the video is non-empty; `docs/findings.md` holds the network table, the three buckets, and both verdicts |

M5 acceptance is that the checks run and produce verdicts, not that the verdicts are pass. The verdict values are results, and a fail is reported.

## 19. Test matrix

| Test file | Property | Example case |
| --- | --- | --- |
| `test_arrivals.py` | OD rates within tolerance | 3600-tick run: each OD pair's arrivals within 4 standard deviations of `rate_vph * ticks / 3600`, `sd = sqrt(expected)` |
| `test_arrivals.py` | identical stream across policies | two policies with the same seed receive arrivals at identical ticks and on identical routes |
| `test_arrivals.py` | tick-0 edge | arrivals generated at tick 0 appear in the tick-0 queues and are not served at tick 0 |
| `test_movement.py` | lifecycle transitions and tick placement | vehicle crosses at `t` on a 3-tick link, queues at `t+3`, never earlier |
| `test_movement.py` | queue conservation | 50 entered, 30 exited, 12 queued, 8 in transit, balance holds |
| `test_signals.py` | state durations and crossing windows | timeline of section 5 reproduced exactly |
| `test_signals.py` | `switches_total` counting | 3 cycles over the window give the expected switch count |
| `test_phase_selection.py` | section 8.1 vectors | all seven rows, both starting phases |
| `test_phase_selection.py` | hysteresis boundary | difference exactly `hysteresis_vehicles` keeps the phase, `+1` switches |
| `test_phase_selection.py` | rounding | `round_half_up(27.5) == 28`, `round_half_up(2.5) == 3` |
| `test_messages.py` | delivery tick | message stamped `t` readable at `t+1`, never at `t` |
| `test_messages.py` | staleness boundary | `t-5` used, `t-6` dropped at default |
| `test_messages.py` | malformed input | negative queue fatal, non-neighbour dropped, unknown approach ignored |
| `test_network.py` | topology validation | duplicate link id, dangling intersection, zero travel time rejected |
| `test_network.py` | routing | cross-corridor OD routes through the cross street, not around |
| `test_config.py` | validation | each fatal error of section 12 raised with a message naming the key |
| `test_metrics.py` | known inputs | two vehicles with waits 4 and 6 give `mean_wait_s = 5.0` |
| `test_metrics.py` | warm-up window | exit at `warmup_ticks - 1` excluded, exit at `warmup_ticks` included |
| `test_policies.py` | bounds and purity | 1000 random observations, all durations in bounds, inputs unmutated |
| `test_policies.py` | `w = 0` equivalence | cooperative with `w = 0` equals local on every column except `policy`, over a 200-tick run |
| `test_policies.py` | cooperative above zero | a neighbour with a long queue raises `green_ticks` for the phase it feeds, and only that phase |
| `test_aggregation.py` | aggregation | 20 per-seed rows give the expected mean, sd and interval |
| `test_hypothesis.py` | verdict logic | a fixture where cooperative wins the network and loses corridor B gives `h1_pass` true and `h2_pass` false |
| `test_determinism.py` | byte identity | two runs of seed 3 give identical `summary.csv`, `cars.csv`, `queues.csv`, `trace.csv` |
| `test_determinism.py` | end of simulation | a run ending mid-green leaves consistent counts and a `True` mass balance |

Equivalence at `w = 0` proves the shared code path, not the behaviour of cooperative control above zero. The cooperative cases with a non-zero neighbour term are therefore required, not optional.

## 20. Edge cases

| Case | Required behaviour |
| --- | --- |
| empty queue at green start | the green runs to its chosen duration; no early termination in v1 |
| approach saturated | queue length is an unbounded integer; vehicles wait until served; no spillback |
| neighbour stops sending | after `stale_after_ticks` that neighbour contributes zero to pressure; no error |
| no arrivals for a long stretch | `completed_cars = 0` gives empty `mean_wait_s` and `0.000000` throughput, no division by zero |
| run ends mid-green | the green is truncated at `ticks - 1`; queued vehicles count in `cars_left_queued`; vehicles in transit in `cars_left_in_transit` |
| vehicle arrives on the final tick | not completed; counted in `cars_left_queued` |
| vehicle in transit on the final tick | not completed; counted in `cars_left_in_transit` |
| message from a non-neighbour | dropped and logged; the run continues |
| duplicate, out-of-order or future message | dropped and logged; the stored view is unchanged |
| route with a single link | a vehicle entering and exiting on the same boundary link exits after `travel_ticks`; supported by the loader, not used by the default demand |

## 21. Animation

`animate` renders one run from `trace.csv` plus the per-tick vehicle positions in `positions.csv`, read from the same directory as the trace: `--trace /tmp/run7/trace.csv` loads `/tmp/run7/positions.csv`, and a missing file is a fatal error naming the expected path. `run` writes `positions.csv` when `--trace-vehicles` is set; `compare` writes it for seed 7 of every policy under `results/runs/<policy>_seed7/`.

Frame contents:

- The 2x2 network drawn at fixed grid positions, with intersection ids `I00`, `I01`, `I10`, `I11`.
- Each intersection drawn as a square whose colour shows the signal state: green for `GREEN_NS` and `GREEN_EW`, red for either `ALL_RED`. The served direction is written inside the square (`NS` or `EW`).
- Queue length per approach as a number at the approach, updated every frame.
- Vehicles on links as dots positioned by `(travel_ticks - remaining) / travel_ticks` along the link.
- A caption line with tick, policy and seed.
- A legend for the two corridors, A busy and B light.

Output: MP4 through `matplotlib.animation.FFMpegWriter`, which requires the `ffmpeg` binary on `PATH`. When `ffmpeg` is absent, `animate` falls back to GIF through `PillowWriter` and writes `<out>.gif` instead of `<out>.mp4`, printing one line naming the fallback. Frame stride defaults to 10 ticks and `--stride` overrides it; frame rate is 10 fps.

## 22. How we work

- One shared repository. `main` stays runnable.
- Work on a branch; merge when `pytest -q` passes.
- Read `README.md`, then `TODO.md`, then run `pytest -q` before changing anything.
- One change per commit; the message states what changed and why.
- Change this README in the same commit as the design change.
- Record unfinished work in `TODO.md`: state, what is missing, next step.
- Record shortcuts in the commit message.

## 23. Open item

The deadline is not known. The milestone plan is ordered, not dated.
