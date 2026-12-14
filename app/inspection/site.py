"""World-side effects and observation geometry for two recorded foundries."""

import math

import numpy as np
from scipy.ndimage import binary_erosion

from app.exploration.planner import FREE, prior
from app.exploration.sim import BEAMS
from app.exploration.world import BASE


def equipment(walls):
    # These are floor-mounted inspection tags, not blocking solids. The policy
    # only receives their positions on first sight.
    sites = np.argwhere(binary_erosion(~walls, np.ones((3, 3))))
    rooms = [
        (0, 1),
        (1, 0),
        (1, 1),
        (2, 0),
        (2, 1),
        (1, 3),
        (1, 2),
        (2, 2),
        (3, 1),
        (2, 3),
    ]
    return [
        tuple(
            map(
                int,
                sites[
                    np.argmin(np.linalg.norm(sites - (11 * r + 6, 11 * c + 6), axis=1))
                ],
            )
        )
        for r, c in rooms
    ]


def reveal(walls, pos, grid):
    y, x = BEAMS + np.array(pos)[:, None, None]
    y = y.clip(0, grid.shape[0] - 1)
    x = x.clip(0, grid.shape[1] - 1)
    hit = walls[y, x]
    visible = (np.cumsum(hit, axis=1) - hit) == 0
    sight = np.zeros_like(walls)
    sight[y[visible], x[visible]] = True
    grid[sight] = walls[sight].astype(int)
    return sight


def in_sight(a, b, grid):
    n = max(2, int(math.dist(a, b) * 4) + 1)
    line = np.rint(np.linspace(a, b, n)).astype(int)
    return bool((grid[line[:, 0], line[:, 1]] == FREE).all())


def objects(walls, t, pos, dynamic, previous):
    if not dynamic:
        return {}, 0
    # An occupied doorway delays closing, the truck gives way, and a move
    # of the container is postponed while the robot is in its new footprint.
    gate = [(11, c) for c in range(1, 11) if not walls[11, c]]
    desired = 2 + abs(7 - int(t / 2) % 14)
    old = previous.get("truck", [(8, desired)])[0][1]
    truck = [(8, old + int(np.sign(desired - old)))]
    crate = [(y, x) for y in (15, 16) for x in ((13, 14) if t % 110 < 55 else (19, 20))]
    result = {}
    for key, cells in [
        ("door", gate if 12 <= t % 110 < 48 else []),
        ("truck", truck),
        ("crate", crate),
    ]:
        cells = [p for p in cells if not walls[p]]
        if cells and min(math.dist(pos, p) for p in cells) > 1.45:
            result[key] = cells
        elif key in previous and key != "door":
            result[key] = previous[key]
    return result, (24 if 84 <= t % 180 < 116 else 0)


def link(a, b, grid):
    return float(prior(grid, a, np.array([b]))[0])


def network(field, active, relays, obstacles, fade, pos):
    # Cached Sionna field for the base. Dynamic objects add attenuation if
    # they intersect the path. Relays use a separate wall-loss approximation.
    def direct(p):
        n = max(2, math.ceil(math.dist(BASE, p) * 3))
        line = set(map(tuple, np.rint(np.linspace(BASE, p, n)).astype(int)))
        extra = sum(16 for cells in obstacles.values() if line.intersection(cells))
        return max(-120.0, float(field[p]) - extra - fade)

    nodes = []
    for p in [*relays, pos]:
        links = [direct(p)] + [
            min(db, link(q, p, active) - fade) for q, (db, _) in zip(relays, nodes)
        ]
        k = int(np.argmax(links))
        nodes.append((links[k], k))
    return (
        nodes[-1][0],
        nodes[-1][1],
        nodes[0][0] if not relays else direct(pos),
        nodes[:-1],
    )
