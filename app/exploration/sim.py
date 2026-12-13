"""Reproducible grid benchmark with ideal odometry, finite LiDAR and Sionna point queries."""

import math

import numpy as np
from scipy.ndimage import binary_erosion

from .planner import FREE, RES, SPEED, UNKNOWN, WALL, Explorer
from .world import BASE, load_world


def rays():
    angles = np.arange(360) * math.pi / 180
    steps = np.arange(0.1, 12.01, 0.15)
    return np.rint(
        np.array([np.sin(angles), np.cos(angles)])[:, :, None] * steps
    ).astype(int)


BEAMS = rays()


def scan(walls, pos, grid):
    y, x = BEAMS + np.array(pos)[:, None, None]
    y, x = y.clip(0, grid.shape[0] - 1), x.clip(0, grid.shape[1] - 1)
    hit = walls[y, x]
    visible = (np.cumsum(hit, axis=1) - hit) == 0
    grid[y[visible], x[visible]] = hit[visible].astype(int)


def evaluate(pairs):
    if not pairs:
        return dict(n=0, precision=None, recall=None, brier=None)
    risk, actual = np.array(pairs).T
    tp = int(((risk >= 0.5) & (actual == 1)).sum())
    return dict(
        n=len(pairs),
        precision=round(tp / sum(risk >= 0.5), 3) if any(risk >= 0.5) else None,
        recall=round(tp / sum(actual), 3) if any(actual) else None,
        brier=round(float(np.mean((risk - actual) ** 2)), 3),
    )


def simulate(seed, policy, budget=600.0, threshold=-75.0, record=True):
    walls, field = load_world(seed)
    grid = np.full(walls.shape, UNKNOWN, dtype=np.int8)
    traversable = binary_erosion(~walls, np.ones((3, 3)))
    robot = Explorer(policy, BASE, threshold)
    pos = BASE
    elapsed = outage = longest = weak = length = 0.0
    history, frames, pairs = [], [], []
    assessed = np.zeros(grid.shape, dtype=bool)
    blind = []
    events = {"avoid": 0, "retreat": 0, "probe": 0}

    def index(p):
        return int(p[0] * grid.shape[1] + p[1])

    def sense():
        scan(walls, pos, grid)
        robot.observe(pos, float(field[pos]))
        history.append(
            [
                round(elapsed, 3),
                index(pos),
                round(float(field[pos]), 2),
                round(length, 2),
                round(outage, 2),
                round(100 * (grid == FREE).sum() / (~walls).sum(), 2),
            ]
        )

    sense()
    status = "timeout"
    while elapsed < budget:
        action = robot.decide(grid, pos, budget - elapsed)
        # Score every newly forecast free location once, including avoided areas.
        eligible = (grid == FREE) & ~assessed
        for point in robot.samples:
            eligible[point] = False
        blind.extend(
            zip(action.risk[eligible], (field[eligible] < threshold).astype(float))
        )
        assessed |= grid == FREE
        if record:
            seen = np.flatnonzero(grid.ravel() == FREE)

            def encode(a, scale=1):
                return np.rint(a.ravel()[seen] * scale).astype(int).tolist()

            frames.append(
                dict(
                    i=len(history) - 1,
                    reason=action.reason,
                    path=list(map(index, action.path)),
                    alt=list(map(index, action.alternative)),
                    walls=np.flatnonzero(grid.ravel() == WALL).tolist(),
                    free=seen.tolist(),
                    mu=encode(action.mu),
                    std=encode(action.sigma),
                    risk=encode(action.risk, 100),
                )
            )
        if len(action.path) < 2:
            status = "returned" if robot.returning and pos == BASE else action.reason
            break
        if action.reason in events:
            events[action.reason] += 1
        # Replan at most six grid steps later. React immediately on crossing the threshold.
        for q in action.path[1:7]:
            step = math.dist(pos, q) * RES
            dt = step / SPEED
            if elapsed + dt > budget:
                break
            assert traversable[q] and grid[q] == FREE
            if q not in robot.samples:
                pairs.append((action.risk[q], float(field[q] < threshold)))
            before = field[pos]
            pos = q
            length += step
            elapsed += dt
            if field[q] < threshold:
                weak += dt
                longest = max(longest, weak)
                outage += dt
            else:
                weak = 0.0
            sense()
            if (
                not robot.returning
                and policy != "frontier"
                and before >= threshold > field[q]
            ):
                break
        if elapsed + 1 > budget:
            break
        if budget - elapsed < math.sqrt(2) and step / SPEED > budget - elapsed:
            break
    if pos == BASE and len(history) > 1:
        status = "returned"
    summary = dict(
        status=status,
        elapsed=round(elapsed, 2),
        outage=round(outage, 2),
        longest=round(longest, 2),
        distance=round(length, 2),
        coverage=history[-1][-1],
        connected_area=round(
            float(((grid == FREE) & (field >= threshold)).sum() * RES**2), 2
        ),
        visited=len(robot.samples),
        next_visit=evaluate(pairs),
        prediction=evaluate(blind),
        events=events,
    )
    return dict(policy=policy, summary=summary, history=history, frames=frames)
