# Bridge common-mode revision v2

This is a manual sensitivity experiment prompted by the **failed** v1 OP/AC
screen `bridge-v1-8e516c1c1fca4d258358b1f98e2567f1`
(SHA-256 `a08600375fc3736a215b5c6ad534c4f021ba94b5fa882c9cda69cdda84ba06d0`).
The choice below uses those results. This is a targeted retest, so there is
no independent test set here. See the [results](bias-revision-results.md)
for the subsequent run. The original `REFERENCE` remains unchanged.

## Sizing from v1 raw data

After checking the screen digest and all 45 OP manifest and file hashes,
recompute positive-side sink reserve as `sp_v - kp_vdsat` and input-pair
reserve as `outp_v - sp_v - qp_vdsat` from the original raw rows. The worst
sink is FS at 1.89 V and 125 °C, run
`ctle-op-def8f3ba1df44152b1960f90313bc8d5`. Its source voltage is 263.584 mV
and its modeled sink VDSAT is 249.681 mV. This leaves 13.903 mV against
a 50 mV requirement. Minimum input-pair reserve across the v1 grid is
816.879 mV (SF at 1.71 V and 125 °C), suggesting room to raise both gates.

At balanced DC the bridge carries no current. Ignore gate and bulk leakage,
hold VDD and the mirror gate fixed and linearize about the original OP.
Use bank conductances `gm, gb, gd = 8 × (qp_gm, qp_gmbs, qp_gds)` and
`gk = 24 × kp_gds`. For a small common-mode increment,

```
di = gk dVs = gm dVcm − (gm + gb + gd) dVs + gd dVd
dVd = −Rd di
a = dVs/dVcm = gm / [gm + gb + gd + gk (1 + gd Rd)]
d(Vd−Vs)/dVcm = −a (1 + Rd gk)
```

At that FS point the four conductances in order are 7.931, 1.201, 0.274
and 0.891 mS. With Rd = 360 Ω, a ≈ 0.764 V/V, the lowest among the 45
linearizations. Increasing Vcm by 100 mV predicts 76.4 mV more sink VDS,
a 24.5 mV fall at the drain, and 100.9 mV less input-pair VDS there.
The prediction neglects changes in VDSAT and conductances. Check both
device banks explicitly in simulation.

V1 nominal DC reserve of 139.445 mV fell to 118.281 mV over the tone
(minimum of both sink reserves at native samples of
`ctle-tran-c59363b9c29846d4849f80a281d11e5a`). For sizing, allow 1.5 times
that observed 21.164 mV excursion as an engineering estimate at high
temperature. The required shift is roughly
`(50 − 13.903 + 1.5 × 21.164) / 0.764 = 88.8 mV`. Round up to a 100 mV
fixture step. This estimate is neither a bound nor a new physical limit.

## Frozen before the v2 run

* Change only the ideal direct input common mode from 1.20 to **1.30 V**.
  Keep all devices, passives, supply points, amplitude, frequencies, solver
  settings and every electrical and measurement rule of the
  [manual protocol](ctle-protocol.md). Use its v1 measurement code directly.
* Run exactly one OP, AC and 16-cycle 2.5 GHz tone at TT 1.80 V 27 °C
  and at all five previous OP failures, SS 1.80 and 1.89 V and FS 1.71,
  1.80 and 1.89 V, all at 125 °C. That is six triples and 18 analyses.
  Retain all results including analyses after an OP failure. No seed,
  sweep over Vcm, adjustment, ranking or automated optimization.
* Require completed execution and valid measurements for all 18 and
  physical acceptance for each OP and tone, including VDS−VDSAT ≥ 50 mV
  for **every** NFET bank at every native sample, including startup.
  AC reports gain and boost without a new performance gate. Report both
  sink and input-pair margins, output common mode and bias-inclusive
  supply power. No spec, complete PVT, mismatch or receiver pass.

The tone gives 1.25–1.35 V on each gate. A future DC-coupled link would
need its transmitter and receiver terminations to share the new 1.30 V
reference or use level shifting. With the nominal ±200 mV differential
Thevenin source, each ideal source spans 1.20–1.40 V before loss, leaving
310 mV to the lowest 1.71 V supply. Source and termination compliance,
common-mode impedance, tolerances, driver and reference power, ringing,
and the slicer's allowed input common mode require separate checks.
The existing 1.20 V link, noise and distortion measurements do not
transfer to v2. No transistor-level common-mode generator is modeled.

## Reproduction

```sh
.venv/bin/python -m research.instaequilizer.bias_revision --ngspice .venv/usr/bin/ngspice --pdk-root .ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A --output results/research
```

The aggregate records this protocol's digest, v1 screen identity, and
fresh run IDs and manifest hashes. An interrupted journal is partial
evidence only. Exit zero means the six-point screen met its stated checks.
