# 1.30 V common-mode retest

The [preregistered design](bias-revision.md) changes the two gate biases
together by 100 mV. The bridge, mirror, load and 50 mV VDS−VDSAT guard
are unchanged. The same v1 measurement code evaluates the new v2 fixture.
These are schematic results with a fixed ideal common-mode source.

## Interpretation

At TT 1.80 V, 27 °C the input shift raised DC sink reserve by 83.02 mV
and reduced input-pair reserve by 94.11 mV. The nominal cost was 0.0752 mW
in DC power (+1.91%) and 0.0283 dB in absolute Nyquist gain. Peak boost
increased by 0.1147 dB. The drain common mode fell by 7.52 mV. Nominal
tone reserve at the sinks rose from 118.28 to 201.08 mV.

The limiting point in this subset was FS 1.89 V, 125 °C. The source rose
by 79.18 mV (linear estimate 76.4 mV). The drain fell by 16.57 mV (estimate
24.5 mV). This overestimate of drain motion is consistent with a declining
incremental sink conductance as its VDS rises (bank gds fell from
0.891 to 0.381 mS). Modeled sink VDSAT rose by
only 0.11 mV. The minimum sink reserve on the tone was 73.865 mV, leaving
**23.865 mV above the guard**. A common-mode error of order 30 mV could
consume that excess at a local DC source sensitivity near 0.8 V/V. This
is an estimate to motivate testing, with no guaranteed tolerance.

## Six-point screen

All 18 Ngspice executions completed with valid measurements. All six OP
and six tone records passed their physical checks. AC has no independent
physical verdict. The minimum reference-device reserve was 598.709 mV.
The other 39 v2 corners remain untested. The five v1 failures stand.

Minimum VDS−VDSAT in mV across both sides, and over all native samples for the tone.

| Process | VDD (V) | °C | v1 OP sink | v2 OP sink | v2 tone sink | v2 OP input | v2 tone input |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| TT | 1.80 | 27 | 139.445 | 222.466 | 201.076 | 912.223 | 814.174 |
| SS | 1.80 | 125 | 43.178 | 123.861 | 104.933 | 902.397 | 811.572 |
| SS | 1.89 | 125 | 29.732 | 109.785 | 90.411 | 966.717 | 873.988 |
| FS | 1.71 | 125 | 41.978 | 122.527 | 104.348 | 854.534 | 766.015 |
| FS | 1.80 | 125 | 27.512 | 107.380 | 88.698 | 919.072 | 828.459 |
| FS | 1.89 | 125 | 13.903 | 92.971 | 73.865 | 983.688 | 891.201 |

Bias-inclusive power, mean of drain voltages and small-signal AC response at v2.

| Process | VDD (V) | °C | OP (mW) | Tone (mW) | OP output CM (V) | Boost (dB) | Peak (GHz) | Gain at 2.5 GHz (dB) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| TT | 1.80 | 27 | 4.0057 | 4.0064 | 1.43183 | 3.7612 | 1.7378 | +2.3243 |
| SS | 1.80 | 125 | 3.9175 | 3.9184 | 1.44023 | 3.3145 | 1.5488 | +1.2729 |
| SS | 1.89 | 125 | 4.4350 | 4.4358 | 1.50223 | 3.3293 | 1.5849 | +1.5255 |
| FS | 1.71 | 125 | 3.3790 | 3.3799 | 1.38336 | 3.2547 | 1.5136 | +0.9198 |
| FS | 1.80 | 125 | 3.8614 | 3.8624 | 1.44551 | 3.2814 | 1.5488 | +1.2078 |
| FS | 1.89 | 125 | 4.3723 | 4.3732 | 1.50787 | 3.2830 | 1.5849 | +1.4611 |

During the six tone records, the output common mode spanned
1.38246–1.50832 V. A receiver integration test must verify acceptance
at that plane as well as signal swing, termination and reference
tolerance at the new gate bias. The tone leaves PRBS behavior, distortion,
noise, channel loading, DFE and the physical bias source for 1.30 V
unverified. The v1 linked receiver experiment uses a different bias.
Rerun the full grid and linked checks at the revised bias before any
robustness or receiver claim. No yield, layout or signoff conclusion.

## Evidence and replay

* Experiment `bridge-bias-v2-67cac16f393549a0a9b9791d8d03c94c.json`
  lists all 18 run IDs, each manifest SHA-256 and the prior screen identity.
  Aggregate SHA-256 `ab697bda1d94dbeb29fce9c3a5459df353c131aac27d65f86914c086f052e790`.
* Protocol SHA-256 `5aa2960c63118611725428c6a3657c11d0a1fdb47caf88ef6b4ee167e5d722da`.
  Ngspice 44.2 and locked SKY130A ran from development commit
  `4c587a5ec2b7b1754fd05e9caab34c2acd2a97ad` with local changes.
  Each manifest records its source identity including uncommitted files.
  The 18 version probes plus batch executions took 243.34 s summed over
  the runner's elapsed timers. The logs include a missing `spinit`
  warning with initialization disabled by `-n`.
* The [developer replay](audit/check_bias_revision.py) reads the aggregate
  and raw directories, checks lineage, logs and digests, compares each
  deck with the v1 nominal deck after accounting for PVT and Vcm, and
  remeasures AC, both sides' margins, reference reserve, drain common mode
  and power from resistor drops. This is a second calculation by the
  implementer. Independent review and clean-source reproduction remain open.

With the archived aggregate and its run directories together, point
`--runs` at their parent. The replay is pinned to these exact bytes.
For a fresh simulation, follow the [protocol](bias-revision.md).

```sh
.venv/bin/python -m research.audit.check_bias_revision --runs results/research
.venv/bin/python -m unittest discover -s tests -p test_bias_revision.py -v
```
