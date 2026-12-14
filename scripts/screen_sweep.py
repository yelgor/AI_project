"""Matched Sionna RT snapshots of a moving metal screen in the shadow scene."""

import json
import os
import subprocess
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("RADIO_THREADS", "1")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
from app.missions import mission

MHZ = int(os.environ.get("SWEEP_MHZ", "2400"))
OUT = ROOT / f"frontend/src/screen-{MHZ}.json"


def setup():
    scene = mission("shadow")["scene"]
    scene["radio"]["frequency_hz"] = MHZ * 1e6
    return scene


TEST = [3.0, -3.5, 0.83228]
SCREEN = dict(
    id="metal-screen",
    label="Екран",
    size=[0.25, 2, 2.3],
    center=[-2.75, -6.5, 1.15],
    yaw_rad=0,
    material="metal",
    thickness_m=0.1,
)
GRID = [
    [x / 2, y / 2, TEST[2]]
    for y in range(-12, 13)
    for x in range(-14, 15)
    if abs(y) > 4 or abs(x) > 4
]


def compute(moving, destination):
    import numpy as np
    from sionna.rt import Receiver

    from app.radio import Radio

    scene = setup()
    if moving:
        scene["objects"].append(SCREEN)
    # Sionna's ITU concrete and metal functions start at 1 GHz.
    # For the sub-GHz sensitivity study use constant properties computed
    # by the library at that boundary. Never relabel this as valid ITU data.
    if MHZ < 1000:
        scene["radio"]["frequency_hz"] = 1.0e9
    rt = Radio(scene)
    if MHZ < 1000:
        for material in rt.scene.radio_materials.values():
            material.frequency_update_callback = None
        rt.scene.frequency = MHZ * 1.0e6
        print(
            "Constant 1 GHz material coefficients, carrier",
            rt.scene.frequency,
            flush=True,
        )
    try:
        probes = [rt.receiver]
        for k in range(1, 32):
            probe = Receiver(name=f"sample{k}", position=TEST)
            rt.scene.add(probe)
            probes.append(probe)
        rows = []
        for y in [-6.5 + i * 0.5 for i in range(13)] if moving else [None]:
            if moving:
                rt.scene.objects["building_2"].position = [
                    SCREEN["center"][0],
                    y,
                    SCREEN["center"][2],
                ]
            values = []
            for start in range(0, len(GRID), len(probes)):
                batch = GRID[start : start + len(probes)]
                for rx, p in zip(probes, batch):
                    rx.position = p
                paths = rt.solver(
                    rt.scene,
                    **scene["radio"]["solver"],
                    specular_reflection=True,
                    refraction=True,
                    diffraction=True,
                    edge_diffraction=True,
                )
                a, _ = paths.cir(normalize_delays=False, out_type="numpy")
                assert a.shape[0] == len(probes)
                gains = np.abs(a.reshape(len(probes), -1).sum(axis=1)) ** 2
                values.extend(
                    round(scene["radio"]["tx_power_dbm"] + 10 * np.log10(float(g)), 3)
                    if g > 0
                    else None
                    for g in gains[: len(batch)]
                )
            rows.append(dict(y=y, db=values))
            print(y, values[GRID.index(TEST)], len(values), flush=True)
        destination.write_text(json.dumps(rows, allow_nan=False))
    finally:
        rt.close()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        compute(sys.argv[1] == "moving", Path(sys.argv[2]))
    else:
        data = dict(
            scene=setup(),
            screen=SCREEN,
            grid=GRID,
            probe=GRID.index(TEST),
            step=0.5,
            engine=version("sionna-rt"),
            material_mhz=max(MHZ, 1000),
        )
        with tempfile.TemporaryDirectory() as directory:
            for kind in ["empty", "moving"]:
                dest = Path(directory) / kind
                subprocess.run([sys.executable, __file__, kind, str(dest)], check=True)
                data[kind] = json.loads(dest.read_text())
        OUT.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
        )
