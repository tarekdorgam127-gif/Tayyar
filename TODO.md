# Tayyar — TODO & Status

**Current State**: Core simulation engine, 2x2 and single-intersection topologies, `fixed`/`local`/`cooperative` policies, `uv` packaging (`uv.lock`), `run`/`compare`/`animate` CLI, and `docs/findings.md` (with 60-run per-seed appendix) are complete and verified.

- **Completed**: M0–M6 milestones, P0 fixes (`service_ticks_per_vehicle` cooldown, `animate --network` + non-2x2 layout, dynamic Student's `t` CIs, per-seed appendix), and P1/P2 polish.
- **Missing / Out of Scope (v1)**: Dynamic rerouting, lane changing, queue spillback, RL, and central coordination (explicitly deferred beyond v1 per `docs/TECHNICAL_SPECIFICATION.md` §1).
- **Next Step (v2 Exploration, Optional)**: Evaluate travel-time-discounted neighbour weighting (`w_neighbour`) or cross-street fairness constraints using unseen validation seeds.
