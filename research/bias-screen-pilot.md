# Revised bridge OP/AC integration pilot, version 1

This frozen diagnostic tests whether each conventional method can submit real candidates through the same authenticated evaluator and preserve a complete ledger. Its measurements apply to two operating points and one algorithm seed. The multi-seed study remains governed by the [optimization protocol](optimization-protocol.md). The full study needs a separate frozen run specification and an equal-cost learned-policy comparison with training and validation costs.

## Circuit and objective

Use the revised 1.30 V common-mode bridge design, with the transistor banks, bridge resistance and per-drain 250 fF load fixed. Select TT at 1.80 V and 27 °C as the nominal measurement point and FS at 1.89 V and 125 °C as the limiting point observed in the earlier six-point revision. Treat this earlier data as calibration for choosing the two screening corners.

Vary three knobs around the independently sized reference. The 4.8–6.0 kΩ bias resistor range adjusts nominal bias by roughly ten percent for a fixed reference gate drop. The 330–390 Ω drain resistor range sets an ideal load pole of roughly 1.6–1.9 GHz with 250 fF before circuit parasitics. The 380–560 fF bridge capacitance places the ideal degeneration zero at roughly 0.56–0.82 GHz. All search methods use identical linear bounds and the same reference consists of 5.4 kΩ, 360 Ω and 470 fF. All device and OP guards remain as preregistered for the canonical bench.

Apply the historical AC engineering thresholds of 3–12 dB relative boost and a peak from 1.25–2.5 GHz, inclusively, at the CTLE port. Require absolute CTLE gain at Nyquist to reach at least unity (0 dB) as this study's interpretation of the original Nyquist target. Rank only physically valid candidates meeting every AC limit at both corners. Minimize the larger of the two actual core-plus-bias powers. This screen does not include response across extra corners, channel loading, HD3, noise or eye limits. A feasible screen record carries no receiver or release spec assessment.

## Budget

Use seed 4101 from the broader protocol's fixed list. Cap each stochastic method at six search requests or 24 analysis attempts per seed. The deterministic analytical reference has one proposal and consumes four analyses. All methods reserve up to four additional analysis attempts for a fresh repeat of the best screen candidate when one exists. These small limits check simulator/optimizer integration and keep the maximum 120 search plus validation attempts across five methods within reach on a single computer. Retain the full ledger regardless of success. A continued comparison runs the remaining methods at their declared cap. Results from a partial method set do not rank algorithms.

DE and BO use identical four-point LHS starting populations for this seed. DE uses a 0.8 differential factor and 0.7 binomial crossover. BO uses a seeded draw of 512 points to maximize the constrained acquisition. Random and LHS use the six-point streams specified in the shared code. PPO is outside this integration pilot pending a frozen training workload and comparable offline cost accounting. The experiment specification is [machine readable](experiments/bias-screen-pilot.json).

## Run and replay

Extract the [v2 linked receiver archive](evidence/linked-receiver-v2-89b12f531f144e969dc042729728073e.zip) into a new directory. Use the result in its `link-v2-*` subdirectory and verify the SHA-256 in the archive index. The pilot remeasures that receiver capture before launching each method. Point the simulator and model arguments at the [pinned installation](installation.md).

```sh
OPENBLAS_NUM_THREADS=1 python3 -m research.instaequilizer.bias_pilot \
  --method analytical --ngspice "$NGSPICE_EXE" --pdk-root "$SKY130_PDK_ROOT" \
  --receiver-report "$RECEIVER_REPORT" --receiver-sha256 "$RECEIVER_SHA256" \
  --output results/bias-pilot
```

The supported methods are `analytical`, `random`, `lhs`, `de` and `bo`. Give each run a fresh output root when repeating a completed comparison. The ledger names each case and validates a feasible winner with a fresh run at both corners. Recompute candidate power and gain from raw tables and reconcile the ledger with its manifests using `python3 -m research.audit.check_bias_pilot results/bias-pilot/bias-screen-pilot-v1-*`.
