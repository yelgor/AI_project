"""Rebuild the vector figures from the archived measurements and experiment matrices."""

import csv
import gzip
import json
import zipfile
from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Rectangle

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / "figures"
OUT.mkdir(exist_ok=True)
green = "#12664f"
dark = "#143d34"
orange = "#c55428"
blue = "#355c92"
ink = "#1c3533"
pale = "#d7e7e0"
paper = "#f3f7f2"
palette = LinearSegmentedColormap.from_list(
    "link", ["#9b372b", "#ee8e56", "#f9dc7f", "#71c997", "#0f7055"]
)
mpl.rcParams.update(
    {
        "pdf.fonttype": 42,
        "font.family": "DejaVu Sans",
        "font.size": 10.5,
        "axes.labelcolor": ink,
        "axes.edgecolor": pale,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "xtick.color": ink,
        "ytick.color": ink,
        "text.color": ink,
        "axes.titleweight": "bold",
        "legend.frameon": False,
        "figure.facecolor": "white",
        "axes.axisbelow": True,
    }
)


def save(f, name):
    f.savefig(
        OUT / (name + ".pdf"),
        bbox_inches="tight",
        pad_inches=0.05,
        metadata={"CreationDate": None},
    )
    plt.close(f)


def graph(h=2.65):
    f, ax = plt.subplots(figsize=(8.3, h), layout="constrained")
    ax.grid(axis="y", color=pale, lw=0.75)
    return f, ax


screens = {
    band: json.loads((ROOT / f"frontend/src/screen-{band}.json").read_text())
    for band in (868, 915, 2400)
}
s = screens[2400]


def zmap(values):
    z = np.full((25, 29), np.nan)
    for (x, y, _), v in zip(s["grid"], values):
        if v is not None:
            z[int(2 * y + 12), int(2 * x + 14)] = v
    return z


a = zmap(s["empty"][0]["db"])
b = zmap(s["moving"][7]["db"])
f, ax = plt.subplots(1, 2, figsize=(8.6, 3.85), layout="constrained")
for i, (name, z) in enumerate([("Без екрана", a), ("Екран у положенні Y = −3 м", b)]):
    g = ax[i]
    im = g.imshow(
        z,
        origin="lower",
        extent=(-7.25, 7.25, -6.25, 6.25),
        cmap=palette,
        vmin=-100,
        vmax=-20,
    )
    g.add_patch(Rectangle((-2, -2), 4, 4, fc=ink))
    g.text(0, 0, "Бетон", ha="center", va="center", color="white")
    if i:
        g.add_patch(Rectangle((-2.875, -4), 0.25, 2, fc="white", ec=ink))
    g.plot([-4, 3], [-3.5, -3.5], "--", lw=1.2, color=ink)
    for x, l in [(-4, "Tx"), (3, "Rx")]:
        g.scatter(x, -3.5, s=55, c="white", edgecolor=ink)
        g.text(
            x,
            -5.25,
            l,
            ha="center",
            color="white",
            bbox=dict(boxstyle="round,pad=.2", fc=ink, ec="none"),
        )
    g.set_title(name, loc="left", fontsize=11)
    g.set_xlabel("X, м")
    if not i:
        g.set_ylabel("Y, м")
f.colorbar(im, ax=ax, label="RSSI, dBm", shrink=0.83, aspect=20)
save(f, "fields")

f, ax = graph(3.05)
for (band, d), c in zip(screens.items(), (blue, green, orange)):
    vals = [r["db"][d["probe"]] for r in d["moving"]]
    ys = [r["y"] for r in d["moving"]]
    ax.plot(ys, vals, "o-", ms=4, lw=2, color=c, label=str(band) + " МГц")
ax.axvspan(-4.5, -2.5, color=dark, alpha=0.07)
ax.set(
    xticks=ys,
    ylim=(-86, -18),
    xlabel="Координата центра металевого екрана Y, м",
    ylabel="RSSI у точці Rx, dBm",
)
ax.legend(ncol=3, loc="lower left", fontsize=9)
save(f, "sweep")


def observations(path):
    with zipfile.ZipFile(ROOT / path) as z:
        rows = z.read(
            next(p for p in z.namelist() if p.endswith("timeline.jsonl"))
        ).splitlines()
        rec = [
            v["measurement"]
            for row in rows
            if (v := json.loads(row))["kind"] == "observation"
        ]
    return np.array(
        [[r[k] for r in rec] for k in ("sim_time_s", "rssi_dbm", "monitor_rssi_dbm")],
        dtype=float,
    )


f, axs = plt.subplots(1, 2, figsize=(8.5, 3.2), layout="constrained")
for i, (path, lo, hi, title) in enumerate(
    [
        (
            "examples/experiments/shadow-benchmark/responsive-demo.zip",
            23.8,
            26.3,
            "Короткий провал  ·  вікно 0,5 с",
        ),
        ("research/showcase/live.zip", 26.3, 31.2, "Тривале падіння  ·  вікно 2 с"),
    ]
):
    g = axs[i]
    t, r, m = observations(path)
    g.set_title(title, loc="left", fontsize=10.3)
    g.grid(axis="y", color=pale)
    g.axhline(-48, ls="--", color=blue, lw=1.1)
    g.plot(t, r, ".-", color=orange, ms=6, lw=1.7, label="Вимір")
    g.plot(t, m, "o-", color=green, ms=3, lw=2, label="Після фільтра")
    g.set(xlim=(lo, hi), ylim=(-69, -25), xlabel="Час симуляції, с")
    if not i:
        g.set_ylabel("RSSI, dBm")
    g.legend(loc="lower left", fontsize=8.5)
save(f, "filter")

f, ax = graph(2.7)
t, r, m = observations("research/showcase/live.zip")
ax.plot(t, r, color=orange, alpha=0.68, lw=1.3, label="Вимір")
ax.plot(t, m, color=green, lw=2, label="Вікно 2 с")
ax.axhline(-47, color=blue, ls="--", lw=1)
ax.axvspan(45.696, 63.096, color=blue, alpha=0.09)
ax.annotate("Рух до точки відновлення", (46, -20), color=blue, fontsize=9)
ax.set(xlabel="Час симуляції, с", ylabel="RSSI, dBm", xlim=(3, 64), ylim=(-83, -16))
ax.legend(ncol=2, loc="lower left")
save(f, "recovery")

with (ROOT / "research/exploration/limits.csv").open() as src:
    rows = list(csv.DictReader(src))
f, ax = graph(3.05)
for k, name, col in [
    ("frontier", "Межа", "#768981"),
    ("reactive", "Реакція", "#9465a3"),
    ("predictive", "Прогноз", blue),
    ("survey", "Огляд", orange),
    ("vantage", "Огляд + GPR", green),
]:
    limits = [5, 10, 20, 30]
    series = [
        np.mean(
            [
                float(r["coverage"])
                for r in rows
                if int(r["seed"]) >= 101 and r["policy"] == k and int(r["limit"]) == n
            ]
        )
        for n in limits
    ]
    print(k, series)
    ax.plot(
        limits, series, "o-", color=col, lw=2.6 if k == "vantage" else 1.6, label=name
    )
ax.set(
    xlabel="Допустимий час нижче −75 dBm, с", ylabel="Відкрита площа, %", xticks=limits
)
ax.legend(loc="center left", bbox_to_anchor=(1, 0.5), fontsize=9)
save(f, "exploration")

with gzip.open(ROOT / "research/inspection/study.json.gz") as src:
    study = json.load(src)


def run(policy="predictive", capacity=32, margin=12):
    return next(
        d["frames"]
        for d in study["runs"]
        if (
            d["summary"]["seed"],
            d["summary"]["dynamic"],
            d["summary"]["policy"],
            d["summary"]["capacity"],
            d["summary"]["margin"],
        )
        == (41, True, policy, capacity, margin)
    )


def arr(frames, key):
    return np.array([r[key] for r in frames], dtype=float)


f, ax = graph(2.65)
for key, label, c in [
    ("off", "Без вузлів", orange),
    ("predictive", "Вузли за GPR", green),
    ("reactive", "Вузли за RSSI", blue),
]:
    frames = run(key)
    ax.plot(arr(frames, "t"), arr(frames, "age"), color=c, lw=1.7, label=label)
ax.set(xlabel="Час місії, с", ylabel="Вік карти, с", xlim=(0, 440))
ax.legend(loc="upper left", fontsize=9)
save(f, "operator")

f, axs = plt.subplots(1, 2, figsize=(8.5, 3.05), layout="constrained")
for n, m in enumerate([12, 42]):
    frames = run("predictive", 9, m)
    g = axs[n]
    t = arr(frames, "t")
    back = next(r["t"] for r in frames if r["phase"] == "return")
    g.axvspan(back, t[-1], color=blue, alpha=0.09)
    g.plot(t, arr(frames, "energy"), color=green, lw=2, label="Залишок")
    g.plot(t, arr(frames, "reserve"), color=orange, lw=1.7, label="Резерв")
    g.set(xlabel="Час місії, с", xlim=(0, 225), ylim=(0, 10))
    if not n:
        g.set_ylabel("Енергія, Вт·год")
    g.set_title(
        f"Запас {m} с  ·  " + ["зупинка", "повернення"][n], fontsize=10.5, loc="left"
    )
    g.grid(axis="y", color=pale)
    g.legend(loc="upper right", fontsize=8)
save(f, "energy")
