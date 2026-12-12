# instaEquilizer

**Simulator-in-the-loop analog equalizer sizing and optimization**

instaEquilizer explores automated sizing of a continuous-time linear equalizer (CTLE) for a 5 Gb/s NRZ serial receiver inspired by PCIe Gen2. The original prototype integrates Python, PyTorch, Ngspice and SKY130 device models with a continuous-action proximal policy optimization (PPO) agent.

> **Research status:** This branch preserves the original prototype. A research-grade reconstruction is in progress on the [research-rebuild branch](https://github.com/Lakshya-t/instaEquilizer/tree/research-rebuild). Historical numerical results have not been independently reproduced and should not be interpreted as verified electrical signoff or PCIe compliance.

## Team

- Lakshya Tambi
- Nachiket Choudhary

BITS Pilani, K. K. Birla Goa Campus

## What we built

The original implementation connects an analog circuit simulation environment to an optimization algorithm. Its main components are:

- Parameterized differential NMOS CTLE netlist generation.
- Continuous-action PPO for exploring circuit dimensions, passive components and bias current.
- Ngspice AC analysis for search feedback, with transient, distortion and noise analyses for selected candidates.
- Behavioral one-tap DFE post-processing and eye-diagram measurements.
- Process, voltage and temperature (PVT) evaluation.
- Conventional search prototypes, experiment reporting and a local specification-entry wrapper.

The implementation is an exploratory schematic-level prototype, not a fabricated receiver or a validated physical design.

## Architecture

```text
Target specifications
        |
        v
Candidate sizing / PPO
        |
        v
Parameterized CTLE netlist
        |
        v
Ngspice AC analysis ----> Search reward
        |
        v
Finalist transient, distortion and noise analysis
        |
        v
Behavioral DFE and PVT evaluation
        |
        v
Experiment summaries and plots
```

## Historical results and limitations

The original submission includes a selected design and a reported 45-corner PVT evaluation in [docs/evidence](docs/evidence). These are retained as historical artifacts, not independently authenticated measurements. The original raw simulation waveforms are not tracked in this repository.

A subsequent static review identified issues with DC headroom, measurement validity, DFE recursion, model provenance, failed-corner handling and the comparability of optimization baselines. Consequently, the reported pass count and performance figures should not be relied on as established research results.

Other limitations include ideal bias sources, simplified channel modeling, a pre-layout area proxy and no transistor-level DFE, DRC, LVS or parasitic extraction. The bundled simplified MOS model is for educational smoke tests only.

## Research reconstruction

Development continues on [research-rebuild](https://github.com/Lakshya-t/instaEquilizer/tree/research-rebuild), with the following objectives:

1. Establish a physically realizable CTLE and validate its operating points.
2. Authenticate and pin the SKY130 PDK and Ngspice environment.
3. Independently test measurement algorithms, including invalid-input and failure cases.
4. Introduce realistic channel models and recursive DFE.
5. Compare analytical sizing, conventional optimization and PPO under identical experimental conditions and evaluation budgets.
6. Record reproducible simulation evidence, uncertainty, failures and limitations.
7. Develop a working simulation-driven demonstration and a referenced research report.

These are planned objectives, not completed deliverables. See the [research plan](https://github.com/Lakshya-t/instaEquilizer/blob/research-rebuild/RESEARCH_MASTER_PLAN.md), [audit](https://github.com/Lakshya-t/instaEquilizer/blob/research-rebuild/AUDIT_REPORT.md), [references](https://github.com/Lakshya-t/instaEquilizer/blob/research-rebuild/RESEARCH_REFERENCES.md) and [acceptance criteria](https://github.com/Lakshya-t/instaEquilizer/blob/research-rebuild/ACCEPTANCE_CRITERIA.md).

## Repository structure

```text
instaEquilizer/
├── source/
│   ├── src/             # Simulation, search, PPO and wrapper
│   ├── configs/         # Target specifications
│   └── models/sky130/   # Educational smoke-test model
├── docs/                # Historical report and evidence
├── demo/                # Original demonstration material
├── requirements.txt
└── README.md
```

## Running the original prototype

Install Ngspice and an official SKY130 PDK separately. For the Python environment:

```bash
git clone https://github.com/Lakshya-t/instaEquilizer.git
cd instaEquilizer
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Set the simulator and model paths for your installation:

```bash
export SKY130_MODEL_FILE="/absolute/path/to/sky130A/libs.tech/ngspice/sky130.lib.spice"
export NGSPICE_EXE="$(command -v ngspice)"
export NGSPICE_THREADS=1
```

The original experimental entry point is:

```bash
cd source
python src/run_rl_optimization.py \
  --specs-json configs/pcie_gen2.json \
  --episodes 8 --steps 6 --seed 7 \
  --validate-top-k 2 \
  --pvt-mode screen --pvt-corners 11 --pvt-workers 2
```

This command is provided for historical reproduction and debugging. The original code contains a known missing import and other defects, so successful execution is not guaranteed. Do not substitute the bundled educational model for the official PDK or treat a successful smoke test as research validation.

## Documentation

- [Original submission report](docs/instaEquilizer_Final_Submission_Report.pdf)
- [Original reviewer guide](docs/REVIEWER_GUIDE.md)
- [Original reproduction instructions](docs/REPRODUCIBILITY.md)
- [Original validation summary](docs/FINAL_VALIDATION_STATUS.md)
- [Research reconstruction progress](https://github.com/Lakshya-t/instaEquilizer/blob/research-rebuild/PROGRESS.md)

The historical documents describe the original submission and may contain claims superseded by the research audit.

## License

A license for the original project code will be finalized during the reconstruction, subject to contributor approval. Third-party models and dependencies retain their respective licenses.
