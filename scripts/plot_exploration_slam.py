"""Render three SLAM snapshots and the observed radio trace from a Gazebo JSONL run."""

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = [
        json.loads(line)
        for line in args.log.read_text().splitlines()
        if line.startswith("{")
    ]
    maps = [row for row in rows if row["event"] == "map"]
    poses = [row for row in rows if row["event"] == "pose"]
    if not poses or not maps:
        raise ValueError("Requires a log with map and pose events")

    def xy(indices):
        a = np.asarray(indices, dtype=int)
        return (a % 161 - 80) * 0.5, (a // 161 - 80) * 0.5

    x, y = xy(maps[-1]["free"] + maps[-1]["walls"])
    scale = max(np.ptp(x), np.ptp(y)) + 2
    cx, cy = (x.max() + x.min()) / 2, (y.max() + y.min()) / 2
    plt.rcParams["axes.edgecolor"] = "#c2d3ba"
    fig = plt.figure(figsize=(13, 6.7), layout="constrained", facecolor="#fafbf6")
    spec = fig.add_gridspec(2, 3, height_ratios=[3, 1])
    fig.suptitle(
        "HUSKY A200   /   Gazebo  ·  SLAM Toolbox  ·  Nav2", color="#244e3c", size=18
    )
    for j, m in enumerate([maps[0], maps[len(maps) // 2], maps[-1]]):
        ax = fig.add_subplot(spec[0, j], facecolor="#e9eee7", aspect="equal")
        ax.set_title(
            f"{m['t']:.1f} с    ·    {len(m['free'])} вільних клітинок", color="#274b3d"
        )
        for k, c in [("walls", "#61766d"), ("free", "#a2d2bc")]:
            ax.scatter(*xy(m[k]), c=c, s=(127 / scale) ** 2, marker="s", linewidths=0)
        track = [p for p in poses if p["t"] <= m["t"]]
        ax.plot([p["x"] for p in track], [p["y"] for p in track], lw=2, c="#16574a")
        ax.scatter([0], [0], marker="D", c="#e68142", s=65, zorder=4)
        if track:
            ax.scatter(
                track[-1]["x"],
                track[-1]["y"],
                c="#204936",
                edgecolors="white",
                s=80,
                zorder=5,
            )
        ax.set(
            xlim=(cx - scale / 2, cx + scale / 2), ylim=(cy - scale / 2, cy + scale / 2)
        )
        ax.tick_params(colors="#527064")
    ax = fig.add_subplot(spec[1, :], facecolor="#e9eee7")
    ax.step(
        [p["t"] for p in poses],
        [p["rssi"] for p in poses],
        where="post",
        color="#16574a",
    )
    ax.set_xlabel("Час симуляції, с", color="#274b3d")
    ax.set_ylabel("RSSI, dBm", color="#274b3d")
    ax.tick_params(colors="#527064")
    ax.grid(alpha=0.12)
    fig.savefig(args.output, dpi=125)


if __name__ == "__main__":
    main()
