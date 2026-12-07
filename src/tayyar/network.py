"""Network topology, approaches, adjacency, and shortest-path routing."""

from __future__ import annotations

import heapq
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from tayyar.config import ConfigError, validate_network_data


@dataclass(frozen=True)
class Approach:
    id: str
    intersection: str
    direction: str
    phase: str
    link: str


@dataclass(frozen=True)
class Link:
    id: str
    from_: str | None
    to: str | None
    direction: str
    travel_ticks: int


@dataclass(frozen=True)
class Route:
    origin: str
    destination: str
    links: tuple[str, ...]


@dataclass(frozen=True)
class Network:
    intersections: tuple[str, ...]
    approaches: tuple[Approach, ...]
    links: tuple[Link, ...]
    routes: tuple[Route, ...]

    _link_map: dict[str, Link] = field(init=False, repr=False, compare=False)
    _approach_map: dict[str, Approach] = field(init=False, repr=False, compare=False)
    _link_to_approach: dict[str, Approach] = field(init=False, repr=False, compare=False)
    _route_map: dict[tuple[str, str], Route] = field(init=False, repr=False, compare=False)
    _neighbours_map: dict[str, tuple[str, ...]] = field(init=False, repr=False, compare=False)
    _approaches_by_phase: dict[tuple[str, str], tuple[str, ...]] = field(
        init=False, repr=False, compare=False
    )
    _feeding_map: dict[tuple[str, str], dict[str, tuple[str, ...]]] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        link_map = {lk.id: lk for lk in self.links}
        approach_map = {ap.id: ap for ap in self.approaches}
        link_to_approach = {ap.link: ap for ap in self.approaches}
        route_map = {(r.origin, r.destination): r for r in self.routes}

        # Neighbours share at least one internal directed link (either direction).
        adj: dict[str, set[str]] = {inter: set() for inter in self.intersections}
        for lk in self.links:
            if lk.from_ is not None and lk.to is not None:
                adj[lk.from_].add(lk.to)
                adj[lk.to].add(lk.from_)
        neighbours_map = {inter: tuple(sorted(adj[inter])) for inter in self.intersections}

        # Approaches grouped by (intersection, phase) in sorted approach id order.
        ap_phase: dict[tuple[str, str], list[str]] = defaultdict(list)
        for ap in self.approaches:
            ap_phase[(ap.intersection, ap.phase)].append(ap.id)
        approaches_by_phase: dict[tuple[str, str], tuple[str, ...]] = {}
        for inter in self.intersections:
            for ph in ("NS", "EW"):
                approaches_by_phase[(inter, ph)] = tuple(sorted(ap_phase[(inter, ph)]))

        # feeding_approaches(i, p): for each sorted neighbour n of i, tuple of approach ids at n
        # whose outgoing internal link feeds an approach served by phase p at i.
        feeding_map: dict[tuple[str, str], dict[str, tuple[str, ...]]] = {}
        for inter in self.intersections:
            for ph in ("NS", "EW"):
                served_dirs = {
                    approach_map[aid].direction for aid in approaches_by_phase[(inter, ph)]
                }
                per_neighbour: dict[str, tuple[str, ...]] = {}
                for nbr in neighbours_map[inter]:
                    fed: list[str] = []
                    for lk in sorted(self.links, key=lambda x: x.id):
                        if lk.from_ == nbr and lk.to == inter and lk.direction in served_dirs:
                            candidate = f"{nbr}:{lk.direction}"
                            if candidate in approach_map:
                                fed.append(candidate)
                    per_neighbour[nbr] = tuple(fed)
                feeding_map[(inter, ph)] = per_neighbour

        object.__setattr__(self, "_link_map", link_map)
        object.__setattr__(self, "_approach_map", approach_map)
        object.__setattr__(self, "_link_to_approach", link_to_approach)
        object.__setattr__(self, "_route_map", route_map)
        object.__setattr__(self, "_neighbours_map", neighbours_map)
        object.__setattr__(self, "_approaches_by_phase", approaches_by_phase)
        object.__setattr__(self, "_feeding_map", feeding_map)

    def neighbours(self, intersection: str) -> tuple[str, ...]:
        if intersection not in self._neighbours_map:
            raise KeyError(f"Unknown intersection: {intersection!r}")
        return self._neighbours_map[intersection]

    def approaches_of(self, intersection: str, phase: str) -> tuple[str, ...]:
        key = (intersection, phase)
        if key not in self._approaches_by_phase:
            raise KeyError(f"Unknown (intersection, phase): {key!r}")
        return self._approaches_by_phase[key]

    def feeding_approaches(self, intersection: str, phase: str) -> dict[str, tuple[str, ...]]:
        key = (intersection, phase)
        if key not in self._feeding_map:
            raise KeyError(f"Unknown (intersection, phase): {key!r}")
        return dict(self._feeding_map[key])

    def link_by_id(self, link_id: str) -> Link:
        return self._link_map[link_id]

    def approach_by_id(self, approach_id: str) -> Approach:
        return self._approach_map[approach_id]

    def approach_for_link(self, link_id: str) -> Approach | None:
        return self._link_to_approach.get(link_id)

    def route_for(self, origin: str, destination: str) -> Route:
        return self._route_map[(origin, destination)]


def _compute_shortest_routes(
    links: tuple[Link, ...],
) -> tuple[Route, ...]:
    outgoing: dict[str, list[Link]] = defaultdict(list)
    entry_links: list[Link] = []
    exit_ids: set[str] = set()

    for lk in sorted(links, key=lambda x: x.id):
        if lk.from_ is None:
            entry_links.append(lk)
        else:
            outgoing[lk.from_].append(lk)
        if lk.to is None:
            exit_ids.add(lk.id)

    routes: list[Route] = []
    for entry in entry_links:
        # Support §20 single-link route edge case if explicitly requested by OD/tests.
        routes.append(Route(origin=entry.id, destination=entry.id, links=(entry.id,)))

        if entry.to is None:
            continue

        # Dijkstra over links from entry link, breaking ties by lexicographic tuple of link IDs.
        heap: list[tuple[int, tuple[str, ...], str | None]] = [
            (entry.travel_ticks, (entry.id,), entry.to)
        ]
        best_to_node: dict[str, tuple[int, tuple[str, ...]]] = {}
        best_to_exit: dict[str, tuple[int, tuple[str, ...]]] = {}

        while heap:
            cost, path, node = heapq.heappop(heap)
            last_id = path[-1]
            if node is None:
                if last_id in exit_ids and last_id not in best_to_exit:
                    best_to_exit[last_id] = (cost, path)
                continue

            if node in best_to_node:
                continue
            best_to_node[node] = (cost, path)

            for nxt in outgoing.get(node, ()):
                nxt_cost = cost + nxt.travel_ticks
                nxt_path = path + (nxt.id,)
                if nxt.to is None:
                    prev = best_to_exit.get(nxt.id)
                    if prev is None or (nxt_cost, nxt_path) < prev:
                        heapq.heappush(heap, (nxt_cost, nxt_path, None))
                elif nxt.to not in best_to_node:
                    heapq.heappush(heap, (nxt_cost, nxt_path, nxt.to))

        for dest_id in sorted(best_to_exit.keys()):
            _, path = best_to_exit[dest_id]
            routes.append(Route(origin=entry.id, destination=dest_id, links=path))

    routes.sort(key=lambda r: (r.origin, r.destination))
    return tuple(routes)


def load_network(path: str) -> Network:
    """Load, validate, and precompute shortest routes for a Tayyar network JSON."""
    file_path = Path(path)
    if not file_path.is_file():
        raise ConfigError(f"network file not found: {path}")
    try:
        raw = json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in network file {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("network root must be a JSON object")

    validated = validate_network_data(raw)

    intersections = tuple(sorted(validated["intersections"]))
    dir_to_phase: dict[str, str] = {}
    for ph_name, dirs in validated["phases"].items():
        for d in dirs:
            dir_to_phase[d] = ph_name

    links = tuple(
        sorted(
            (
                Link(
                    id=item["id"],
                    from_=item["from"],
                    to=item["to"],
                    direction=item["direction"],
                    travel_ticks=item["travel_ticks"],
                )
                for item in validated["links"]
            ),
            key=lambda x: x.id,
        )
    )

    approaches = tuple(
        sorted(
            (
                Approach(
                    id=f"{lk.to}:{lk.direction}",
                    intersection=lk.to,
                    direction=lk.direction,
                    phase=dir_to_phase[lk.direction],
                    link=lk.id,
                )
                for lk in links
                if lk.to is not None
            ),
            key=lambda x: x.id,
        )
    )

    routes = _compute_shortest_routes(links)
    return Network(
        intersections=intersections,
        approaches=approaches,
        links=links,
        routes=routes,
    )
