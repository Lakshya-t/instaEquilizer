# One-anchor physics model retrospective protocol

This diagnostic asks how accurately one manual CTLE operating point per corner can predict other designs in the existing two-corner OP/AC pilot. The pilot outcomes were already published. This protocol freezes the model and scores before this replay and uses no candidate outcomes to fit or adjust the model. The candidate set contains optimizer-generated points clustered in one small region. A replay on future independent designs would be required to establish generalization.

## Evidence and analysis unit

- Use the conventional pilot archive with SHA-256 `c12a3df5de75d655e983afd5e9de7dfcbf34a86ce746a97f57ac59325e144940` and the trained/untrained PPO pilot archive with SHA-256 `50eedfd8c4e5e5c86d954aa640e03da0f20d6ee8c0a4d9e1ad6e262c81b5b753`. Run the existing ledger audits on the corresponding extracted evidence. Require the shared frozen conventional specification, the same PDK and Ngspice pins across methods, and exact OP/AC coverage at TT (1.80 V / 27 °C) and FS (1.89 V / 125 °C).
- Use the analytical method's first search request as the calibration anchor. The physics model uses only that request's measured OP at each corner. The constant control copies the anchor's measured OP and AC metrics and physical status to every design in that corner. Exclude the anchor design from scoring.
- Include all training, search and validation requests, retaining failed constraints. Group by exact `Design` values and check the recorded evaluator key. Keep each unique physical design once, preferring the first noncached observation in alphabetical method order followed by request number. Check that paid repeats' four raw tables match the retained raw SHA-256 digests. Record every request's association and every run ID. Missing or invalid measurements, audit mismatches or differing repeat raw digests block the complete replay rather than allowing casewise deletion.
- Remeasure each OP and AC using canonical raw parsers. Check ledger physical status and published score-bearing metrics against that remeasurement. Record both analysis identities. For comparison use the arithmetic mean of the two side voltages for source and drain, the minimum `VDS − VDSAT` over the five banks, supply power, and low-frequency gain, Nyquist gain, peak gain, boost and sampled peak frequency.

## Fixed equations

Use the measured quantities for the positive half of the symmetric OP at the anchor. Subscript 0 denotes an anchor quantity. Each `I0` is the intrinsic per-unit `id` and each conductance is the corresponding per-unit OP vector. The number of units in the candidate reference, input and sink banks are `nr`, `nq` and `nk`. Gate and body currents are omitted. The source bridge carries zero DC current in a symmetric OP. The rails are ideal. For corner supply `V`, approximate the diode reference current with `nr[Ir0 + (gmr0 + gdsr0)(Vb − Vb0)]`. Solving against `(V − Vb)/Rb` gives

```text
Gr = gmr0 + gdsr0
Vb = (V − Rb nr (Ir0 − Gr Vb0)) / (1 + Rb nr Gr)
A = nq [Iq0 + gmq0 (VCM − VCM0) + gdsq0 (V − Vo0)]
B = nq (gmq0 + gmbsq0 + gdsq0)
C = 1 + nq gdsq0 Rd
K0 = nk [Ik0 + gmk0 (Vb − Vb0)]
K1 = nk gdsk0
Vs = Vs0 + (A − C K0) / (B + C K1)
I = K0 + K1 (Vs − Vs0)
Vo = V − Rd I
P = V [(V − Vb)/Rb + 2 I]
```

Approximate the input, sink and reference `VDSAT` by their anchor values. Use `Vo − Vs`, `Vs` and `Vb` as their respective `VDS`. The approximate physical screen requires finite values, positive branch and reference currents and power, positive anchor per-unit `VDSAT`, nodes within the existing ±1 µV rail tolerance, the canonical `1.95 V` terminal stress bounds, and at least `50 mV` `VDS − VDSAT` per bank. The calculation assumes symmetric branches and enforces resistor and branch balance by construction. It omits junction leakage and changes in inversion, `VDSAT`, and small-signal device conductances due to the new bias.

Call `ctle.half_circuit` with each candidate's passives, and bank conductances `nq × (gmq0, gmbsq0, gdsq0)` and `nk × gdsk0`. Use exactly 501 analytical frequencies from 1 MHz to 100 GHz at 100 points per decade. Use the canonical gain and log-frequency interpolation, including the requirement for a unique interior sampled peak. An absent predicted peak remains missing in the numerical summary and fails the peak screen. Device capacitances are absent from this half-circuit approximation. Do not align the approximate power or AC response to measured candidate values.

## Fixed comparisons

Report per-corner signed bias (prediction minus measurement), mean absolute error and maximum absolute error for the OP and AC quantities and the same errors for worst-corner power per design. State the paired sample count for every metric. For worst-corner power ordering, compare all unordered pairs using the exact sign of the measured and predicted differences. Count measured ties separately, then concordant, discordant and predicted ties. Use all design pairs, including infeasible designs, for the power-ordering diagnostic.

Report true pass, true fail, false pass and false fail for physical status, each registered AC metric, and the combined screen at each corner. For each design combine the two corner results with logical AND and report the same four counts. Report out-of-range and unavailable predicted metrics as screen failures. A false pass represents predicted compliance with measured noncompliance. The pilot does not include transient, noise, channel/receiver or broader PVT evidence for this check. The replay cannot establish prospective simulation savings or substitute its approximate screen for measured constraints.
