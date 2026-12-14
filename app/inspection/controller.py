"""Controller boundary. Nothing here receives the world, tag list or Sionna field."""

import math

import numpy as np
from scipy.ndimage import binary_erosion, maximum_filter

from app.exploration.planner import FREE, UNKNOWN, posterior, prior, routes, trace
from app.exploration.vantage import visible_gain
from app.exploration.world import BASE

from .site import in_sight

POLICIES = ("off", "distance", "reactive", "predictive")


def relay_decision(policy, pos, dbm, relays, grid, samples):
    if policy not in POLICIES:
        raise ValueError(policy)
    if policy == "off" or len(relays) >= 2 or dbm < -75:
        return False, 0
    separation = min(math.dist(q, pos) * 0.5 for q in [BASE, *relays])
    if policy == "distance":
        return separation >= 9, 0
    if policy == "reactive":
        return separation >= 4 and dbm <= -65, 0
    if separation < 5 or dbm < -68:
        return False, 0
    # Counterfactual service at known free points. No hidden field queries.
    cells = np.argwhere(grid == FREE)
    mu, _, _ = posterior(samples, cells, -75, grid, BASE)
    local = np.minimum(dbm, prior(grid, pos, cells))
    gain = int(((mu < -75) & (local >= -70)).sum())
    return gain >= 52, gain


def safest_route(grid, pos, backtrack):
    clear = binary_erosion(grid == FREE, np.ones((3, 3)))
    costs, parent = routes(pos, clear, np.zeros(grid.shape))
    if BASE in costs:
        return trace(parent, BASE), True
    # If a passage was closed in the last scan, move to the earliest
    # reachable measured position and reobserve the obstruction.
    for q in backtrack:
        if q in costs:
            return trace(parent, q), False
    return [pos], False


def plan(grid, pos, targets, samples, visits):
    clear = binary_erosion(grid == FREE, np.ones((3, 3)))
    cells = np.argwhere(grid == FREE)
    _, _, p = posterior(samples, cells, -75, grid, BASE)
    risk = np.zeros_like(grid, dtype=float)
    risk[tuple(cells.T)] = p
    # Inspection can require crossing weak patches. Retain a finite penalty.
    costs, parent = routes(pos, clear, 1.8 * risk**2)
    choices = []
    for tag, point in targets.items():
        for q in costs:
            if math.dist(q, point) <= 4 and in_sight(q, point, grid):
                choices.append((costs[q] + 3 * risk[q], tag, q))
    if choices:
        _, tag, q = min(choices)
        return trace(parent, q), "approach", tag
    edge = maximum_filter(grid == UNKNOWN, size=5)
    options = sorted((q for q in costs if edge[q] and q not in visits), key=costs.get)[
        :65
    ]
    if not options:
        return [pos], "exhausted", None
    gains = visible_gain(grid, options)
    destination = max(
        zip(options, gains),
        key=lambda item: (item[1] + 5) / (costs[item[0]] + 6 + 6 * risk[item[0]]),
    )[0]
    return trace(parent, destination), "explore", None
