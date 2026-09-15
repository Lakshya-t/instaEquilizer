# Independent Review and Reproduction Guide

This guide is for a teammate, mentor, or reviewer who has not seen the
project before. The repository is the source of truth; generated results are
evidence produced by a particular run and should not be treated as code.

> **Public-release note:** this repository keeps executable code under
> `source/` and the preserved submission evidence under `docs/evidence/`.
> Fresh runs create a local `source/results/` tree, which is intentionally not
> committed. Paths below beginning with `results/` refer to those fresh-run
> outputs.

## 1. What the project actually does

The flow sizes seven parameters of a one-stage differential CTLE with source
degeneration and a behavioral one-tap DFE:

`RD`, `RS`, `CS`, tail bias current, NMOS width, NMOS length, and DFE tap.

PPO proposes bounded parameter changes. Each proposal is converted into an
Ngspice netlist using the configured SKY130 model library. The simulator
returns the AC response during training. The reward scores peaking, peak
frequency, gain at 2.5 GHz, power, and the pre-layout area estimate. The best
small set is then fully re-simulated for AC, PRBS transient eye, HD3, and
integrated input-referred noise. Finally, the selected design can be evaluated
at 45 process/supply/temperature combinations.

This is a multi-fidelity flow: cheap AC evaluations guide RL; expensive
testbenches are reserved for finalists. Optional critical-corner AC checks
give PPO a real robustness signal at episode boundaries.

## 2. File map

- `src/run_rl_optimization.py`: CLI, PPO loop, rollout batching, candidate
  selection, full validation, PVT orchestration, JSON/CSV/plot outputs.
- `src/rl_agent.py`: explicit PyTorch PPO actor-critic, Gaussian actions,
  tanh bounding, GAE, clipped PPO objective, gradient clipping, policy save.
- `src/circuit_rl_env.py`: Gym-style environment, seven actions, normalized
  measured state plus target specifications, parameter bounds, simulator
  cache, optional critical-corner AC evaluation.
- `src/fast_pvt_engine.py`: TargetSpecs, SKY130/Ngspice discovery, netlist
  generation, AC/transient/HD3/noise parsing, eye measurement, scoring, and
  PVT parallelism.
- `configs/pcie_gen2.json`: explicit hackathon target specifications.
- `models/sky130/sky130.lib.spice`: repository smoke-test fallback only. Do
  not use it as final evidence when the official Ciel SKY130 installation is
  available.
- `results/rl_optimization/final_validation.json`: latest run summary,
  selected design, metrics, PVT results, simulator counts, and limitations.
- `results/rl_optimization/best_ctle_dfe_design.cir`: generated final
  nominal netlist for inspection or re-simulation.
- `results/rl_optimization/ppo_policy.pt`: saved PPO policy from the latest
  training run, when training completed successfully.
- `results/rl_optimization/final_summary.txt`, `candidate_ranking.csv`,
  `metrics_summary.csv`, `pvt_metrics.csv`, `final_ac_response.png`,
  `final_eye_comparison.png`, `final_topology.png`, `pvt_metrics.png`, and `run_manifest.json`:
  report/demo evidence generated from the same selected run.

## 3. Reproduce in WSL

Open a new WSL terminal and run:

```bash
cd /mnt/d/nebula_hackathon
source ~/ciel-venv/bin/activate

export PDK_ROOT="$HOME/.ciel/ciel/sky130/versions/<version-hash>"
export PDK=sky130A
export SKY130_PDK_ROOT="$PDK_ROOT/$PDK"
export SKY130_MODEL_FILE="$SKY130_PDK_ROOT/libs.tech/ngspice/sky130.lib.spice"
export NGSPICE_EXE="$HOME/.local/ngspice/bin/ngspice"
export PATH="$HOME/.local/ngspice/bin:$PATH"
export NGSPICE_THREADS=1
```

Use the version hash installed on that machine. Verify tools and Python
packages before starting a long run:

```bash
which python3
python3 --version
which ngspice
ngspice -v | head -3
python3 -c 'import numpy, matplotlib, torch; print("Python packages OK"); print(torch.__version__)'
test -f "$SKY130_MODEL_FILE" && echo "official SKY130 model found"
python3 -m py_compile src/*.py
```

The official model path must resolve under the Ciel-installed
`sky130A/libs.tech/ngspice` directory. The project fallback is not equivalent
to the full foundry PDK and must not be cited as final PDK evidence.

## 4. Run without wasting hours

First run a smoke test:

```bash
python3 src/run_rl_optimization.py \
  --specs-json configs/pcie_gen2.json \
  --episodes 1 --steps 1 --seed 7 \
  --validate-top-k 1 --pvt-mode screen --pvt-corners 1 --pvt-workers 1
```

Then run the useful demonstration configuration:

```bash
python3 src/run_rl_optimization.py \
  --specs-json configs/pcie_gen2.json \
  --episodes 8 --steps 6 --seed 7 \
  --update-interval 4 \
  --robust-ac-corners 4 --robust-ac-every 2 --robust-ac-workers 4 \
  --robust-rerank-k 12 \
  --robust-local-candidates 12 \
  --validate-top-k 2 --pvt-mode screen --pvt-corners 11 --pvt-workers 4
```

For the final electrical/PVT evidence, do not retrain. Reuse the selected
design and run all 45 required combinations:

```bash
python3 src/run_rl_optimization.py \
  --specs-json configs/pcie_gen2.json \
  --reuse-design results/rl_optimization/final_validation.json \
  --pvt-mode signoff --pvt-corners 45 --pvt-workers 2
```

Start with `--pvt-workers 2`; increase to 4 only if CPU/RAM monitoring shows
that the machine remains responsive. `NGSPICE_THREADS=1` avoids nested CPU
oversubscription when several PVT processes run concurrently.

## 5. How to review correctness

Check that the run prints the configured official model path, uses the target
2.5 GHz Nyquist frequency, and writes a new `final_validation.json`. Inspect
the JSON fields `simulation_ok`, `full_metrics`, `pvt_corners`,
`pvt_passed`, `simulation_calls`, and `cache_hits`. Inspect the generated
netlist to verify that the `XM1`/`XM2` instances use
`sky130_fd_pr__nfet_01v8` and that the selected process is included with
`.lib ... <corner>`.

The numerical electrical pass criteria are the hackathon limits: 3-12 dB
peaking with the peak from 1.25-2.5 GHz, HD3 below -30 dB, noise below
1.5 mVrms, power below 15 mW, equalized eye width above 0.4 UI, and eye height
above 100 mV. The area value is currently a documented pre-layout proxy.

A response whose measured maximum is at the AC sweep boundary is rejected as
a final pass and penalized during search, because the simulator has not
established the location of the true maximum in that case.

The DFE tap deserves a specific review note. A CTLE AC sweep has no transient
ISI information, so PPO cannot infer the best DFE coefficient from AC alone.
After the transient waveform is measured, the code evaluates 26 tap values
from 0 to 250 mV in Python and reports the one with the strongest normalized
eye margin. This avoids 26 additional SPICE runs, but it is still a behavioral
DFE model rather than transistor-level feedback circuitry.

When robust AC mode is enabled, the top nominal candidate pool is additionally
re-ranked on four real critical corners using a worst/mean reward blend. The
flow also probes a bounded local neighborhood around the best nominal
candidate, so it can discover a robust design that PPO did not explicitly
visit. These probes are evaluated before full validation; this is the
search-time robustness mechanism and does not replace the required 45-corner
sign-off.

## 6. Known boundary, stated plainly

The current repository does not contain a placed layout, DRC/LVS report,
parasitic extraction, or transistor-level DFE implementation. Therefore
`area_validated=false` and `physical_signoff=false` are expected. Closing the
physical-design gap requires creating the CTLE layout with the available
Cadence/Magic/KLayout flow, running DRC/LVS/PEX, and replacing the proxy with a
measured layout area. The DFE value is a behavioral one-tap receiver model for
system-level eye evaluation; a transistor-level slicer/feedback path is a
separate circuit-design task, not something that can be claimed from the
current Python post-processing step.
