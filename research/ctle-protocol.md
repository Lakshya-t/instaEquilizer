# Bridge CTLE, manual experiment v1

This is a schematic feasibility experiment at a new 1.8 V supply. The historical
1.2 V design, its split degeneration network and reported metrics remain separate.
Here the bridge carries zero differential DC current at balance, and a diode NFET
fed through Rb from VDD sets the gate bias for both grounded-source sinks. The
1.8 V device class gives room for both VDS margins and drain swing. Test the
consequences at 1.2 V too, with all components and input common mode held fixed.
This adverse control cannot establish feasibility or infeasibility for all
designs at that voltage.

## Preregistered procedure

First require the independent RC reference and actual TT device characterization.
Use TT curves to hand-size an input unit bank at about 0.3 V source bias and
choose a same-geometry mirror ratio and Rb from measured sink and reference
currents. Aim for order 1 mA per branch, with Rd for order 0.4 V of DC drop.
Choose Rs and Cs using the differential half-circuit to place the gain boost near
Nyquist. Freeze the manual values and rationale before simulating the circuit.
Any future changes require a separately named experiment. No automated search,
randomness, ranking or seed selection in v1.

* Run OP, AC, transient separately at TT, 27 °C, 1.8 V. Also run OP at TT,
  27 °C, 1.2 V. For a later partial PVT screen use OP and AC on the Cartesian
  product of tt, ss, ff, sf, fs with VDD in {1.71, 1.80, 1.89} V and temperature
  in {0, 27, 125} °C. Retain failed runs. The explicit loads and bridge are ideal,
  fixed, noiseless capacitors and ideal resistors (thermal noise in noise analysis).
  There is no statistical variation, extracted interconnect or passive corner.
* Each NFET is an explicit parallel bank of identical W=4 µm, nf=1 devices.
  Each input device has L=0.15 µm, and reference and sinks have L=0.5 µm.
  At scale 1 µm the installed Xschem `sky130_fd_pr/nfet_01v8.sym` defaults for
  0.29 µm diffusion give AD=AS=1.16 µm², PD=PS=8.58 µm and NRD=NRS=0.0725
  per unit. No diffusion sharing assumed. Bodies at ground via zero-volt
  ammeters, no ideal bias currents. Log internal quantities on the first unit
  of each bank. All units within a bank have identical terminals and models.
  This equivalence would need revision for mismatch.
* Drive the gates directly with equal, opposite ideal sources about the stated
  common mode. The differential output is drain on input + side minus drain
  on input − side, so LF gain is inverting. Keep 250 fF to ground **per drain**,
  a conservative interpretation of the historical load. The ideal driver and
  input common-mode generator are test fixtures. No transmitter, channel,
  termination, DFE or layout claim.
* Require DC and **every** transient sample, including startup, to keep all
  physical signal and bias nodes in [0,VDD], with 1 µV numerical slack.
  Require each NFET to have positive drain current and VDSAT and at least
  50 mV of VDS−VDSAT reserve (a design guard, no universal saturation boundary).
  Require DC gm and gds positive. No forward-biased body junction allowed
  beyond 1 µV. Require |DC body current| ≤1% of each bank's drain current.
  Transient body current includes displacement and is recorded separately.
  Use 1.95 V as the VGS, VDS, |VBS| upper bound, conservatively also check
  |VGD|. See [SKY130 device model
  range](https://github.com/google/skywater-pdk/blob/7198cf647113f56041e02abf3eb623692820c5e1/docs/rules/device-details.rst#L4-L17).
  These limits are a model-domain and compliance screen, no reliability claim.
* Check balanced DC drain/source pairs to within 10 µV. Check source/drain/
  reference KCL and KVL from bank currents, resistor drops and measured nodes
  to 0.1% of branch current and 1 mV respectively. This allows numerical
  solver and leakage errors, well below the headroom guard. Compute power
  delivered by the only core supply as −VDD·I(Vdd), including the reference.
  For transient, trapezoidally average over the entire record including startup.
  Independently compare against the sum of currents through both drain
  resistors and Rb times VDD (relative error ≤0.1%). Require positive power.
  Fixture power excluded. No area estimate.
* Differential transient is 100 mV peak, a small signal relative to 1.8 V but
  large enough to exercise finite swing, at 2.5 GHz (5 Gb/s NRZ Nyquist).
  Require time zero through 16 cycles to within 1 fs, max step 2 ps (200
  intervals/cycle), both actual gate waveforms within 1 µV of requested.
  This checks that particular stimulus only. It does not bound PRBS excursions.
* AC uses 1 V differential normalization, 1 MHz–100 GHz, 100 intervals/decade
  with both endpoints. Verify each complex gate amplitude to 1 nV. Reject
  zero or nonfinite gain, incorrect LF polarity or nonunique or boundary
  global peak. Report sampled peak (grid ratio ≈1.0233), relative boost
  above 1 MHz and absolute gain at 2.5 GHz by linear dB interpolation on log
  frequency. Compare the same grid with both ideal loaded and OP-linearized
  models from [theory](theory.md) without fitting. Report discrepancies,
  no post hoc matching threshold. High-frequency tail extends the search
  window, without guaranteeing model accuracy throughout.
* Record execution, measurement and physical status separately. AC, OP or
  this tone alone cannot certify a design. There is no new spec pass rule
  or claim of PCIe compliance. All limits above are engineering screens
  frozen for determining whether further investigation is worthwhile.

## Frozen sizing before any CTLE run

The TT 27 °C [device protocol](device-protocol.md) produced gate sweep
`device-tt-27-gate-5c6fd8ccf64642fdb07162fd0c4e3b82` and drain sweep
`device-tt-27-drain-b450832af3b34a1188c2f2708bfa09a6`. The gate sweep passed.
The drain sweep has valid current measurements but failed its positive
intrinsic Cdd check and PMOS conduction check. This experiment uses NFET
gate-sweep current, gm and VDSAT for sizing. It uses neither PMOS nor
intrinsic capacitance derivatives to size the circuit. The failed device
checks remain relevant to G1. No full gate pass is implied.

At VDS = 0.6 V, VSB = 0.3 V and VGS = 0.9 V one input unit reads 110.62 µA
and 1.079 mS. Eight units give 0.885 mA and 8.63 mS at that bias.
The measured drain trend at VGS = 0.9 V suggests ~146 µA at 1.1 V VDS,
so eight units should be close to 1 mA in circuit. Fix VCM = 1.2 V. The
0.83 V gate-sweep point on the longer device yields 44.68 µA and 178 mV
VDSAT. A bank of 24 approximates 1.07 mA. With four reference units the
first-order Rb estimate is (1.8 − 0.83)/(4 × 44.68 µA) ≈ 5.43 kΩ. Use
5.4 kΩ. The unequal drain voltages will affect the actual mirror ratio.

Use 360 Ω per drain for ~0.39 V of DC drop. Choose Rs = 510 Ω for
1 + gm Rs/2 ≈ 3.2 and Cs = 470 fF for a 664 MHz zero and a ~2.12 GHz
ideal degeneration pole. With 250 fF per side the drain pole is ~1.77 GHz.
At 8.63 mS, Eq. (2) predicts ~−0.26 dB LF gain and ~3.53 dB maximum
gain near 1.70 GHz. These are estimates for component selection, separate
from the subsequent OP-based prediction. No parameter fitting after AC.

## Reproduction

```sh
python3 -m research.instaequilizer.ctle --ngspice .venv/usr/bin/ngspice --pdk-root .ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A --output results/research
```

The default nominal run includes the 1.2 V sensitivity control. A control
failure is recorded and does not imply a nominal physical failure. Add
`--screen` for the separate partial OP and AC experiment. Both modes write
an experiment JSON listing run IDs and manifest hashes. An exit code of 0
checks execution and measurements and the physical checks in scope, with
the adverse control exempt from physical acceptance. No full-spec pass.

The optional `--workers 2` runs two independent corner jobs concurrently. A
JSONL journal records completed corners in completion order. The final JSON
uses declared grid order and is only emitted after the jobs finish. Each job
retains separate OP and AC processes, raw files and logs. Interrupted journals
are partial evidence and cannot count as completed screens.
