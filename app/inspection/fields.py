"""Derive display-only RF layers from finished missions. Never called by the planner."""

import base64
import math

import numpy as np

from app.exploration.planner import FREE, UNKNOWN, posterior
from app.exploration.world import BASE, load_world


def forecast(run, shape):
    """Replay the controller's sample retention with the rounded logged RSSI."""
    grid = np.full(shape, UNKNOWN, np.int8)
    samples = {}
    frames = []
    for frame in run["frames"]:
        for j, state in frame["delta"]:
            grid.flat[j] = state
        pos = divmod(frame["pos"], shape[1])
        if "relay" in frame["events"]:
            samples.clear()
        for q, (_, t) in list(samples.items()):
            if frame["t"] - t > 45 or (
                "change" in frame["events"] and math.dist(q, pos) < 10
            ):
                del samples[q]
        samples.pop(pos, None)
        samples[pos] = (frame["db"], frame["t"])
        values = {q: v for q, (v, _) in samples.items()}
        mu, _, _ = posterior(values, np.argwhere(grid == FREE), -75, grid, BASE)
        # Half-dB quantization in the same row-major order as loadFrames().
        payload = np.rint((mu.clip(-120, 7.5) + 120) * 2).astype("u1")
        frames.append(base64.b64encode(payload).decode())
    return frames


def direct_layer(seed, runs):
    """For each moving object's footprint, cache affected direct-link cells."""
    walls, field = load_world(seed)
    footprints = {
        tuple(indices)
        for run in runs
        for frame in run["frames"]
        for indices in frame["objects"].values()
    }
    masks = {cells: [] for cells in footprints}
    for j in np.flatnonzero(~walls):
        pos = divmod(int(j), walls.shape[1])
        n = max(2, math.ceil(math.dist(BASE, pos) * 3))
        line = np.rint(np.linspace(BASE, pos, n)).astype(int)
        ray = set(line[:, 0] * walls.shape[1] + line[:, 1])
        for cells in footprints:
            if not ray.isdisjoint(cells):
                masks[cells].append(int(j))
    return {
        "static": [
            None if wall else float(v) for wall, v in zip(walls.flat, field.flat)
        ],
        "masks": {",".join(map(str, cells)): ids for cells, ids in masks.items()},
    }


def layers(data):
    forecasts = []
    direct = {}
    for seed, scene in data["scenes"].items():
        runs = [r for r in data["runs"] if r["summary"]["seed"] == int(seed)]
        direct[seed] = direct_layer(int(seed), runs)
    for run in data["runs"]:
        scene = data["scenes"][str(run["summary"]["seed"])]
        forecasts.append(forecast(run, (scene["h"], scene["w"])))
    return {"direct": direct, "forecasts": forecasts}
