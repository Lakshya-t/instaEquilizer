# Two-corner CTLE optimization pilot results

The five declared conventional methods completed on clean commit `d13b443e402d4f9b77dc5eed5c550077d4491618` with seed 4101. The independent ledger replay reconciled all 120 authenticated Ngspice analysis runs, including their request IDs, exact corner pairs, executable and model identities, netlist hashes, raw measurements and per-phase costs. The replay independently recalculated supply power and sampled AC peaking from raw data.

| Method | Feasible search candidates | Search analyses | Fresh validation analyses | Selected worst-corner power (mW) | Fresh validation |
| --- | ---: | ---: | ---: | ---: | --- |
| Analytical | 1 / 1 | 4 | 4 | 4.372338 | Feasible |
| Uniform random | 5 / 6 | 24 | 4 | 4.073815 | Feasible |
| Latin hypercube | 5 / 6 | 24 | 4 | 4.078912 | Feasible |
| Differential evolution | 5 / 6 | 24 | 4 | 4.093909 | Feasible |
| Bayesian optimization | 6 / 6 | 24 | 4 | 4.130690 | Feasible |

Each search and validation covers TT at 1.80 V and 27 °C and FS at 1.89 V and 125 °C. Power is the larger of the two bias-inclusive DC powers for each candidate. All three infeasible choices and the full proposal and validation ledgers are retained. The analytical method uses one manual candidate and therefore has a lower simulation cost. A single seed and restricted parameter space leave comparative performance unresolved. The pilot measures OP and AC feasibility. Receiver, HD3, noise and full-grid fitness for these selected candidates remain open.

All inputs, timing, budgets and source bindings are in the [verified pilot archive](evidence/bias-screen-pilot-v1-clean.zip). Its SHA-256 is `c12a3df5de75d655e983afd5e9de7dfcbf34a86ce746a97f57ac59325e144940`. The [archive index](evidence/bias-screen-pilot-v1-clean-index.json) lists each file digest and each sealed run's commit. [Frozen protocol and commands](bias-screen-pilot.md)

```sh
python3 -m zipfile -e research/evidence/bias-screen-pilot-v1-clean.zip results/pilot-replay
OPENBLAS_NUM_THREADS=1 python3 -m research.audit.check_bias_pilot results/pilot-replay/bias-screen-pilot-v1-*
```
