# Revised common mode across the OP/AC grid

The [1.30 V common-mode continuation](bias-grid.md) met its **OP/AC-only
screen**. All 45 DC points met the electrical guards and all 45 AC sweeps
had valid measurements. The limiting sink reserve was 92.971 mV at FS,
1.89 V and 125 °C, leaving 42.971 mV above the unchanged guard. That point
was already in the [six-point study](bias-revision-results.md). The five
hot failures at the older 1.20 V common mode remain part of the v1 record.

## Extrema from all 45 points

Corners are process, VDD in volts and temperature in °C. Reserve is the
smallest VDS−VDSAT across the two sinks, two input banks and reference
at each point. DC power includes the bias reference. AC measures the
directly driven differential stage with ideal passives and 250 fF per drain.

| Quantity | Minimum | Corner | Maximum | Corner |
| --- | ---: | --- | ---: | --- |
| DC reserve (mV) | 92.971 | FS 1.89 125 | 317.942 | SF 1.71 0 |
| DC power (mW) | 3.2667 | FS 1.71 0 | 4.8829 | SF 1.89 125 |
| Boost over 1 MHz (dB) | 3.2547 | FS 1.71 125 | 4.0757 | SF 1.89 0 |
| Sampled peak (GHz) | 1.51356 | FS 1.71 125 | 1.94984 | FF and SF 1.89 0 |
| Absolute gain at 2.5 GHz (dB) | +0.9198 | FS 1.71 125 | +3.2295 | SF 1.89 0 |

The weakest Nyquist gain occurred at a different supply from the lowest
DC reserve. These AC values have no acceptance threshold here. The v1
data informed the bias choice. This grid neither tests blind generalization
nor establishes full PVT, dynamic compliance, variation yield or signoff.
Only the earlier six corners have tone records in this archive.

## Numerical diagnostics and audit

The first replay stopped at an unexpected diagnostic. All 90 batch logs
show the missing `spinit` warning with initialization disabled by `-n`.
For 76 runs that was the only stderr line. At seven points, **both** OP
and AC additionally logged the following two lines, in order.

```text
Note: Starting dynamic gmin stepping
Note: Dynamic gmin stepping completed
```

| Process | VDD (V) | Temperatures (°C) |
| --- | ---: | --- |
| FF | 1.71 | 0, 27 |
| FF | 1.89 | 0 |
| SF | 1.71 | 0, 27 |
| SF | 1.80 | 0, 27 |

Ngspice used a conductance stepping procedure to find its DC solution.
The [audit](audit/check_bias_grid.py) now records these 14 IDs and checks
the entire nonempty stdout transcript and exact stderr bytes for each
pair. Missing completion, additional warnings, inconsistent paired logs
or a failed process block replay. No simulator input, raw data, physical
guard or analysis budget changed. The smallest reserve among the seven
points was 289.977 mV. Convergence by this route does not prove uniqueness
of the DC solution. No alternate solver runs were performed.

The replay cross-checks the exact grid, 78 continuation journal entries,
12 inherited IDs, manifest and payload hashes, binary, five model graphs,
design, normalized decks and OP parent linkage. It recomputes bank and
supply balance, DC reserve, resistor-derived power and differential gain
on all 501 frequencies per sweep without invoking the production evaluator.
The two audit commands below also cover the earlier six tone records.
Both exited 0 after extraction. The four archive and fault-injection tests
passed, including a mismatched log with recomputed local hashes.

## Evidence and replay

The [archive](evidence/bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651.zip)
and [index](evidence/bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651-index.json)
cover 96 analyses and four reports or journals. The 78 new runs took
1,293.60 s summed across runner timers, including version probes. Two
workers ran concurrently. Manifests record local changes and six different
development revisions during the continuation. The grid driver SHA-256
was `acc38b6ef32d29fbc9f6460fb7ba7c2a3c109751d4d52a8bcf74645046aa2665`
in the early untracked records and subsequent committed versions. This
is a replay of saved evidence. Clean-source simulation remains separate.

Use the pinned Python dependencies and place the authenticated SKY130A
and Ngspice bundle under `results/pinned-tools`. From the repository root,

```sh
set -e
export OPENBLAS_NUM_THREADS=1
grid=bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651
archive=research/evidence/$grid.zip
echo "e8353e929aa6bb4348056e33564e703947923c72f0ded3b4f8724eebc25e3a5c  $archive" | sha256sum -c -
runs=$(mktemp -d results/grid-check.XXXXXXXX)
.venv/bin/python -m zipfile -e "$archive" "$runs"
.venv/bin/python -m research.audit.check_bias_revision --runs "$runs"
.venv/bin/python -m research.audit.check_bias_grid "$grid" c36ce2b99d8071e56643fc2bb256d6ec7eb3c1de01adae00ac788a69d561b8f9 --runs "$runs"
.venv/bin/python -m unittest discover -s tests/audit -v
```

## Corner map

The figure compares the smaller of the two sink VDS−VDSAT margins per operating point. It uses the same color scale for both designs.

![Reserves for the 45 v1 and v2 operating points](evidence/bias-grid-sink-reserve.png)

Reproduce with Matplotlib 3.10.8 using the two extracted aggregate reports.

```sh
MPLBACKEND=Agg MPLCONFIGDIR="$PWD/results/mpl-config" python3 -m research.plot_bias_grid \
  results/research/bridge-v1-8e516c1c1fca4d258358b1f98e2567f1.json \
  results/research/bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651.json \
  results/bias-grid-sink-reserve.png
```
