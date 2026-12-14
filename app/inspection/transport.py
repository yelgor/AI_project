"""A reproducible application-layer queue. Sizes in KiB, times in seconds."""

import math
import random
from dataclasses import dataclass

DEADLINE = 30
REPORT_KIB = 768


@dataclass
class Message:
    sent: float
    kind: str
    payload: int
    left: int


class Transport:
    """Reports and ordered map deltas are reliable. Camera packets are disposable."""

    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.pending = []
        self.inflight = []
        self.reports = {}
        self.map_index = -1
        self.issued = -1
        self.frames = 0
        self.failed = self.attempts = 0
        self.delay = None
        self.last_map = -1
        self.dirty_cells = 0

    def report(self, now, item):
        self.reports[item] = [now, None]
        self.pending.append(Message(now, "report", item, REPORT_KIB))

    def advance(self, t, dt, db, index, changes):
        # A map packet group holds all changes since the previous group.
        self.dirty_cells += changes
        if self.issued < 0 or t - self.issued >= 3 or self.dirty_cells >= 50:
            self.pending.append(
                Message(t, "map", index, 32 + math.ceil(self.dirty_cells * 0.5))
            )
            self.dirty_cells = 0
            self.issued = t
        self.frames += 1
        self.pending.append(Message(t, "video", self.frames, 128))
        # One 1 KiB payload per attempt. One camera group per movement tick.
        self.pending.sort(key=lambda m: ("report", "map", "video").index(m.kind))
        rate = 0 if db < -91 else 1050 / (1 + math.exp(-(db + 72) / 4))
        loss = 1 / (1 + math.exp((db + 79) / 3))
        latency = 0.04 + loss * 0.48
        self.rate = rate
        self.loss = loss
        self.video = 0
        ok = 0
        sent = 0
        slots = int(dt * rate)
        for j in range(slots):
            if not self.pending:
                break
            m = self.pending[0]
            sent += 1
            if self.rng.random() < loss:
                self.failed += 1
                if m.kind != "video":
                    continue
            else:
                ok += 1
                if m.kind == "video":
                    self.video += 1
            m.left -= 1
            if not m.left:
                self.inflight.append((t + (j + 1) / rate + latency, m))
                self.pending.pop(0)
        self.pending = [m for m in self.pending if m.kind != "video"]
        self.attempts += sent
        self.goodput = ok * 8192 / dt / 1e6
        self.busy = sent / rate if rate else 0
        self.quality = round(100 * self.video / 128)
        self.queued = sum(m.left for m in self.pending)
        for arrived, m in sorted(self.inflight, key=lambda a: a[0]):
            if arrived > t + dt:
                continue
            if m.kind == "report":
                self.reports[m.payload][1] = arrived
            elif m.kind == "map":
                if m.payload > self.map_index:
                    self.map_index = m.payload
                    self.last_map = m.sent
            else:
                continue
            self.delay = arrived - m.sent
        self.inflight = [a for a in self.inflight if a[0] > t + dt]

    def timely(self):
        return sum(
            end is not None and end - start <= DEADLINE
            for start, end in self.reports.values()
        )
