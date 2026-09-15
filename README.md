# instaEquilizer

**Reinforcement-learning-based automated sizing of a PCIe Gen2 CTLE equalizer.**

instaEquilizer is a simulator-in-the-loop analog circuit design flow for a 5 Gbps PCIe Gen2 receiver equalizer. A continuous-action PPO agent changes the circuit parameters of a one-stage CTLE with source degeneration and a one-tap behavioral DFE receiver model. Every optimization action is evaluated by Ngspice using the configured SKY130 device models, not by a language model or a precomputed lookup table.

## Team

- **Nachiket Choudhary** - f20240374@goa.bits-pilani.ac.in
- **Lakshya Tambi** - f20241402@goa.bits-pilani.ac.in
- **BITS Pilani, K. K. Birla Goa Campus**

## What It Delivers

- Structured target specifications from JSON or a local natural-language wrapper.
- A continuous-control PPO search over RD, RS, CS, bias current, NMOS width, NMOS length and DFE tap.
- Generated SKY130 Ngspice netlists and measured AC responses for policy feedback.
- Full finalist measurements: PRBS eye, HD3, input-referred noise and power.
- 45-corner electrical validation across TT/SS/FF/SF/FS, VDD +/-5% and 0 C to 125 C.
- Reproducible artifacts: selected design JSON, PVT CSV, summary text and final report PDF.

## Final Electrical Evidence

The preserved final evidence is in [`docs/evidence`](docs/evidence). It represents the selected design evaluated at 45 PVT corners using stored Ngspice outputs.

| Nominal TT, 1.20 V, 27 C metric | Result | Requirement |
|---|---:|---:|
| Peaking | 4.99 dB | 3 to 12 dB |
| Peak frequency | 2.164 GHz | 1.25 to 2.5 GHz |
| HD3 | -77.03 dB | Below -30 dB |
| Input-referred noise | 0.279 mVrms | Below 1.5 mVrms |
| Equalized eye | 0.750 UI x 642.9 mV | Above 0.4 UI x 100 mV |
| Power | 4.10 mW | Below 15 mW |
| PVT pass count | 45 / 45 | 45 required corners |

## Repository Layout

```text
instaEquilizer/
|- source/
|  |- src/                  # PPO, environment, SPICE engine and wrapper
|  |- configs/              # PCIe Gen2 target specification
|  `- models/sky130/        # Syntax-only fallback model for smoke testing
|- docs/
|  |- instaEquilizer_Final_Submission_Report.pdf
|  |- REVIEWER_GUIDE.md
|  |- LLM_WRAPPER.md
|  `- evidence/             # 45-corner validation JSON, CSV and summary
|- requirements.txt
`- README.md
```

## Setup

The final electrical flow requires **Ngspice** and an official SKY130 PDK installation. The simplified model committed under `source/models/sky130` is for parser and syntax smoke tests only; it is not the basis of the final results.

```bash
git clone https://github.com/Lakshya-t/instaEquilizer.git
cd instaEquilizer
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Configure the official SKY130 PDK before any real run. This example matches the team's Ciel setup on WSL:

```bash
export PDK_ROOT="$HOME/.ciel/ciel/sky130/versions/<version-hash>"
export PDK=sky130A
export SKY130_PDK_ROOT="$PDK_ROOT/$PDK"
export SKY130_MODEL_FILE="$SKY130_PDK_ROOT/libs.tech/ngspice/sky130.lib.spice"
export NGSPICE_EXE="$(command -v ngspice)"
export NGSPICE_THREADS=1
test -f "$SKY130_MODEL_FILE" && echo "Official SKY130 model found"
```

## Run the Framework

Run a short PPO experiment with a fast 11-corner PVT screen:

```bash
cd source
python src/run_rl_optimization.py \
  --specs-json configs/pcie_gen2.json \
  --episodes 8 --steps 6 --seed 7 \
  --validate-top-k 2 \
  --pvt-mode screen --pvt-corners 11 --pvt-workers 2
```

Revalidate a previously selected design on all required PVT corners without retraining:

```bash
cd source
python src/run_rl_optimization.py \
  --reuse-design <saved_result.json> \
  --pvt-mode signoff --pvt-corners 45 --pvt-workers 2
```

Run the local interaction wrapper:

```bash
cd source
python src/llm_wrapper.py --serve --port 8765
```

Then open `http://127.0.0.1:8765`.

## How the RL Component Is Real

The circuit is an environment, not a prompt-completion task. PPO receives measured circuit state and targets as observations, applies bounded continuous changes to seven parameters, then receives a reward computed from Ngspice-derived metrics. Fast AC simulations provide the search feedback; expensive transient, HD3, noise and PVT analyses are reserved for finalists. The final PVT pass/fail comes from the simulator metrics, not PPO or the wrapper.

The policy is specification-conditioned: normalized target values are part of the observation. A different supported target can be passed through the same interface, although it still needs a new optimization or fine-tuning run.

## Scope

This repository reports 45-corner **electrical simulation** evidence. Area is a pre-layout proxy, and the one-tap DFE is behavioral post-processing on the measured transient waveform. No layout extraction, DRC, LVS, parasitic extraction or transistor-level DFE implementation is claimed.

## More Documentation

- [Final report](docs/instaEquilizer_Final_Submission_Report.pdf)
- [Reviewer guide](docs/REVIEWER_GUIDE.md)
- [Reproducibility guide](docs/REPRODUCIBILITY.md)
- [Wrapper guide](docs/LLM_WRAPPER.md)
- [Validation status](docs/FINAL_VALIDATION_STATUS.md)
- [Preserved 45-corner summary](docs/evidence/signoff_summary.txt)
