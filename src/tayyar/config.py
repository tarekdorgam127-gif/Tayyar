"""Configuration loaders and validation for Tayyar."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_INTERSECTION_RE = re.compile(r"^[A-Z][0-9]{2}$")
_VALID_DIRECTIONS = frozenset({"N", "S", "E", "W"})
_VALID_POLICIES = frozenset({"fixed", "local", "cooperative"})


class ConfigError(ValueError):
    """Raised when a configuration file fails schema or semantic validation."""


@dataclass(frozen=True)
class ExperimentConfig:
    network: str
    demand: str
    seed: int
    ticks: int
    warmup_ticks: int
    policy: str
    green_min_s: int
    green_max_s: int
    fixed_green_s: int
    clearance_s: int
    lost_time_s: int
    service_ticks_per_vehicle: int
    k_s_per_vehicle: float
    w_neighbour: float
    hysteresis_vehicles: int
    message_delay_ticks: int
    stale_after_ticks: int
    h2_tolerance_pct: float
    seeds: tuple[int, ...]


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _load_json_object(path: str, label: str) -> dict[str, Any]:
    file_path = Path(path)
    if not file_path.is_file():
        raise ConfigError(f"{label} file not found: {path}")
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {label} file {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{label} root must be a JSON object")
    return raw


def _require_int(data: dict[str, Any], key: str, min_val: int, max_val: int) -> int:
    val = data[key]
    if not _is_int(val):
        raise ConfigError(f"Invalid '{key}': expected int, got {type(val).__name__}")
    if val < min_val or val > max_val:
        raise ConfigError(f"Invalid '{key}': {val} outside [{min_val}, {max_val}]")
    return val


def _require_float(data: dict[str, Any], key: str, min_val: float, max_val: float) -> float:
    val = data[key]
    if not _is_number(val):
        raise ConfigError(f"Invalid '{key}': expected finite number, got {val!r}")
    fval = float(val)
    if fval < min_val or fval > max_val:
        raise ConfigError(f"Invalid '{key}': {fval} outside [{min_val}, {max_val}]")
    return fval


def validate_network_data(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate raw network JSON object against section 12 schema."""
    expected_keys = {"intersections", "phases", "links"}
    unknown = sorted(set(raw.keys()) - expected_keys)
    if unknown:
        raise ConfigError(f"Unknown network key(s): {', '.join(unknown)}")
    for req in ("intersections", "phases", "links"):
        if req not in raw:
            raise ConfigError(f"Missing required network key '{req}'")

    intersections = raw["intersections"]
    if not isinstance(intersections, list) or not intersections:
        raise ConfigError("Invalid 'intersections': must be a non-empty list of strings")
    seen_intersections: set[str] = set()
    for item in intersections:
        if not isinstance(item, str) or not _INTERSECTION_RE.match(item):
            raise ConfigError(f"Invalid 'intersections' entry {item!r}: must match [A-Z][0-9]{{2}}")
        if item in seen_intersections:
            raise ConfigError(f"Duplicate 'intersections' id {item!r}")
        seen_intersections.add(item)

    phases = raw["phases"]
    if not isinstance(phases, dict) or set(phases.keys()) != {"NS", "EW"}:
        raise ConfigError("Invalid 'phases': must be an object with exact keys 'NS' and 'EW'")
    for phase_name in ("NS", "EW"):
        dirs = phases[phase_name]
        if (
            not isinstance(dirs, list)
            or len(dirs) != 2
            or len(set(dirs)) != 2
            or any(not isinstance(d, str) or d not in _VALID_DIRECTIONS for d in dirs)
        ):
            raise ConfigError(f"Invalid 'phases.{phase_name}': must be a list of two distinct directions in N,S,E,W")
    if set(phases["NS"]) & set(phases["EW"]):
        raise ConfigError("Invalid 'phases': 'NS' and 'EW' must not share directions")

    links = raw["links"]
    if not isinstance(links, list) or not links:
        raise ConfigError("Invalid 'links': must be a non-empty list")

    link_required = {"id", "from", "to", "direction", "travel_ticks"}
    seen_links: set[str] = set()
    seen_approaches: set[str] = set()

    for idx, link in enumerate(links):
        if not isinstance(link, dict):
            raise ConfigError(f"Invalid 'links[{idx}]': must be an object")
        unknown_lk = sorted(set(link.keys()) - link_required)
        if unknown_lk:
            raise ConfigError(f"Unknown key(s) in 'links[{idx}]': {', '.join(unknown_lk)}")
        for req in ("id", "from", "to", "direction", "travel_ticks"):
            if req not in link:
                raise ConfigError(f"Missing required key 'links[].{req}' at index {idx}")

        lid = link["id"]
        if not isinstance(lid, str) or not lid:
            raise ConfigError(f"Invalid 'links[].id' at index {idx}: must be non-empty string")
        if lid in seen_links:
            raise ConfigError(f"Duplicate 'links[].id': {lid!r}")
        seen_links.add(lid)

        src = link["from"]
        dst = link["to"]
        if src is not None and (not isinstance(src, str) or src not in seen_intersections):
            raise ConfigError(f"Invalid 'links[].from' on link {lid!r}: undeclared intersection {src!r}")
        if dst is not None and (not isinstance(dst, str) or dst not in seen_intersections):
            raise ConfigError(f"Invalid 'links[].to' on link {lid!r}: undeclared intersection {dst!r}")
        if src is None and dst is None:
            raise ConfigError(f"Invalid 'links[].to' on link {lid!r}: cannot be null when 'from' is null")

        direction = link["direction"]
        if not isinstance(direction, str) or direction not in _VALID_DIRECTIONS:
            raise ConfigError(f"Invalid 'links[].direction' on link {lid!r}: {direction!r}")

        tt = link["travel_ticks"]
        if not _is_int(tt) or tt < 1 or tt > 600:
            raise ConfigError(f"Invalid 'links[].travel_ticks' on link {lid!r}: {tt!r} must be int in 1..600")

        if dst is not None:
            approach_id = f"{dst}:{direction}"
            if approach_id in seen_approaches:
                raise ConfigError(f"Duplicate approach '{approach_id}' fed by link {lid!r}")
            seen_approaches.add(approach_id)

    return raw


def load_demand(path: str) -> dict[tuple[str, str], float]:
    """Load and validate an OD demand file into (origin, destination) -> rate_vph."""
    raw = _load_json_object(path, "demand")
    unknown = sorted(set(raw.keys()) - {"od"})
    if unknown:
        raise ConfigError(f"Unknown demand key(s): {', '.join(unknown)}")
    if "od" not in raw:
        raise ConfigError("Missing required demand key 'od'")
    od_list = raw["od"]
    if not isinstance(od_list, list):
        raise ConfigError("Invalid 'od': must be a list")

    row_keys = {"origin", "destination", "rate_vph"}
    demand: dict[tuple[str, str], float] = {}
    for idx, entry in enumerate(od_list):
        if not isinstance(entry, dict):
            raise ConfigError(f"Invalid 'od[{idx}]': must be an object")
        unknown_row = sorted(set(entry.keys()) - row_keys)
        if unknown_row:
            raise ConfigError(f"Unknown key(s) in 'od[{idx}]': {', '.join(unknown_row)}")
        for req in ("origin", "destination", "rate_vph"):
            if req not in entry:
                raise ConfigError(f"Missing required key 'od[].{req}' at index {idx}")

        origin = entry["origin"]
        destination = entry["destination"]
        if not isinstance(origin, str) or not origin:
            raise ConfigError(f"Invalid 'od[].origin' at index {idx}: {origin!r}")
        if not isinstance(destination, str) or not destination:
            raise ConfigError(f"Invalid 'od[].destination' at index {idx}: {destination!r}")

        rate = entry["rate_vph"]
        if not _is_number(rate):
            raise ConfigError(f"Invalid 'od[].rate_vph' at index {idx}: {rate!r}")
        rate_f = float(rate)
        if rate_f < 0.0 or rate_f > 3600.0:
            raise ConfigError(f"Invalid 'od[].rate_vph' at index {idx}: {rate_f} outside [0, 3600]")

        pair = (origin, destination)
        if pair in demand:
            raise ConfigError(f"Duplicate 'od' pair (origin={origin!r}, destination={destination!r})")
        demand[pair] = rate_f

    return demand


def _resolve_repo_relative(raw_path: str, exp_file: Path) -> Path:
    candidate = Path(raw_path)
    if candidate.is_file():
        return candidate
    if not candidate.is_absolute():
        repo_root = exp_file.resolve().parent.parent
        alt = repo_root / candidate
        if alt.is_file():
            return alt
    return candidate


def load_experiment(path: str) -> ExperimentConfig:
    """Load and validate an experiment JSON file, including referenced network and demand."""
    exp_path = Path(path)
    raw = _load_json_object(path, "experiment")

    defaults: dict[str, Any] = {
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
        "seeds": list(range(20)),
    }
    required_keys = {"network", "demand", "seed"}
    allowed_keys = required_keys | set(defaults.keys())

    unknown = sorted(set(raw.keys()) - allowed_keys)
    if unknown:
        raise ConfigError(f"Unknown experiment key(s): {', '.join(unknown)}")
    for req in ("network", "demand", "seed"):
        if req not in raw:
            raise ConfigError(f"Missing required experiment key '{req}'")

    merged = {**defaults, **raw}

    network_str = merged["network"]
    demand_str = merged["demand"]
    if not isinstance(network_str, str) or not network_str:
        raise ConfigError("Invalid 'network': must be a non-empty path string")
    if not isinstance(demand_str, str) or not demand_str:
        raise ConfigError("Invalid 'demand': must be a non-empty path string")

    seed = _require_int(merged, "seed", 0, 4294967295)
    ticks = _require_int(merged, "ticks", 600, 86400)
    warmup_ticks = _require_int(merged, "warmup_ticks", 0, ticks - 1)

    policy = merged["policy"]
    if not isinstance(policy, str) or policy not in _VALID_POLICIES:
        raise ConfigError(f"Invalid 'policy': {policy!r}; expected one of fixed, local, cooperative")

    green_min_s = _require_int(merged, "green_min_s", 5, 60)
    green_max_s = _require_int(merged, "green_max_s", green_min_s + 1, 120)
    fixed_green_s = _require_int(merged, "fixed_green_s", green_min_s, green_max_s)
    clearance_s = _require_int(merged, "clearance_s", 1, 10)

    lost_time_s = _require_int(merged, "lost_time_s", 0, 10)
    if lost_time_s >= green_min_s:
        raise ConfigError(
            f"Invalid 'lost_time_s': {lost_time_s} must be strictly less than 'green_min_s' ({green_min_s})"
        )

    service_ticks_per_vehicle = _require_int(merged, "service_ticks_per_vehicle", 1, 5)
    k_s_per_vehicle = _require_float(merged, "k_s_per_vehicle", 0.0, 10.0)
    w_neighbour = _require_float(merged, "w_neighbour", 0.0, 1.0)
    hysteresis_vehicles = _require_int(merged, "hysteresis_vehicles", 0, 10)
    message_delay_ticks = _require_int(merged, "message_delay_ticks", 1, 10)
    stale_after_ticks = _require_int(merged, "stale_after_ticks", 1, 60)
    h2_tolerance_pct = _require_float(merged, "h2_tolerance_pct", 0.0, 100.0)

    seeds_raw = merged["seeds"]
    if not isinstance(seeds_raw, list) or not (1 <= len(seeds_raw) <= 1000):
        raise ConfigError("Invalid 'seeds': must be a list of 1..1000 integers")
    seen_seeds: set[int] = set()
    seeds_out: list[int] = []
    for s in seeds_raw:
        if not _is_int(s) or s < 0 or s > 4294967295:
            raise ConfigError(f"Invalid 'seeds' element {s!r}: must be int in 0..4294967295")
        if s in seen_seeds:
            raise ConfigError(f"Duplicate seed {s} in 'seeds'")
        seen_seeds.add(s)
        seeds_out.append(s)

    net_path = _resolve_repo_relative(network_str, exp_path)
    if not net_path.is_file():
        raise ConfigError(f"Invalid 'network': file not found: {network_str}")
    net_raw = validate_network_data(_load_json_object(str(net_path), "network"))

    dem_path = _resolve_repo_relative(demand_str, exp_path)
    if not dem_path.is_file():
        raise ConfigError(f"Invalid 'demand': file not found: {demand_str}")
    demand = load_demand(str(dem_path))

    entry_links = {lk["id"] for lk in net_raw["links"] if lk["from"] is None}
    exit_links = {lk["id"] for lk in net_raw["links"] if lk["to"] is None}
    for origin, destination in demand:
        if origin not in entry_links:
            raise ConfigError(f"Invalid demand 'origin' {origin!r}: not an entry link in network")
        if destination not in exit_links:
            raise ConfigError(f"Invalid demand 'destination' {destination!r}: not an exit link in network")

    return ExperimentConfig(
        network=network_str,
        demand=demand_str,
        seed=seed,
        ticks=ticks,
        warmup_ticks=warmup_ticks,
        policy=policy,
        green_min_s=green_min_s,
        green_max_s=green_max_s,
        fixed_green_s=fixed_green_s,
        clearance_s=clearance_s,
        lost_time_s=lost_time_s,
        service_ticks_per_vehicle=service_ticks_per_vehicle,
        k_s_per_vehicle=k_s_per_vehicle,
        w_neighbour=w_neighbour,
        hysteresis_vehicles=hysteresis_vehicles,
        message_delay_ticks=message_delay_ticks,
        stale_after_ticks=stale_after_ticks,
        h2_tolerance_pct=h2_tolerance_pct,
        seeds=tuple(seeds_out),
    )
