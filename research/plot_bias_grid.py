"""Plot verified v1 and v2 CTLE sink reserve across the declared OP grid."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from research.instaequilizer.spice import sha256

PROCESSES = ("tt", "ss", "ff", "sf", "fs")
CORNERS = [(voltage, temperature)
           for temperature in (0, 27, 125) for voltage in (1.71, 1.80, 1.89)]
DIGESTS = (
    "a08600375fc3736a215b5c6ad534c4f021ba94b5fa882c9cda69cdda84ba06d0",
    "c36ce2b99d8071e56643fc2bb256d6ec7eb3c1de01adae00ac788a69d561b8f9",
)


def reserves(path: Path, digest: str) -> dict:
    if sha256(path) != digest:
        raise ValueError(f"unexpected aggregate digest for {path}")
    records = json.loads(path.read_text())["runs"]
    values = {}
    for record in records:
        corner = record["corner"]
        key = (corner["process"], corner["vdd_v"], corner["temp_c"])
        if key in values:
            raise ValueError(f"duplicate corner {key}")
        op = record["analyses"]["op"]
        if op["measurement_status"] != "valid":
            raise ValueError(f"missing measured operating point {key}")
        point = op["operating_point"]
        values[key] = 1000 * min(point["kp_margin_v"], point["kn_margin_v"])
    expected = {(process, voltage, temperature)
                for process in PROCESSES for voltage, temperature in CORNERS}
    if set(values) != expected:
        raise ValueError("incomplete process, voltage and temperature grid")
    return values


def draw(v1: dict, v2: dict, output: Path) -> None:
    import matplotlib.pyplot as plt
    from matplotlib.colors import Normalize
    from matplotlib.patches import Rectangle

    figure, axes = plt.subplots(1, 2, figsize=(9, 5.6), sharey=True, layout="constrained")
    for axis, values, label in zip(axes, (v1, v2), ("v1 · 1.20 V input common mode",
                                                   "v2 · 1.30 V input common mode"), strict=True):
        matrix = [[values[process, voltage, temperature] for process in PROCESSES]
                  for voltage, temperature in CORNERS]
        image = axis.imshow(matrix, cmap="viridis", aspect="auto", norm=Normalize(0, 345))
        axis.set_title(label, pad=10, fontsize=12, loc="left")
        axis.set_xticks(range(5), [process.upper() for process in PROCESSES])
        axis.xaxis.tick_top()
        axis.set_yticks(range(len(CORNERS)), [f"{v:.2f} V · {t} °C" for v, t in CORNERS])
        axis.tick_params(length=0, labelsize=9)
        for row, cells in enumerate(matrix):
            for column, value in enumerate(cells):
                color = "white" if value < 175 else "#122519"
                axis.text(column, row, f"{value:.0f}", ha="center", va="center",
                          size=9, color=color)
                if value < 50:
                    axis.add_patch(Rectangle((column - 0.49, row - 0.49), 0.98, 0.98,
                                             fill=False, edgecolor="#ff8b62", linewidth=2.4))
        for row in (2.5, 5.5):
            axis.axhline(row, color="white", linewidth=1.8)
    colorbar = figure.colorbar(image, ax=axes, shrink=0.80, pad=0.03)
    colorbar.set_label("Smaller sink VDS − VDSAT (mV)")
    figure.suptitle("DC current-sink reserve across 45 corners", fontsize=16, fontweight="bold")
    figure.supxlabel("Orange outlines mark failures of the 50 mV guard. Cell values are rounded.")
    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output, dpi=180, metadata={"Title": "Authenticated SKY130 CTLE sink reserve"})
    plt.close(figure)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v1", type=Path)
    parser.add_argument("v2", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    draw(reserves(args.v1, DIGESTS[0]), reserves(args.v2, DIGESTS[1]), args.output)


if __name__ == "__main__":
    main()
