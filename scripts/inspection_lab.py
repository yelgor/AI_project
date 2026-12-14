"""Reproduce the factorial study and assemble one entirely offline Radio Lab player."""

import argparse
import base64
import csv
import gzip
import itertools
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.exploration.world import make_world
from app.inspection.controller import POLICIES
from app.inspection.mission import simulate

OUT = ROOT / "research/inspection"
FRONT = ROOT / "frontend"


def build():
    src = FRONT / "src"
    css = "\n".join(
        (src / p).read_text()
        for p in ["style.css", "experiments.css", "inspection.css"]
    )
    js = subprocess.check_output(
        [
            str(FRONT / "node_modules/.bin/esbuild"),
            "src/inspection.js",
            "--bundle",
            "--minify",
            "--supported:template-literal=false",
            "--format=iife",
            "--target=es2022",
        ],
        text=True,
        cwd=FRONT,
    )
    page = (
        (src / "inspection.template.html")
        .read_text()
        .replace("__CSS__", css)
        .replace("__JS__", js)
        .replace(
            "__DATA__", base64.b64encode((OUT / "study.json.gz").read_bytes()).decode()
        )
        .replace("__LICENSE__", (FRONT / "node_modules/three/LICENSE").read_text())
    )
    (FRONT / "public/inspection.html").write_text(page)


def record():
    OUT.mkdir(parents=True, exist_ok=True)
    data = {"scenes": {}, "runs": []}
    for seed in (41, 101):
        geometry, walls = make_world(seed)
        data["scenes"][seed] = dict(
            seed=seed,
            geometry=geometry,
            w=walls.shape[1],
            h=walls.shape[0],
            oracle=walls.astype(int).flatten().tolist(),
        )
        for policy, dynamic, (capacity, margin) in itertools.product(
            POLICIES, (True, False), ((32, 12), (9, 42), (9, 12))
        ):
            r = simulate(seed, policy, dynamic, capacity, margin=margin)
            data["runs"].append(r)
            print(r["summary"], flush=True)
    with (OUT / "results.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, list(r["summary"]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(r["summary"] for r in data["runs"])
    (OUT / "study.json.gz").write_bytes(
        gzip.compress(
            json.dumps(data, separators=(",", ":"), allow_nan=False).encode(),
            compresslevel=6,
            mtime=0,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=("record", "build"))
    task = parser.parse_args().only
    if task != "build":
        record()
    if task != "record":
        build()
