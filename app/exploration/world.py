"""Simulator only. No scene, transmitter, or field is passed to Explorer."""

import json
import random
from pathlib import Path

import numpy as np

from app.scenario import normalize

from .planner import RES

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "research/exploration"
BASE = (5, 5)  # row, column
SHAPE = (56, 67)


def make_world(seed):
    """Random connected room graph plus nine cycles, offset gates and equipment."""
    rng = random.Random(seed)
    walls = np.zeros(SHAPE, dtype=bool)
    objects = [
        dict(id="floor", material="concrete", size=[35, 30, 0.2], center=[14, 11, -0.1])
    ]

    def box(y, x, h, w, material):
        assert not walls[y : y + h, x : x + w].any()
        walls[y : y + h, x : x + w] = True
        objects.append(
            dict(
                id=f"bay-{len(objects)}",
                material=material,
                center=[
                    (x + (w - 1) / 2 - BASE[1]) * RES,
                    (y + (h - 1) / 2 - BASE[0]) * RES,
                    1.75,
                ],
                size=[w * RES, h * RES, 3.5],
                thickness_m=0.2,
            )
        )

    # Draw horizontal walls continuously through intersections.
    for y in (0, 55):
        box(y, 0, 1, 67, "concrete")
    for x in (0, 66):
        box(1, x, 54, 1, "concrete")
    edges = [
        (i, j)
        for i in range(30)
        for j in (i + 1, i + 6)
        if j < 30 and (j == i + 6 or i // 6 == j // 6)
    ]
    rng.shuffle(edges)
    groups = list(range(30))
    closed = []
    for i, j in edges:
        if groups[i] == groups[j]:
            closed.append((i, j))
        else:
            a, b = groups[i], groups[j]
            groups = [a if k == b else k for k in groups]
    closed = set(rng.sample(closed, len(closed) - 9))
    for i, j in edges:
        y, x = divmod(j, 6)
        horizontal = j == i + 6
        length = 11 if horizontal and x > 0 else 10
        offset = 11 * x + (1 if x == 0 else 0) if horizontal else 11 * y + 1
        gate = rng.choice([4, 5, 6])
        start = rng.choice([1, length - gate - 1, (length - gate) // 2])
        segments = (
            [(0, length)] if (i, j) in closed else [(0, start), (start + gate, length)]
        )
        for lo, hi in segments:
            mat = rng.choice(["concrete", "brick", "metal"])
            if horizontal:
                box(11 * y, offset + lo, 1, hi - lo, mat)
            else:
                box(offset + lo, 11 * x, hi - lo, 1, mat)
    for i in rng.sample(range(1, 30), 7):
        y, x = divmod(i, 6)
        h, w = rng.choice([(2, 4), (4, 2), (2, 2)])
        box(11 * y + 6 - h // 2, 11 * x + 6 - w // 2, h, w, "metal")
    scene = normalize(
        dict(
            version=2,
            name=f"Foundry-{seed}",
            objects=objects,
            tx=dict(position=[0, 0, 2.25]),
            rx=dict(mode="husky", mount_position=[0, 0, 0.75]),
            robot=dict(position=[0, 0, 0.3]),
            radio=dict(
                tx_power_dbm=20,
                solver=dict(
                    seed=42,
                    max_depth=4,
                    samples_per_src=12000,
                    max_num_paths_per_src=12000,
                ),
            ),
        )
    )
    return scene, walls


def sample_field(seed):
    from importlib.metadata import version

    from app.radio import Radio, export_gazebo

    scene, walls = make_world(seed)
    OUT.mkdir(exist_ok=True, parents=True)
    export_gazebo(scene, OUT / f"{seed}.sdf")
    (OUT / f"{seed}.json").write_text(json.dumps(scene, indent=2) + "\n")
    field = np.full(walls.shape, np.nan)
    model = Radio(scene)
    try:
        from sionna.rt import Receiver

        receivers = [model.receiver]
        for k in range(1, 32):
            rx = Receiver(name=f"probe{k}", position=[0, 0, 0.85])
            model.scene.add(rx)
            receivers.append(rx)
        cells = np.argwhere(~walls)
        for n in range(0, len(cells), len(receivers)):
            batch = cells[n : n + len(receivers)]
            for rx, (r, c) in zip(receivers, batch):
                rx.position = [
                    float((c - BASE[1]) * RES),
                    float((r - BASE[0]) * RES),
                    0.85,
                ]
            paths = model.solver(
                model.scene,
                **scene["radio"]["solver"],
                specular_reflection=True,
                refraction=True,
                diffraction=True,
                edge_diffraction=True,
            )
            a, _ = paths.cir(normalize_delays=False, out_type="numpy")
            assert a.shape[0] == len(receivers)
            power = abs(a.reshape(len(receivers), -1).sum(axis=1)) ** 2
            field[tuple(batch.T)] = 20 + 10 * np.log10(
                np.maximum(1e-14, power[: len(batch)])
            )
            if n % 320 == 0:
                print(seed, n, field[tuple(batch[0])], flush=True)
    finally:
        model.close()
    np.savez_compressed(
        OUT / f"{seed}.npz",
        field=field,
        walls=walls,
        solver=version("sionna-rt"),
        scene=json.dumps(scene, sort_keys=True),
    )
    print(np.nanpercentile(field, [0, 25, 50, 75, 100]))


def load_world(seed):
    scene, walls = make_world(seed)
    with np.load(OUT / f"{seed}.npz") as data:
        if (
            not np.array_equal(walls, data["walls"])
            or json.loads(str(data["scene"])) != scene
        ):
            raise ValueError("Sionna field does not match the scene")
        return walls, data["field"]


if __name__ == "__main__":
    import sys

    sample_field(int(sys.argv[1]))
