# Bridge v2 nominal local mismatch operating-point probe

This experiment asks whether the authenticated SKY130A `tt_mm` section
produces seed-dependent output offset in the complete direct-drive v2
bridge CTLE. A paired 4 µm by 0.5 µm NFET experiment already verified
seeded local mismatch and exact replay for `tt_mm`. Its v1 archive has
SHA-256 `e716f085b1c288a9bd5d7c3e069957b6fec2748e603b1c1e5c57613c6501fd57`.
[Paired-device results](statistical-results.md)

## Frozen fixture and schedule

- Use the canonical CTLE v2 core and drive at 1.80 V, 27 °C and 1.30 V
  input common mode. Apply zero differential DC input. Keep the two
  eight-unit input banks, two 24-unit sink banks, four-unit reference
  bank, the same connections, geometry and diffusion annotations, 360 Ω
  drain resistors, 5.4 kΩ bias resistor, 510 Ω and 470 fF source bridge,
  and 250 fF per-side loads. The design contains 68 explicit NFET units.
  [Canonical v2 sizing](bias-revision.md)
- Run `tt` then `tt_mm`, each with seeds 104729, 130363 and 169087 in
  that order, followed by a repeat of 104729. Each case runs one DC OP
  in a fresh, single-threaded Ngspice 44.2 process with the shared 60 s
  timeout. No case is replaced or retried within the experiment. Record
  all eight attempts and preserve any available raw output, deck, logs,
  execution details and hashes. The journal is flushed after every case.
- Authenticate the complete pre-read library and selected model closure
  against model-lock SHA-256
  `9ffef488091d428fc4b81e376f9e2ef8fa67b9545f95358d956c00974f8b0532`.
  Require the Ngspice binary SHA-256
  `5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84`
  before execution. Use `.option seed=<seed> seedinfo` and require the
  logs to report the requested seed exclusively, the declared temperature
  and the expected OP completion. Voltage readouts on isolated nodes
  record the active `(mc_mm_switch, mc_pr_switch)` as `(0, 0)` for `tt`
  and `(1, 0)` for `tt_mm`.

## Measurements and checks

- Require 68 consecutive device rows for the single OP, finite declared
  columns, identical shared circuit readings across the device rows, and
  the requested supply and both gate drive voltages within 1 µV. Verify
  each model instance's width (4 µm), length (0.15 µm input or 0.5 µm
  sink/reference) to relative tolerance 10⁻⁸, and one finger.
- Read VDSAT, intrinsic ID, gm, gds and threshold voltage directly from
  each individual NFET, indexed by bank and unit. Compute each unit's
  terminal voltages and VDS−VDSAT from its connected nodes and model
  VDSAT. Require VDSAT, ID, gm and gds to be positive and VDS−VDSAT to be
  at least 50 mV for **every** unit. Apply the canonical rail and terminal
  stress checks, positive bank drain current and absolute bank body current
  at most 1% of its drain current. Report the minimum VDS−VDSAT per bank
  and global minima of the guard, ID, gm and gds with their unit names.
- Recompute KCL and KVL from the existing independent drain, gate and body
  bank ammeters, resistors and node voltages. Require a maximum KCL
  residual at most 0.1% of the smallest bank drain current and a maximum
  KVL residual at most 1 mV. Require positive core power from the VDD
  branch and agreement within 0.1% with the total bias and drain resistor
  currents times VDD. Record both values. Input and switch-witness fixture
  power is outside the core power boundary.
- Report signed output offset `V(outp) − V(outn)`, signed source offset
  `V(sp) − V(sn)`, and output common mode. In `tt` the source and output
  imbalances must both be at most 10 µV and all four raw files must agree
  byte for byte. In `tt_mm` the range of signed output offsets among the
  three distinct seeds must exceed 10 µV and the repeated seed raw files
  must agree byte for byte. The offset range is a detection criterion.
  Mismatch offsets have no performance acceptance limit in this probe.
- Report execution, measurement, OP checks and seed behavior separately.
  Every scheduled case must have a valid measurement for its section to
  verify behavior. An invalid or failed result remains in the record.
  Exit zero requires both behavior checks and all per-case OP checks to pass.

This is a three-seed nominal DC behavior check with one replay. Global
process Monte Carlo, variation across deterministic PVT triples, AC,
transient and receiver metrics, physical implementation and yield are
outside the experiment's scope.

## Reproduction

```sh
.venv/bin/python -m research.instaequilizer.ctle_mismatch \
  --ngspice results/pinned-tools/ngspice/usr/bin/ngspice \
  --pdk-root results/pinned-tools/sky130A \
  --output results/research
```
