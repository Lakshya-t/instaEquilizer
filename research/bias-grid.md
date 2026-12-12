# Extending the 1.30 V bias experiment to the remaining OP/AC grid

## Frozen scope before the additional simulations

Keep the [v2 common-mode revision](bias-revision.md) unchanged. The six
[prior v2 measurements](bias-revision-results.md) are known. Those points
were chosen using the v1 failures and nominal. The old 45-point **v1**
data informed the bias choice. This continuation measures coverage and
is unsuitable as a blind generalization test.

* Use the [original CTLE protocol](ctle-protocol.md) for both OP and AC.
  Keep all dimensions, the mirror, ideal passives, load, direct drive,
  fixed Vcm = 1.30 V, electrical guards and measurement rules. The grid
  is TT, SS, FF, SF and FS × 1.71, 1.80 and 1.89 V × 0, 27 and 125 °C.
  This matches the v1 voltage tolerance and temperature stress screen.
  It omits negative temperatures, passive variations and random mismatch.
* Reuse only the six pinned v2 OP/AC pairs, TT 1.80 V 27 °C, SS 1.80 and
  1.89 V 125 °C and FS 1.71, 1.80 and 1.89 V 125 °C. Validate all 18
  earlier analyses against the prior report digest, manifests, model
  identities, deck, OP parent and raw measurements. Their six tones
  remain a separate subset. No further tones in this screen.
* Run each of the remaining 39 triples once for OP and once for AC, even
  after an electrical failure. Budget 78 new batch analyses, 78 version
  probes and at most two concurrent workers. No search, randomness,
  retuning or changes after observing results. Missing or corrupt evidence
  blocks the result. Retain all failed analyses. A journal alone is partial.
* Require exactly 45 distinct declared triples with 90 distinct linked
  OP/AC runs, valid execution and measurements, and physical acceptance
  at every OP, including ≥50 mV VDS−VDSAT at all banks. Report failures,
  minimum OP reserve and extrema of power, AC boost, peak frequency and
  absolute Nyquist gain. AC has no physical or new performance threshold.
  A zero exit indicates only this OP/AC screen. It cannot establish full
  PVT acceptance, dynamic limits, receiver operation, yield or signoff.

## Execution

Extract the archived six-point report and its 18 run directories into
the output directory before starting. Use the same locked PDK and Linux
Ngspice 44.2 binary. The report digest must be
`ab697bda1d94dbeb29fce9c3a5459df353c131aac27d65f86914c086f052e790`.

```sh
.venv/bin/python -m research.instaequilizer.bias_grid --ngspice .venv/usr/bin/ngspice --pdk-root .ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A --output results/research
```

To continue an interrupted run, append `--resume` with the printed
experiment ID after the process has stopped. The runner verifies and
retains each journaled result, including failures. Unjournaled attempts
interrupted before recording cannot be credited. Preserve their
directories and disclose any repeated work separately. A changed
protocol or invalid journal blocks resumption. A completed report is
never replaced.
