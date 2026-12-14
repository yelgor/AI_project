"""Online exploration. Inputs are a partial occupancy grid and point measurements only."""

import math
from dataclasses import dataclass
from heapq import heappop, heappush

import numpy as np
from scipy import ndimage
from scipy.linalg import cho_factor, cho_solve, solve_triangular
from scipy.spatial.distance import cdist
from scipy.special import ndtr

POLICIES = ("frontier", "reactive", "predictive", "survey", "vantage")
UNKNOWN, FREE, WALL = -1, 0, 1
RES = 0.5
SPEED = 0.5
NEIGHBORS = [(r, c, math.hypot(r, c)) for r in (-1, 0, 1) for c in (-1, 0, 1) if r or c]


def prior(grid, home, cells):
    """Log-distance prior from the launch AP plus observed wall crossings.
    Unknown cells contribute no wall information. No material labels are used.
    """
    delta = cells - np.asarray(home)
    d = np.linalg.norm(delta, axis=1) * RES
    # Count each contiguous wall once along the line from the AP.
    n = max(1, int(abs(delta).max()))
    y, x = np.rint(
        np.asarray(home)[:, None, None] + delta.T[:, :, None] * np.linspace(0, 1, n + 1)
    ).astype(int)
    wall = grid[y, x] == WALL
    crossings = (wall[:, 1:] & ~wall[:, :-1]).sum(axis=1)
    return np.maximum(-100, -27 - 29 * np.log10(np.maximum(d, 1)) - 14 * crossings)


def posterior(samples, cells, threshold, grid, home):
    """Fixed-hyperparameter GP on the most recent 96 distinct observed locations."""
    pairs = list(samples.items())[-96:]
    xy = np.array([p for p, _ in pairs])
    values = np.array([v for _, v in pairs])
    # Zero paths at the receiver floor are censored, not a -120 dBm measurement.
    values = np.maximum(values, -100.0)
    scale, noise, length = 16.0, 5.0, 1.4

    def kernel(a, b):
        return scale**2 * np.exp(
            -0.5 * (RES / length) ** 2 * cdist(a, b, "sqeuclidean")
        )

    L = cho_factor(kernel(xy, xy) + np.eye(len(xy)) * noise**2, lower=True)
    k = kernel(xy, cells)
    mu = prior(grid, home, cells) + cho_solve(L, values - prior(grid, home, xy)) @ k
    v = solve_triangular(L[0], k, lower=True)
    sigma = np.sqrt(np.maximum(noise**2, scale**2 + noise**2 - (v * v).sum(axis=0)))
    return mu, sigma, ndtr((threshold - mu) / sigma)


def routes(start, allowed, penalties, clearance=None):
    """Eight-connected Dijkstra with no diagonal corner cutting. Costs in grid cells."""
    if clearance is None:
        clearance = allowed
    dist = {start: 0.0}
    parent = {start: None}
    heap = [(0.0, start)]
    while heap:
        d, p = heappop(heap)
        if d > dist[p]:
            continue
        y, x = p
        for dy, dx, w in NEIGHBORS:
            q = y + dy, x + dx
            if not allowed[q] or (
                dy and dx and (not clearance[y + dy, x] or not clearance[y, x + dx])
            ):
                continue
            cost = d + w * (1 + penalties[q])
            if cost < dist.get(q, math.inf):
                dist[q], parent[q] = cost, p
                heappush(heap, (cost, q))
    return dist, parent


def trace(parent, end):
    path = []
    while end is not None:
        path.append(end)
        end = parent[end]
    return path[::-1]


def distance(path):
    return sum(math.dist(p, q) * RES for p, q in zip(path, path[1:]))


@dataclass
class Decision:
    path: list
    reason: str
    mu: np.ndarray
    sigma: np.ndarray
    risk: np.ndarray
    alternative: list


class Explorer:
    def __init__(self, policy, home, threshold=-75.0):
        if policy not in POLICIES:
            raise ValueError(policy)
        self.policy, self.home, self.threshold = policy, home, threshold
        self.samples = {}
        self.visits = {}
        self.rejected = set()
        self.returning = False

    def observe(self, p, rssi):
        if not math.isfinite(rssi):
            raise ValueError("Invalid RSSI")
        self.samples.pop(p, None)
        self.samples[p] = rssi
        self.visits[p] = self.visits.get(p, 0) + 1
        if self.policy != "frontier" and rssi < self.threshold:
            self.rejected.add(p)

    def decide(
        self, grid, pos, seconds, *, home_speed=SPEED, reserve=14.0, compare_views=False
    ):
        if pos not in self.samples:
            raise ValueError("Missing local measurement")
        allowed = ndimage.binary_erosion(grid == FREE, np.ones((3, 3)))
        blank = np.zeros(grid.shape)
        mu, sigma, risk = [np.full(grid.shape, np.nan) for _ in range(3)]
        # For the baselines the posterior is only a diagnostic overlay.
        cells = np.argwhere(grid == FREE)
        if len(cells):
            mu[tuple(cells.T)], sigma[tuple(cells.T)], risk[tuple(cells.T)] = posterior(
                self.samples, cells, self.threshold, grid, self.home
            )

        def result(path, reason, alt=None):
            return Decision(path, reason, mu, sigma, risk, alt or [])

        if not allowed[pos]:
            return result([], "blocked")
        d, parent = routes(pos, allowed, blank)
        if self.home not in d:
            return result([], "no_home")
        back = trace(parent, self.home)
        if seconds <= distance(back) / home_speed + reserve:
            self.returning = True
        if self.policy != "frontier":
            penalties = blank.copy()
            for p in self.rejected:
                penalties[p] = 20
            if self.policy in ("predictive", "vantage"):
                penalties += 5 * risk**2
            _, safe_parents = routes(pos, allowed, penalties)
            safer = trace(safe_parents, self.home)
            if distance(safer) / home_speed + reserve / 2 < seconds:
                back = safer
        if self.returning:
            return result(back, "home")

        # Frontier cells must be close to unknown space, with observed free
        # clearance on every side. Wider windows estimate new scan information.
        unknown = grid == UNKNOWN
        edge = ndimage.maximum_filter(unknown, size=5)
        gain = ndimage.uniform_filter(unknown.astype(float), size=13)
        candidates = [
            p
            for p in d
            if edge[p]
            and d[p] >= 2
            and p not in self.visits
            and p not in self.rejected
            and gain[p] > 0.035
        ]
        if not candidates:
            self.returning = True
            return result(back, "complete")
        plain = min(candidates, key=lambda p: d[p] - 10 * gain[p])
        alt = trace(parent, plain)
        if self.policy == "frontier":
            return result(alt, "frontier")
        if self.policy in ("vantage", "survey") and self.samples[pos] >= self.threshold:
            from .vantage import next_view

            path = next_view(
                grid,
                pos,
                allowed,
                candidates,
                risk if self.policy == "vantage" else blank,
                self.samples,
                self.threshold,
            )
            if path:
                if self.policy == "vantage":
                    # Only for the replay. Keep the same map, samples and viewpoint
                    # objective, switch off only the risk of unvisited cells.
                    alt = (
                        next_view(
                            grid,
                            pos,
                            allowed,
                            candidates,
                            blank,
                            self.samples,
                            self.threshold,
                        )
                        if compare_views
                        else []
                    )
                return result(path, "view", alt if path != alt else [])
            self.returning = True
            return result(back, "complete")
        if self.samples[pos] < self.threshold:
            # Move back along known good readings, then avoid the weak patch.
            good = [
                p for p, v in self.samples.items() if v >= self.threshold and p in d
            ]
            if good:
                return result(trace(parent, good[-1]), "retreat")
            self.returning = True
            return result(back, "home")
        if self.policy == "reactive":
            avoid = allowed.copy()
            for p in self.rejected:
                avoid[p] = False
            costs, parents = routes(pos, avoid, blank)
            choices = [p for p in candidates if p in costs]
            if not choices:
                self.returning = True
                return result(back, "complete")
            return result(
                trace(parents, min(choices, key=lambda p: costs[p] - 10 * gain[p])),
                "frontier",
            )

        # Expected weak-link distance + active learning at the frontier.
        feasible = allowed & (risk < 0.87)
        for p in self.rejected:
            feasible[p] = False
        costs, parents = routes(pos, feasible, 5 * risk**2)
        choices = [p for p in candidates if p in costs]
        if not choices:
            self.returning = True
            return result(back, "risk_limit", alt)

        def score(p):
            return costs[p] - 12 * gain[p] - 4 * sigma[p] / 17 + 16 * risk[p]

        best = min(choices, key=score)
        selected = trace(parents, best)
        if (
            selected != alt
            and max(risk[p] for p in alt[1:])
            > max(risk[p] for p in selected[1:]) + 0.05
        ):
            return result(selected, "avoid", alt)
        return result(selected, "probe" if sigma[best] > 12 else "predict")
