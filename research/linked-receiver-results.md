# Nominal linked receiver results

The nominal 5 Gb/s experiment connected each matched passive channel directly to the authenticated SKY130 manual bridge. Both profiles passed the preregistered physical screens, pulse checks, time-step agreement and 32-symbol direct NRZ comparison. The long test waveforms use linear superposition of the measured pulse. The direct transistor transient covered the short pulse and NRZ probes. See the [receiver protocol](receiver-protocol.md).

| Profile | Nyquist channel loss | Maximum direct NRZ prediction error, channel / CTLE | Minimum direct device-bank VDS−VDSAT |
| --- | ---: | ---: | ---: |
| Lower-loss | 1.647 dB | 0.115 / 1.849 mV | 111.44 mV |
| Higher-loss | 6.021 dB | 0.030 / 0.254 mV | 114.56 mV |

Across the six linked captures, mean CTLE power with bias was 3.92981–3.93041 mW. The largest 5 ps versus 2.5 ps time-step disagreement was 0.0485 mV. The largest passive ABCD witness disagreement was 0.2341 mV. The lower-loss CTLE superposition error was 1.849 mV of the declared 2 mV allowance in the direct 32-symbol check.

| Profile and condition | Channel only | CTLE | CTLE + fixed 20 mV DFE | CTLE + calibrated DFE |
| --- | ---: | ---: | ---: | ---: |
| Lower-loss, clean | 190.21–190.22 mV | 172.73–172.83 mV | 132.73–132.83 mV | 182.73–182.83 mV |
| Lower-loss, stressed | 189.90–189.95 mV | 173.09–173.40 mV | 133.09–133.41 mV | 181.00–181.18 mV |
| Higher-loss, clean | 115.45 mV | 147.03–147.04 mV | 107.03–107.04 mV | 147.03–147.04 mV |
| Higher-loss, stressed | 115.17–115.25 mV | 147.05–147.24 mV | 107.60–107.80 mV | 147.05–147.24 mV |

The table spans the two independent held-out blocks and reports the 5th-to-95th percentile separation at calibration-locked decision phases. The fitted tap was −5 mV on lower-loss and 0 mV on higher-loss. On lower-loss, the calibrated DFE recovered part of the CTLE eye-height decrease. On higher-loss, the CTLE increased eye height and reduced observed phase-grid width from 0.55 to 0.40 UI. The higher-loss CTLE phase was at the sampled grid edge, which limits interpretation of that width.

All configurations recorded 0 errors in 4,032 scored positions per block and condition at the locked phase. The nominal one-sided 95% upper bound per block is 0.000743 under independent Bernoulli errors. The phase sensitivity curves include errors away from the locked phase. Two seed blocks and a decision-feedback receiver provide limited evidence about dependent errors. The experiment supports a nominal modeled eye comparison, with BER ranking, rare BER, transistor-level DFE, full PVT performance and PCIe compliance outside its scope.

## Reproduce

Use the pinned Ngspice and Python environment and authenticated nominal M3 and M4 reports with their sealed runs from the same PDK installation. The CLI stores the preregistration, six unique run directories, capture journal, manifest hashes and receiver result together.

```sh
OPENBLAS_NUM_THREADS=1 "$python" -m research.instaequilizer.link \
  --ngspice "$ngspice" --pdk-root "$sky130_root" \
  --ctle-parent "$m3_nominal_report" --measurement-parent "$m4_measurement_report"
```

An archived result can be remeasured from the six sealed raw captures without another Ngspice invocation. Use the exact protocol revision and the pinned NumPy version.

```sh
OPENBLAS_NUM_THREADS=1 "$python" -m research.instaequilizer.link --measure-capture "$link_run_directory"
```

## Archived repeat

Experiment `link-v1-1c1e5d11e4b04ffbb81f4cb496b54036` ran the committed receiver source on the original authenticated M3 and M4 parents. The tracked tree had no changes at preregistration. Five unrelated bias-study files were present outside the tracked tree. Its six raw TSVs and all profile-level receiver results reproduced the first capture, `link-v1-108dffbe989d4198a8f4205e1387d14f`, exactly. The archive includes the precise protocol text used at capture and a separate direct-convolution check. That check reproduced the four physical-waveform comparison residuals and all 32 center eye heights and error counts. [Archive](evidence/linked-receiver-v1-1c1e5d11e4b04ffbb81f4cb496b54036.zip) · [SHA-256 index](evidence/linked-receiver-v1-1c1e5d11e4b04ffbb81f4cb496b54036-index.json)
