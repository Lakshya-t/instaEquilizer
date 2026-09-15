# Reproducibility Guide

## 1. Prerequisites

The electrical flow was exercised on WSL/Ubuntu with Python 3.12, Ngspice and an official SKY130 PDK installation. Python packages are listed in the root `requirements.txt`.

```bash
git clone https://github.com/nachobot25/instaEquilizer.git
cd instaEquilizer
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt
```

Install Ngspice through the operating-system package manager or use an existing compatible installation. The full electrical flow must point to an official SKY130 model library; the in-repository model is a syntax-only smoke-test fallback.

## 2. Configure the Official PDK

```bash
export PDK_ROOT="$HOME/.ciel/ciel/sky130/versions/<version-hash>"
export PDK=sky130A
export SKY130_PDK_ROOT="$PDK_ROOT/$PDK"
export SKY130_MODEL_FILE="$SKY130_PDK_ROOT/libs.tech/ngspice/sky130.lib.spice"
export NGSPICE_EXE="$(command -v ngspice)"
export NGSPICE_THREADS=1

test -f "$SKY130_MODEL_FILE" && echo "Official SKY130 model found"
"$NGSPICE_EXE" -v
```

## 3. Check the Source Tree

```bash
cd source
python3 -m py_compile src/*.py
python3 -c 'import numpy, matplotlib, torch; print("Python dependencies OK")'
```

## 4. Short Simulator-in-the-loop Run

This command performs a small PPO run and a one-corner screen. It is appropriate for validating the installation before a longer experiment.

```bash
python3 src/run_rl_optimization.py \
  --specs-json configs/pcie_gen2.json \
  --episodes 1 --steps 1 --seed 7 \
  --validate-top-k 1 \
  --pvt-mode screen --pvt-corners 1 --pvt-workers 1
```

## 5. Demonstration Run

```bash
python3 src/run_rl_optimization.py \
  --specs-json configs/pcie_gen2.json \
  --episodes 8 --steps 6 --seed 7 \
  --validate-top-k 2 \
  --pvt-mode screen --pvt-corners 11 --pvt-workers 2
```

Training uses AC simulations for fast policy feedback. Candidate finalists then receive transient eye, HD3 and noise tests. The command creates a new `results/rl_optimization/` directory; timings depend strongly on CPU, installed PDK and Ngspice version.

## 6. Full PVT Validation

After a new run has selected a design, reuse its generated `final_validation.json` to avoid retraining before the 45-corner electrical check:

```bash
python3 src/run_rl_optimization.py \
  --reuse-design results/rl_optimization/final_validation.json \
  --pvt-mode signoff --pvt-corners 45 --pvt-workers 2
```

Review the resulting `final_validation.json`, `pvt_metrics.csv`, netlist and plots together. A successful new run is independent evidence; it should not be described as identical to the preserved submission evidence unless its generated files show the same result.
