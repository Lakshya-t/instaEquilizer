# Revised bridge HD3 and noise at registered corners

The first run tests FS at 1.89 V and 125 °C, the previously observed
minimum DC reserve in the revised OP/AC grid. This is a targeted stress
point selected from an earlier result. Additional points require explicit
selection from the same 45-corner grid. A full-grid invocation has its own
registration and a budget of up to 180 Ngspice analyses.

Before launching Ngspice, require the declared SHA-256 of the passing
revised OP/AC aggregate. Replay exactly 45 linked OP/AC pairs, the
continuation journal and the inherited six-point experiment. Authenticate
the live SKY130A model, Ngspice 44.2 executable and revised 1.30 V design.
Preserve the original supply, temperature, model section, load and direct
drive for every selected triple. Each new run records the exact OP and AC
parents plus the grid and measurement registration hashes.

Use the existing [HD3 and noise measurement protocol](measurement-protocol.md).
Apply the 2.5 GHz, 100 mV differential peak stimulus at the two original
maximum time steps, 3.125 ps and 1.5625 ps. Preserve the settling time,
fit windows, sample coverage, linear-fit checks and 0.5 dB convergence
threshold. Both transient records must pass the same physical guards,
including at least 50 mV of VDS−VDSAT reserve on every bank at all native
samples. Independently calibrate AC gain on the noise sweep. Check the
normalized input excitation and the pointwise PSD transfer within 0.5%.
Integrate differential noise over the same 100 kHz to 2.5 GHz band.

Budget two transient analyses, one calibration sweep and one noise analysis
per registered corner. An invalid AC calibration blocks noise measurement.
Retain individual logs, manifests and raw files for all attempted analyses.
Report measurement validity, physical status and HD3 convergence separately.
The scope is direct-drive schematic measurement, with no release spec
assessment. Per-corner records remain after interruption, and separate
invocations can measure additional explicitly selected triples.

```sh
grid=bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651
OPENBLAS_NUM_THREADS=1 .venv/bin/python -m research.instaequilizer.bias_stress \
  --ngspice .venv/usr/bin/ngspice \
  --pdk-root .ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A \
  --grid-report "results/research/$grid.json" \
  --grid-sha256 c36ce2b99d8071e56643fc2bb256d6ec7eb3c1de01adae00ac788a69d561b8f9 \
  --corner fs 1.89 125
```

The first hot-corner execution recorded three completed analyses and rejected all three at the evidence validation step. The Python verifier compared in-memory tuples with JSON arrays after reading the manifest. The corrected comparison takes canonical JSON on both sides and distinguishes the payload after round-trip. It does not change the deck or electrical criteria. The [original failed attempt](evidence/bridge-stress-v2-28a7c0f0cf5c4b559e5d2115d03483c5.zip) remains archived. Use `--all-corners --workers 2` for the same measurements across the full exact grid.
