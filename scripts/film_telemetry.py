"""Render the recorded Gazebo SLAM session and ROS loopback trace as two chapters."""

import json
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import numpy as np
from matplotlib import pyplot as plt
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[1]
GREEN = "#21573f"
INK = "#1b392e"
MUTED = "#60745c"
ORANGE = "#cf6a37"
BG = "#f6f8f1"


def render(name, frames):
    dest = ROOT / "docs/videos" / name
    dest.parent.mkdir(exist_ok=True, parents=True)
    proc = subprocess.Popen(
        [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-framerate",
            "12",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgba",
            "-s",
            "1440x1068",
            "-i",
            "pipe:",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-crf",
            "17",
            "-preset",
            "fast",
            "-pix_fmt",
            "yuvj420p",
            "-movflags",
            "+faststart",
            str(dest),
        ],
        stdin=subprocess.PIPE,
    )
    try:
        for fig, count in frames:
            fig.canvas.draw()
            raw = fig.canvas.buffer_rgba()
            for _ in range(count):
                proc.stdin.write(raw)
            plt.close(fig)
    finally:
        proc.stdin.close()
    if proc.wait():
        raise RuntimeError("ffmpeg conversion failed")


def panel(subtitle, headline, footer):
    fig = plt.figure(figsize=(14.4, 10.68), dpi=100, facecolor=BG)
    fig.text(0.05, 0.936, "RADIO LAB", weight="bold", size=20, color=GREEN)
    fig.text(0.22, 0.94, subtitle, size=13, color=MUTED)
    fig.text(0.05, 0.85, headline, weight="bold", size=25, color=INK)
    fig.add_artist(Rectangle((0, 0), 1, 0.08, transform=fig.transFigure, color=INK))
    fig.text(0.045, 0.033, footer, size=14, color="#f9fff4")
    return fig


def slam():
    rows = list(
        map(
            json.loads,
            (ROOT / "research/exploration/gazebo-vantage-41.jsonl")
            .read_text()
            .splitlines(),
        )
    )

    def xy(ids):
        v = np.array(ids)
        return (v % 161 - 80) * 0.5, (v // 161 - 80) * 0.5

    end = rows[-1]["t"]
    last = [r for r in rows if r["event"] == "map"][-1]
    x, y = xy(last["free"] + last["walls"])
    for t in np.linspace(0, end, 72):
        records = [r for r in rows if r["t"] <= t]
        poses = [r for r in records if r["event"] == "pose"]
        sample = [r for r in records if r["event"] == "map"][-1]
        plan = [r for r in records if r["event"] == "plan"][-1]
        count = sum(r["event"] == "nav_result" and r["status"] == 4 for r in records)
        title = (
            "Мапування цеху №41"
            if plan["reason"] == "view"
            else "Повернення до стартової позиції"
        )
        if t == end:
            title = "Місію завершено на базі"
        fig = panel(
            "14   /   ЗАПИС GAZEBO     ·     SLAM TOOLBOX     ·     NAV2",
            title,
            "Карта оновлюється за сканами. Лінія показує позиції SLAM, помаранчевий ромб — базу.",
        )
        ax = fig.add_axes([0.05, 0.17, 0.55, 0.61], facecolor="#e4ebdf")
        for name, c in [("free", "#a2d2bc"), ("walls", "#576d5d")]:
            ax.scatter(*xy(sample[name]), c=c, marker="s", s=195, lw=0)
        ax.scatter([0], [0], c=ORANGE, s=140, marker="D", zorder=5)
        if poses:
            ax.plot([p["x"] for p in poses], [p["y"] for p in poses], color=GREEN, lw=3)
            ax.scatter(
                [poses[-1]["x"]],
                [poses[-1]["y"]],
                c=INK,
                s=125,
                zorder=6,
                edgecolors="white",
            )
        ax.set(
            xlim=(min(x) - 0.8, max(x) + 0.8),
            ylim=(min(y) - 0.8, max(y) + 0.8),
            xlabel="X, м",
            ylabel="Y, м",
            aspect="equal",
        )
        for i, (label, value) in enumerate(
            [
                ("Час симуляції", f"{t:.1f} с"),
                ("Відомі вільні клітинки", str(len(sample["free"]))),
                ("Успішні цілі Nav2", str(count) + " / 10"),
            ]
        ):
            fig.text(0.65, 0.745 - i * 0.115, label, color=MUTED, size=14)
            fig.text(
                0.65, 0.697 - i * 0.115, value, color=GREEN, weight="bold", size=24
            )
        signal = fig.add_axes([0.65, 0.2, 0.295, 0.185], facecolor=BG)
        signal.plot(
            [p["t"] for p in poses], [p["rssi"] for p in poses], color=GREEN, lw=2
        )
        signal.set(xlim=(0, 75), ylim=(-55, -15), xlabel="Час, с", ylabel="RSSI, dBm")
        for a in (ax, signal):
            a.spines[:].set_visible(False)
            a.grid(alpha=0.14)
        yield fig, 30 if t in (0, end) else 3


def bench():
    events = json.loads((ROOT / "research/inspection/bench.json").read_text())
    titles = [
        "Утримання під час запуску",
        "Кнопку відпущено",
        "Дозвіл утримується",
        "Зникли повідомлення Joy",
        "Пульт повернувся з натиснутою кнопкою",
        "Повторне відпускання",
        "Новий дозвіл на рух",
        "Кнопку відпущено",
    ]
    for i, row in enumerate(events):
        fig = panel(
            "15   /   ROS 2 JAZZY     ·     ЛОКАЛЬНИЙ СТЕНД БЕЗ РОБОТА",
            titles[i],
            "Показано останню команду кожної фази на тестовому вході mux. Фізичні двигуни не підключені.",
        )
        for k, (label, value) in enumerate(
            [
                ("Фаза", f"{i + 1} / 8"),
                (
                    "Кнопка Joy",
                    {1: "Натиснута", 0: "Відпущена", None: "Немає даних"}[row["hold"]],
                ),
                ("Команда", str(row["speed"]) + " м/с"),
                ("Повідомлення", str(row["samples"])),
            ]
        ):
            x = 0.05 + k * 0.238
            fig.text(x, 0.717, label, size=15, color=MUTED)
            fig.text(x, 0.655, value, size=23, weight="bold", color=GREEN)
        ax = fig.add_axes([0.095, 0.22, 0.82, 0.335], facecolor=BG)
        ax.spines[:].set_visible(False)
        ax.set_xticks(range(1, 9))
        ax.set_yticks([0, 0.1, 0.2])
        ax.set(
            xlim=(0.5, 8.5),
            ylim=(-0.01, 0.25),
            xlabel="Фаза перевірки",
            ylabel="Команда швидкості, м/с",
        )
        ax.grid(axis="y", color="#cfdbcd")
        for k, r in enumerate(events[: i + 1]):
            ax.bar(k + 1, r["speed"], color=GREEN, width=0.58)
            ax.scatter(k + 1, r["speed"], s=110, c=ORANGE, zorder=4)
        fig.text(
            0.095,
            0.132,
            "Час від початку перевірки   "
            + str(row["t"])
            + " с     ·     /bench/operator/cmd_vel",
            size=14,
            color=MUTED,
        )
        yield fig, 30


if __name__ == "__main__":
    render("14-slam.mp4", slam())
    render("15-operator.mp4", bench())
