"""Seeded Poisson arrival generation over the OD matrix."""

from __future__ import annotations

import math
import random

from tayyar.network import Route


def _sample_poisson(lam: float, rng: random.Random) -> int:
    """Knuth exact Poisson sampler using only stdlib random.Random."""
    if lam <= 0.0:
        return 0
    limit = math.exp(-lam)
    k = 0
    prod = 1.0
    while True:
        k += 1
        prod *= rng.random()
        if prod <= limit:
            return k - 1


class ArrivalProcess:
    """Generates deterministic, policy-independent vehicle arrivals per tick."""

    def __init__(
        self,
        od: dict[tuple[str, str], float],
        routes: tuple[Route, ...],
        rng: random.Random,
    ) -> None:
        self._rng = rng
        route_map = {(r.origin, r.destination): r for r in routes}
        self._entries: list[tuple[str, Route, float]] = []

        for pair in sorted(od.keys()):
            rate_vph = float(od[pair])
            if pair not in route_map:
                raise ValueError(f"No valid route found for OD pair {pair!r}")
            self._entries.append((pair[0], route_map[pair], rate_vph / 3600.0))

    def arrivals(self, tick: int) -> tuple[tuple[str, Route], ...]:
        """Generate arrivals for tick `t` in sorted OD pair order."""
        _ = tick
        out: list[tuple[str, Route]] = []
        for origin, route, lam in self._entries:
            count = _sample_poisson(lam, self._rng)
            for _ in range(count):
                out.append((origin, route))
        return tuple(out)
