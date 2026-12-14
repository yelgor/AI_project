"""Illustrative energy envelopes, not calibrated Husky battery specifications."""

import math


class Battery:
    def __init__(self, capacity):
        self.capacity = capacity
        self.parts = dict(drive=0.0, turn=0.0, sensors=0.0, compute=0.0, radio=0.0)
        self.heading = 0.0

    @property
    def left(self):
        return self.capacity - sum(self.parts.values())

    def step(self, p, q, dt, scanning, busy):
        if p != q:
            heading = math.atan2(q[0] - p[0], q[1] - p[1])
            angle = abs(math.remainder(heading - self.heading, 2 * math.pi))
            self.parts["turn"] += angle * 14 / 3600
            self.parts["drive"] += 112 * dt / 3600
            self.heading = heading
        self.parts["sensors"] += (35 if scanning else 18) * dt / 3600
        self.parts["compute"] += (32 if scanning else 23) * dt / 3600
        self.parts["radio"] += (3 * dt + 9 * busy) / 3600

    @staticmethod
    def reserve(seconds, margin=12):
        # Upper envelope for a move (including a pi turn per second) plus slack.
        return (211 * (seconds + margin) + 56 * 12) / 3600
