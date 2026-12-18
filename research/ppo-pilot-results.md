# PPO bias-screen integration pilot results

Both policy arms completed on authenticated Ngspice 44.2 and SKY130A from clean commit `d2ae9f4b2d120a6bbceef7630d79f1486b70bac4`. The experiment used training seed 4101 and matched deployment noise at seed 4102. The shared objective was the larger of the two bias-inclusive OP powers after physical and AC screening. The two corners were TT at 1.80 V and 27 °C and FS at 1.89 V and 125 °C. [Preregistration](ppo-protocol.md)

| Arm | Feasible training requests | Feasible search requests | OP/AC attempts (training / search / validation) | Selected power (mW) | Fresh validation |
| --- | ---: | ---: | ---: | ---: | --- |
| Trained PPO | 3/4 | 6/6 | 16 / 24 / 4 | 4.068727 | Feasible, 4.068727 mW |
| Untrained policy | — | 5/6 | 0 / 24 / 4 | 4.109039 | Feasible, 4.109039 mW |

Both arms selected their sixth deployment proposal. The trained arm selected 5.891476 kΩ bias resistance, 376.658944 Ω load resistance and 519.303752 fF degeneration capacitance. The untrained arm selected 5.821699 kΩ, 380.248080 Ω and 511.636215 fF. The worst power for both designs was at FS. All four raw OP/AC tables for each selected design matched its fresh validation tables byte for byte.

All 72 analyses completed and yielded valid measurements. The first PPO training request received zero reward after its FS boost measured 2.88984 dB against the 3 dB minimum. The fourth untrained deployment request fell below the same minimum at 2.86975 dB. The ledgers retain both infeasible designs and record zero cache hits or budget rejections.

The trained arm used about 224 s for its training phase and 391 s for search and validation. The control used about 391 s for search and validation. Each paid analysis started one Ngspice analysis subprocess and one version probe. Simulator subprocess CPU time was unavailable in the ledger. The selected powers differ by 0.040312 mW in this paired run. The study used one seed, two calibration corners and 16 extra analysis attempts for the trained arm. G6 remains open for an equal-total-cost, multi-seed comparison. Receiver performance, full PVT and release status were outside this screen.

## Evidence and replay

The archive contains separate ledgers, checkpoints, training transitions, netlists, raw tables, logs and manifests for `ppo-bias-screen-pilot-v1-ppo-00d5567334c5470c8c5e70bda49e5421` and `ppo-bias-screen-pilot-v1-untrained-04faea757ec5499ead79cfbfa0654480`. Its SHA-256 is `50eedfd8c4e5e5c86d954aa640e03da0f20d6ee8c0a4d9e1ad6e262c81b5b753`. [Evidence archive](evidence/ppo-bias-screen-pilot-v1-clean.zip) · [File-level index](evidence/ppo-bias-screen-pilot-v1-clean-index.json)

The raw-data audit independently recalculated supply power from resistor drops and the scored AC metrics from the complex transfer tables. It reconciled all 72 manifests, checked the selected candidates and validation lineage, and replayed the training rewards and update, checkpoint bytes and both deployment streams. Extract the archive into a new directory and run the paired audit on the extracted contents.

```sh
OPENBLAS_NUM_THREADS=1 .venv/bin/python -m research.audit.check_ppo_pilot \
  "$PPO_EVIDENCE"/ppo-bias-screen-pilot-v1-*
```
