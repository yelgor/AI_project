"""Rebuild the local dashboard and auditable run histories from cached Sionna fields."""

import argparse
import base64
import csv
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

os.environ["OPENBLAS_NUM_THREADS"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np

from app.exploration.planner import POLICIES
from app.exploration.sim import simulate
from app.exploration.world import OUT, load_world


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seconds", type=int, default=600)
    p.add_argument(
        "--weak-limit",
        type=float,
        nargs="+",
        default=[20, 5, 10, 30],
        help="Maximum total seconds below threshold, including return",
    )
    p.add_argument("--threshold", type=float, default=-75)
    p.add_argument("--seeds", type=int, nargs="+", default=[17, 83, 41, 101, 102, 103])
    p.add_argument("--output", type=Path, default=OUT)
    args = p.parse_args()
    if not 30 <= args.seconds <= 3600 or not -115 <= args.threshold <= -25:
        p.error("Use 30..3600 seconds and -115..-25 dBm")
    if any(not np.isfinite(value) or value < 0 for value in args.weak_limit):
        p.error("Expected a nonnegative finite weak limit")
    args.output.mkdir(exist_ok=True, parents=True)
    fields = [
        "seed",
        "limit",
        "policy",
        "coverage",
        "outage",
        "longest",
        "elapsed",
        "status",
    ]
    with (args.output / "limits.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for i, limit in enumerate(dict.fromkeys(args.weak_limit)):
            runs = benchmark(args, limit, i == 0)
            for run in runs:
                writer.writerow(dict(limit=limit, **run))
    build_player(args.output)


def benchmark(args, limit, primary):
    data = dict(
        budget=args.seconds, threshold=args.threshold, weakLimit=limit, scenes=[]
    )
    report = []
    for seed in args.seeds:
        walls, field = load_world(seed)
        runs = []
        for policy in POLICIES:
            run = simulate(seed, policy, args.seconds, args.threshold, weak_limit=limit)
            runs.append(run)
            report.append(dict(seed=seed, policy=policy, **run["summary"]))
            print(report[-1], flush=True)
        data["scenes"].append(
            dict(
                seed=seed,
                w=walls.shape[1],
                h=walls.shape[0],
                oracle=np.where(walls, 1, np.rint(field)).astype(int).ravel().tolist(),
                runs=runs,
            )
        )
    payload = gzip.compress(
        json.dumps(data, separators=(",", ":"), allow_nan=False).encode(), mtime=0
    )
    filename = "runs.json.gz" if primary else f"runs-{limit:g}s.json.gz"
    (args.output / filename).write_bytes(payload)
    if not primary:
        return report
    (args.output / "metrics.json").write_text(
        json.dumps(
            dict(
                seconds=args.seconds,
                threshold=args.threshold,
                weak_limit=limit,
                runs=report,
            ),
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    return report


def build_player(output):
    source = ROOT / "frontend/src"
    template = (source / "exploration.template.html").read_text()
    styles = "\n".join(
        (source / f).read_text()
        for f in ("style.css", "experiments.css", "exploration.css")
    )
    js = subprocess.run(
        [
            str(ROOT / "frontend/node_modules/.bin/esbuild"),
            "src/exploration.js",
            "--bundle",
            "--minify",
            "--supported:template-literal=false",
            "--format=iife",
            "--target=es2022",
        ],
        cwd=ROOT / "frontend",
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    ).stdout
    license_text = (ROOT / "frontend/node_modules/three/LICENSE").read_text()
    with (output / "limits.csv").open() as fh:
        limits = dict.fromkeys(float(r["limit"]) for r in csv.DictReader(fh))
    records = []
    for i, limit in enumerate(limits):
        filename = "runs.json.gz" if not i else f"runs-{limit:g}s.json.gz"
        data = json.loads(gzip.decompress((output / filename).read_bytes()))
        for scene in data["scenes"]:
            scene["geometry"] = json.loads((OUT / f"{scene['seed']}.json").read_text())
        payload = gzip.compress(
            json.dumps(data, separators=(",", ":")).encode(), compresslevel=5, mtime=0
        )
        records.append(
            f'<script type="application/octet-stream" data-limit="{limit:g}">{base64.b64encode(payload).decode()}</script>'
        )
    target = (
        ROOT / "frontend/public/exploration.html"
        if output == OUT
        else output / "index.html"
    )
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_text(
        template.replace("__CSS__", styles)
        .replace("__THREE_LICENSE__", license_text)
        .replace("__JS__", js)
        .replace("__RUNS__", "".join(records))
    )


if __name__ == "__main__":
    main()
