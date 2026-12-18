"""Plot best measured feasible power versus cumulative paid analysis attempts."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from research.audit.check_bias_pilot import review as review_conventional
from research.audit.check_ppo_pilot import review as review_policy

LABELS = {
    "analytical": "Analytical", "random": "Uniform random", "lhs": "Latin hypercube",
    "de": "Differential evolution", "bo": "Bayesian optimization",
    "ppo": "Trained PPO", "untrained": "Untrained policy",
}
COLORS = ("#303946", "#087889", "#538229", "#7461b5", "#b04b2f")


def trace(folder: Path, method: str) -> list[dict]:
    attempts = 0
    best = None
    result = []
    for line in (folder / "ledger.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row.get("phase") == "validation":
            continue
        event = row["event"]
        if event == "analysis_attempt":
            attempts += 1
        if row.get("phase") != "search" or event not in {"assessment", "cache_hit"}:
            continue
        assessment = row["assessment"]
        if assessment["status"] == "feasible":
            power = 1000 * assessment["worst_objective"]
            best = power if best is None else min(best, power)
        result.append({"method": method, "request": row["request"], "analysis_attempts": attempts,
                       "screen_status": assessment["status"], "best_feasible_power_mw": best})
    return result


def load(conventional: Path, policy: Path) -> dict:
    traces = {}
    for root, pattern, reviewer in (
        (conventional, "bias-screen-pilot-v1-*", review_conventional),
        (policy, "ppo-bias-screen-pilot-v1-*", review_policy),
    ):
        for folder in sorted(root.glob(pattern)):
            checked = reviewer(folder)
            method = checked["method"]
            if method in traces:
                raise ValueError(f"duplicate method: {method}")
            traces[method] = trace(folder, method)
    if set(traces) != set(LABELS):
        raise ValueError("both complete pilot method sets are required")
    return traces


def draw(traces: dict, csv_path: Path, plot_path: Path) -> None:
    import matplotlib.pyplot as plt

    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=tuple(next(iter(traces.values()))[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(row for method in LABELS for row in traces[method])

    figure, axes = plt.subplots(1, 2, sharey=True, figsize=(10.4, 4.1), layout="constrained")
    panels = (
        (axes[0], tuple(LABELS)[:5], "Conventional proposals", 24),
        (axes[1], tuple(LABELS)[5:], "Matched PPO deployment", 40),
    )
    for axis, methods, name, end in panels:
        for method, color in zip(methods, COLORS):
            eligible = [row for row in traces[method] if row["best_feasible_power_mw"] is not None]
            if not eligible:
                continue
            x = [row["analysis_attempts"] for row in eligible]
            y = [row["best_feasible_power_mw"] for row in eligible]
            if method == "analytical":
                x.append(end)
                y.append(y[-1])
            axis.step(x, y, where="post", linewidth=1.8, color=color,
                      linestyle="--" if method == "analytical" else "-", label=LABELS[method])
            axis.scatter(x[0:1], y[0:1], color=color, s=13, zorder=3)
            if method != "analytical":
                axis.scatter(x[-1:], y[-1:], color=color, s=13, zorder=3)
        axis.set_title(name, loc="left")
        axis.set_xlim(0, end + 0.5)
        axis.set_xticks(range(0, end + 1, 4 if end == 24 else 8))
        axis.grid(alpha=0.25)
        axis.legend(frameon=False, fontsize=8, loc="upper right")
    axes[0].set_ylabel("Best feasible worst-corner OP power (mW)")
    axes[1].axvspan(0, 16, alpha=0.11, color="#303946")
    axes[1].text(3.5, 0.06, "PPO training", transform=axes[1].get_xaxis_transform(), fontsize=9)
    figure.supxlabel("Cumulative Ngspice analysis attempts through search")
    figure.suptitle("Two-corner optimization pilots · one seed", fontweight="bold")
    figure.savefig(plot_path, dpi=180, metadata={"Title": "Measured CTLE pilot cost traces"})
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("conventional", type=Path)
    parser.add_argument("policy", type=Path)
    parser.add_argument("csv", type=Path)
    parser.add_argument("plot", type=Path)
    args = parser.parse_args()
    draw(load(args.conventional, args.policy), args.csv, args.plot)


if __name__ == "__main__":
    main()
