"""Rebuild the local dashboard and auditable run histories from cached Sionna fields."""

import argparse
import base64
import gzip
import json
import os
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
    p.add_argument("--threshold", type=float, default=-75)
    p.add_argument("--seeds", type=int, nargs="+", default=[17, 83, 41])
    p.add_argument("--output", type=Path, default=OUT)
    args = p.parse_args()
    if not 30 <= args.seconds <= 3600 or not -115 <= args.threshold <= -25:
        p.error("Use 30..3600 seconds and -115..-25 dBm")
    args.output.mkdir(exist_ok=True, parents=True)
    data = dict(budget=args.seconds, threshold=args.threshold, scenes=[])
    report = []
    for seed in args.seeds:
        walls, field = load_world(seed)
        runs = []
        for policy in POLICIES:
            run = simulate(seed, policy, args.seconds, args.threshold)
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
    (args.output / "runs.json.gz").write_bytes(payload)
    (args.output / "metrics.json").write_text(
        json.dumps(
            dict(seconds=args.seconds, threshold=args.threshold, runs=report),
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    template = (ROOT / "frontend/src/exploration.template.html").read_text()
    target = (
        ROOT / "frontend/public/exploration.html"
        if args.output == OUT
        else args.output / "index.html"
    )
    target.write_text(template.replace("__RUNS__", base64.b64encode(payload).decode()))


if __name__ == "__main__":
    main()
