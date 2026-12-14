"""Sense, plan, execute one grid step, deliver packets and integrate energy."""

import math

import numpy as np

from app.exploration.planner import UNKNOWN
from app.exploration.world import BASE, load_world

from .controller import plan, relay_decision, safest_route
from .power import Battery
from .site import equipment, in_sight, network, objects, reveal
from .transport import Transport


def simulate(
    seed=41, policy="predictive", dynamic=True, capacity=32, seconds=600, margin=12
):
    if not math.isfinite(margin) or margin < 0:
        raise ValueError("Invalid margin")
    if not math.isfinite(capacity) or capacity <= 0 or not 1 <= seconds <= 3600:
        raise ValueError("Invalid energy or time budget")
    walls, field = load_world(seed)
    tags = equipment(walls)

    def index(p):
        return int(p[0] * walls.shape[1] + p[1])

    grid = np.full(walls.shape, UNKNOWN, dtype=np.int8)
    link = Transport(seed)
    battery = Battery(capacity)
    pos = BASE
    t = 0.0
    samples = {}
    ages = {}
    visits = {}
    found = {}
    relays = []
    frames = []
    path = []
    phase = "explore"
    target = None
    scanning = None
    progress = 0
    retreat = None
    home = [BASE]
    connected = True
    replan = 0
    went = 0.0
    weak = 0.0
    last = None
    obstacles = {}
    while t <= seconds + 1e-8:
        before = grid.copy()
        obstacles, fade = objects(walls, t, pos, dynamic, obstacles)
        active = walls.copy()
        for footprint in obstacles.values():
            for q in footprint:
                active[q] = True
        visible = reveal(active, pos, grid)
        changed = np.flatnonzero((before != grid).ravel())
        delta = [[int(j), int(grid.flat[j])] for j in changed]
        modified = any(before.flat[j] != UNKNOWN for j in changed)
        db, source, direct, nodes = network(
            field, active.astype(int), relays, obstacles, fade, pos
        )
        events = []
        if modified:
            events.append("change")
            replan = 0
        if last is not None and abs(db - last) > 18:
            events.append("shift")
            replan = 0
        # Forget obsolete channel observations and refresh the local reading.
        for q in list(samples):
            if t - ages[q] > 45 or (modified and math.dist(q, pos) < 10):
                del samples[q]
        samples.pop(pos, None)
        samples[pos] = db
        ages[pos] = t
        visits[pos] = visits.get(pos, 0) + 1
        for k, q in enumerate(tags):
            if k not in found and visible[q] and not active[q]:
                found[k] = q
                events.append("found")
                replan = 0
        if scanning is not None and progress >= 5:
            link.report(t, scanning)
            events.append("report")
            scanning = None
            progress = 0
            replan = 0
        remaining = {k: q for k, q in found.items() if k not in link.reports}
        if not retreat and len(link.reports) == len(tags):
            retreat = "done"
        if replan <= 0 or len(path) < 2 or modified:
            home, connected = safest_route(grid, pos, visits)
        back = sum(math.dist(a, b) for a, b in zip(home, home[1:]))
        reserve = battery.reserve(back, margin)
        if not retreat:
            if battery.left <= reserve:
                retreat = "energy"
            elif seconds - t <= back + 18:
                retreat = "time"
        if retreat and phase != "return":
            events.append(retreat)
        gain = 0
        if not retreat:
            deploy, gain = relay_decision(policy, pos, db, relays, grid, samples)
            if deploy:
                relays.append(pos)
                db, source, direct, nodes = network(
                    field, active.astype(int), relays, obstacles, fade, pos
                )
                samples = {pos: db}
                ages = {pos: t}
                events.append("relay")
                replan = 0
        if retreat:
            phase = "return"
            path = home.copy()
            target = None
            scanning = None
            progress = 0
        else:
            near = [
                k
                for k, q in remaining.items()
                if math.dist(q, pos) <= 4
                and visible[q]
                and not active[q]
                and in_sight(pos, q, grid)
            ]
            if scanning not in near:
                scanning = near[0] if near else None
                progress = 0
            if scanning is not None:
                path = [pos]
                target = scanning
                phase = "scan"
                if not progress:
                    events.append("scan")
            elif replan <= 0 or len(path) < 2:
                path, phase, target = plan(grid, pos, remaining, samples, visits)
                replan = 5
                if phase == "exhausted":
                    retreat = "exhausted"
                    phase = "return"
                    path = home.copy()
                    events.append(retreat)
        # Only move through observed free clearance. Moving objects are
        # stationary over this tick and checked again on the next tick.
        q = path[1] if len(path) > 1 else pos
        y, x = q
        if (grid[y - 1 : y + 2, x - 1 : x + 2] != 0).any():
            q = pos
            events.append("wait")
            replan = 0
        if q != pos:
            assert not active[y - 1 : y + 2, x - 1 : x + 2].any()
        dt = max(1, math.dist(pos, q))
        finished = bool(retreat and pos == BASE)
        if finished:
            events.append("home")
        if battery.left < 0.06 * dt and not finished:
            events.append("empty")
        snapshot = dict(
            t=round(t, 3),
            pos=index(pos),
            db=round(db, 1),
            direct=round(direct, 1),
            source=source,
            relays=[index(a) for a in relays],
            uplink=[round(a[0], 1) for a in nodes],
            gain=gain,
            objects={k: list(map(index, v)) for k, v in obstacles.items()},
            fade=fade,
            phase=phase,
            events=events,
            target=target,
            progress=progress,
            found={str(k): index(q) for k, q in found.items()},
            reports={
                str(k): [round(a, 3), None if b is None else round(b, 3)]
                for k, (a, b) in link.reports.items()
            },
            timely=link.timely(),
            path=list(map(index, path)),
            delta=delta,
            operator=link.map_index,
            age=round(t - link.last_map, 1) if link.last_map >= 0 else None,
            rate=round(getattr(link, "goodput", 0), 2),
            queue=getattr(link, "queued", 0),
            video=getattr(link, "quality", 0),
            delay=None if link.delay is None else round(link.delay, 2),
            loss=round(100 * link.failed / max(1, link.attempts), 2),
            energy=round(battery.left, 4),
            reserve=round(reserve, 4),
            connected=connected,
            parts={key: round(val, 5) for key, val in battery.parts.items()},
            distance=round(went, 2),
            weak=round(weak, 2),
        )
        frames.append(snapshot)
        if finished or "empty" in events or t + dt > seconds + 1e-8:
            break
        link.advance(t, dt, db, len(frames) - 1, len(delta))
        battery.step(pos, q, dt, scanning is not None, link.busy)
        if scanning is not None:
            progress += 1
        if db < -75:
            weak += dt
        went += math.dist(pos, q) * 0.5
        if q != pos:
            path = path[1:]
            home = [q, *home] if q not in home else home[home.index(q) :]
        t += dt
        pos = q
        replan -= 1
        last = db
    summary = dict(
        seed=seed,
        policy=policy,
        dynamic=dynamic,
        capacity=capacity,
        margin=margin,
        returned=finished,
        reason=retreat or "limit",
        elapsed=round(t, 2),
        tags=len(found),
        inspected=len(link.reports),
        received=sum(end is not None for _, end in link.reports.values()),
        timely=link.timely(),
        relays=len(relays),
        weak=round(weak, 2),
        distance=round(went, 2),
        remaining=round(battery.left, 3),
        maxAge=max(f["age"] or 0 for f in frames),
        maxQueue=max(f["queue"] for f in frames),
    )
    return dict(summary=summary, frames=frames)
