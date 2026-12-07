# Tayyar TODO & Checkpoint Tracker

- [x] **Step 1 (M0)**: Spec verification (`docs/design_notes.md`), Conda env selection (`scientific-visualization`), `pyproject.toml`, `configs/*.json`, `config.py`, `cli.py` stub, `tests/test_config.py` (`3 passed`).
- [x] **Step 2 (M1)**: `network.py`, `arrivals.py`, core `metrics.py`, M1 `simulator.py`, `tests/{test_network,test_arrivals,test_movement}.py` (`12 passed`).
- [x] **Step 3 (M2 + M3 Core)**: `messages.py`, `bus.py`, `policies.py`, `agent.py`, full 7-step `simulator.py`, `tests/{test_signals,test_phase_selection,test_messages,test_policies}.py` (`16 passed`).
- [x] **Step 4 (M3 CLI + M4)**: Full CSV serialization in `metrics.py`, `run` CLI subcommand, `w=0` equivalence, `tests/{test_metrics,test_determinism}.py` (`9 passed`, `W0_EQUIV_OK`).
- [x] **Step 5 (M5)**: 60-run `compare` CLI, statistical aggregation (`t=2.093`), `hypothesis.json`, `experiments/{run_comparison,plot_results}.py`, `tests/{test_aggregation,test_hypothesis}.py` (`4 passed`, 60-row `summary.csv` & `hypothesis.json` verified).
- [x] **Step 6 (M6)**: `animate.py`, `results/reference/summary.csv`, `docs/findings.md`, `docs/presentation.md` + `docs/figures/`, full `pytest -q` & `cmp` & MP4 animation verified.

**Current Checkpoint**: All 6 steps (M0–M6) complete.
