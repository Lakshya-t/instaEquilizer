"""Create a controlled search-budget animation from recorded experiments.

This is deliberately strict. The existing pre-RL baseline is Latin-hypercube
sampling plus local refinement, not a Cartesian grid. Therefore this script
uses the neutral term ``non-adaptive reference`` and never labels those rows
as a grid. It ignores historical reward columns and recomputes one shared AC
quality score from measured fields. It refuses to make a 45-evaluation
comparison unless both experiments contain at least 45 recorded evaluations.

Run from the repository root after recording both experiments:

    python3 src/create_search_budget_animation.py --budget 45 \
        --ppo-history results/rl_optimization/runs/<run>/rl_training_history.csv
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.animation import FuncAnimation, PillowWriter

from search_metrics import common_ac_quality_score


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RESULTS = ROOT / "results" / "rl_optimization"
DEFAULT_BASELINE = ROOT / "results" / "pre_rl_baseline"


def rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def find_archived_history(results: Path, minimum_rows: int) -> Path | None:
    """Find a real archived PPO trajectory, never the mutable smoke CSV."""
    candidates = []
    for path in (results / "runs").glob("*/rl_training_history.csv"):
        try:
            count = len(rows(path))
        except (OSError, csv.Error):
            continue
        if count >= minimum_rows:
            candidates.append((path.stat().st_mtime, count, path))
    return max(candidates, key=lambda item: (item[0], item[1]))[2] if candidates else None


def create_animation(ppo_rows: list[dict[str, str]], reference_rows: list[dict[str, str]],
                     budget: int, out: Path) -> None:
    if len(ppo_rows) < budget or len(reference_rows) < budget:
        raise ValueError(
            f"Need {budget} rows in both logs; found PPO={len(ppo_rows)}, "
            f"non-adaptive reference={len(reference_rows)}. "
            "Run a real PPO experiment with at least 45 recorded actions first."
        )

    ppo = np.asarray([common_ac_quality_score(row) for row in ppo_rows[:budget]])
    reference = np.asarray([common_ac_quality_score(row) for row in reference_rows[:budget]])
    ppo_best = np.maximum.accumulate(ppo)
    reference_best = np.maximum.accumulate(reference)

    out.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(11, 6.5))
    fig.patch.set_facecolor("#0b1220")
    ax.set_facecolor("#111c2e")
    for spine in ax.spines.values():
        spine.set_color("#385071")
    ax.tick_params(colors="#b9cce2")
    ax.xaxis.label.set_color("#b9cce2")
    ax.yaxis.label.set_color("#b9cce2")
    ax.set_xlim(1, budget)
    lo = min(float(ppo_best.min()), float(reference_best.min())) - 5.0
    hi = max(float(ppo_best.max()), float(reference_best.max())) + 5.0
    ax.set_ylim(lo, hi)
    ax.set_xlabel("Equal simulator-evaluation budget")
    ax.set_ylabel("Best-so-far common AC quality score")
    ax.axhline(100.0, color="#f0b45a", linestyle=":", linewidth=1.3,
               label="ideal score = 100")
    ax.grid(color="#2a3e59", alpha=0.55)
    ppo_line, = ax.plot([], [], color="#49d3c6", linewidth=2.8, label="PPO")
    ref_line, = ax.plot([], [], color="#b78cff", linewidth=2.8,
                        label="non-adaptive pre-RL reference")
    ax.legend(loc="lower right")
    ax.text(
        0.02, 0.04,
        "Same recorded budget; shared score from measured AC fields, not a runtime claim",
        transform=ax.transAxes, color="#f0b45a", fontsize=9,
    )

    x = np.arange(1, budget + 1)

    def update(frame: int):
        end = frame + 1
        ppo_line.set_data(x[:end], ppo_best[:end])
        ref_line.set_data(x[:end], reference_best[:end])
        ax.set_title(
            f"Equal-budget AC comparison: {end}/{budget} evaluations",
            color="#eef5ff", fontsize=15, fontweight="bold",
        )
        return ppo_line, ref_line

    animation = FuncAnimation(fig, update, frames=budget, interval=100, blit=False)
    animation.save(out / "search_budget_ppo_vs_reference.gif",
                   writer=PillowWriter(fps=10))
    update(budget - 1)
    fig.savefig(out / "search_budget_ppo_vs_reference.png", dpi=180,
                bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=DEFAULT_RESULTS)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    parser.add_argument("--ppo-history", type=Path, default=None,
                        help="Recorded PPO CSV; defaults to the newest archived history with enough rows")
    parser.add_argument("--reference-history", type=Path, default=None,
                        help="Optional reference CSV; defaults to baseline/pre_rl_history.csv")
    parser.add_argument("--budget", type=int, default=45)
    parser.add_argument("--out", type=Path, default=None,
                        help="Output directory; defaults to demo_animations/final_signoff_45")
    args = parser.parse_args()
    if args.budget < 1:
        raise SystemExit("--budget must be positive")
    ppo_path = args.ppo_history or find_archived_history(args.results.resolve(), args.budget)
    reference_path = args.reference_history or (args.baseline / "pre_rl_history.csv")
    if ppo_path is None or not ppo_path.exists() or not reference_path.exists():
        raise SystemExit(
            "Missing a PPO history with enough recorded actions or the reference CSV. "
            "The current root history may be a smoke run; pass an archived PPO CSV explicitly."
        )
    out = (args.out or args.results / "demo_animations" / "final_signoff_45").resolve()
    create_animation(rows(ppo_path), rows(reference_path), args.budget, out)
    print("Created search_budget_ppo_vs_reference.gif and .png")
    print("Score basis: shared measured AC quality score; reward columns were ignored.")


if __name__ == "__main__":
    main()
