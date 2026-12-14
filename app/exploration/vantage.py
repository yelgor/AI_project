"""Next-best views from what the robot has seen, with a soft radio penalty."""

import numpy as np

from .planner import UNKNOWN, WALL, routes, trace

_angles = np.arange(72) * np.pi / 36
_offsets = np.rint(
    np.array([np.sin(_angles), np.cos(_angles)])[:, :, None] * np.arange(1, 12.1, 0.5)
).astype(int)


def visible_gain(grid, points):
    """Count unseen cells along sampled rays until the first observed wall."""
    y, x = np.asarray(points).T[:, :, None, None] + _offsets[:, None, :, :]
    y = y.clip(0, grid.shape[0] - 1)
    x = x.clip(0, grid.shape[1] - 1)
    values = grid[y, x]
    first_unknown = (values == UNKNOWN) & (
        np.maximum.accumulate(values == WALL, axis=2) == 0
    )
    # Optimistic visibility, each unknown counts once. Unseen walls can shorten it.
    ids = y * grid.shape[1] + x
    return np.array([len(np.unique(i[m])) for i, m in zip(ids, first_unknown)])


def next_view(grid, pos, allowed, candidates, risk, samples, threshold):
    weight = risk.copy()
    for p, v in samples.items():
        weight[p] = float(v < threshold)
    navigable = allowed.copy()
    for p, v in samples.items():
        if v < threshold:
            navigable[p] = False
    costs, parents = routes(pos, navigable, 8 * weight**2 + weight)
    candidates = [p for p in candidates if p in costs]
    if not candidates:
        return []
    # Roughly a single scan's perimeter worth of alternatives, then ray cast.
    options = sorted(candidates, key=costs.get)[:100]
    information = visible_gain(grid, options)

    def score(item):
        p, gain = item
        return (gain + 5) / (costs[p] + 5 + 10 * weight[p])

    chosen = max(zip(options, information), key=score)[0]
    return trace(parents, chosen)
