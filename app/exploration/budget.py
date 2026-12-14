"""Shared return reserve for the static, deterministic grid simulator."""

import math

import numpy as np
from scipy.ndimage import binary_erosion

from .planner import FREE, RES, SPEED, distance, routes, trace


class ReturnBudget:
    """Save a feasible way home over measured cells after every accepted move.

    For an unmeasured next cell, reserve a whole weak step. A step back
    enters the already measured previous cell. No oracle is used here.
    """

    def __init__(self, home, threshold):
        self.home = home
        self.threshold = threshold
        self.path = [home]

    def cost(self, path, readings):
        return sum(
            math.dist(p, q) * RES / SPEED
            for p, q in zip(path, path[1:])
            if readings[q] < self.threshold
        )

    def refresh(self, grid, readings, seconds, weak):
        mask = np.zeros_like(grid, dtype=bool)
        penalty = np.zeros_like(grid, dtype=float)
        for p, v in readings.items():
            mask[p] = True
            penalty[p] = 50.0 if v < self.threshold else 0.0
        free = binary_erosion(grid == FREE, np.ones((3, 3)))
        _, parent = routes(self.path[0], mask & free, penalty, free)
        other = trace(parent, self.home)
        if (
            distance(other) / SPEED <= seconds + 1e-8
            and self.cost(other, readings) <= weak + 1e-8
        ):
            self.path = other

    def advance(self, q, readings, seconds, weak):
        pos = self.path[0]
        dt = math.dist(pos, q) * RES / SPEED
        path = self.path[self.path.index(q) :] if q in self.path else [q, *self.path]
        debit = dt if q not in readings or readings[q] < self.threshold else 0.0
        if (
            dt + distance(path) / SPEED > seconds + 1e-8
            or debit + self.cost(path, readings) > weak + 1e-8
        ):
            return False
        self.path = path
        return True
