"""Plot the three additional factories from the recorded, matched-limit runs."""

import csv
from pathlib import Path
from statistics import mean

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt

OUT = Path(__file__).resolve().parents[1] / "research/exploration"
POLICIES = {
    "vantage": ("Огляд + GPR", "#205942", "o"),
    "survey": ("Огляд без прогнозу", "#956637", "s"),
    "predictive": ("Попередній GPR", "#745a97", "D"),
}


def main():
    with (OUT / "limits.csv").open() as file:
        rows = [r for r in csv.DictReader(file) if int(r["seed"]) in (101, 102, 103)]
    limits = sorted({float(r["limit"]) for r in rows})
    if not limits:
        raise ValueError("Run the default benchmark first")
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.6), facecolor="#fafbf6")
    fig.subplots_adjust(left=0.07, right=0.97, bottom=0.23, top=0.72, wspace=0.19)
    fig.text(
        0.07,
        0.90,
        "RADIO LAB    /    ЦЕХИ 101, 102, 103",
        size=10,
        weight="bold",
        color="#708762",
    )
    for ax, metric, label in zip(
        axes,
        ("coverage", "outage"),
        ("Відкрито вільної площі, %", "Час нижче −75 dBm, с"),
    ):
        ax.set_facecolor("#fafbf6")
        ax.set_title(
            label, loc="left", fontsize=14, pad=12, color="#203c30", weight="bold"
        )
        ax.set_xticks(limits)
        ax.grid(axis="y", color="#d6e2d1", lw=0.8)
        ax.tick_params(length=0, pad=8, colors="#476652")
        ax.spines[:].set_visible(False)
        ax.set_xlabel("Ліміт слабкого сигналу, с", color="#476652", labelpad=7)
        for policy, (title, color, marker) in POLICIES.items():
            values = []
            for limit in limits:
                samples = [
                    r
                    for r in rows
                    if r["policy"] == policy and float(r["limit"]) == limit
                ]
                if len(samples) != 3 or any(r["status"] != "returned" for r in samples):
                    raise ValueError("Expected one return per test scene")
                values.append(mean(float(r[metric]) for r in samples))
            ax.plot(
                limits,
                values,
                label=title,
                color=color,
                marker=marker,
                linewidth=2.5,
                linestyle="--" if policy == "survey" else "-",
                markersize=6,
                zorder=4 if policy == "vantage" else 3,
            )
    axes[1].set_ylim(bottom=0)
    axes[0].set_ylim(25, 60)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(
        handles,
        labels,
        ncol=3,
        frameon=False,
        loc="lower center",
        labelcolor="#254135",
        fontsize=11,
    )
    fig.savefig(OUT / "limits.png", dpi=140)


if __name__ == "__main__":
    main()
