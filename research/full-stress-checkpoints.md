# Revised direct-drive grid checkpoints

Experiment `bridge-stress-v2-33a6b3a75cc64054a2e6c4c159096198` uses clean source `0eae96c` and the verified revised OP/AC parent. Each of the 45 registered process, supply and temperature triples calls two HD3 transients, an AC noise calibration and a noise analysis. The simulator can reject a case or block a dependent analysis. Each completed process slice is independently reconciled and archived as it becomes available. [Protocol](bias-stress-protocol.md)

| Process | Valid direct-drive corners | Authenticated analyses | Minimum tone reserve | Archive |
| --- | ---: | ---: | ---: | --- |
| TT | 9 of 9 | 36 | 149.010 mV | [Evidence](evidence/bridge-stress-v2-33a6b3a75cc64054a2e6c4c159096198-tt.zip) · [SHA-256 index](evidence/bridge-stress-v2-33a6b3a75cc64054a2e6c4c159096198-tt-index.json) |

The TT archive SHA-256 is `5a3c8af22dd1e8c354c7e5ba6aba025ac5027855be33cda7a4be4a5470d82c5e`. It preserves the full registration and all 36 sealed analysis files for TT. The partial replay recomputes distortion, power, reserve and noise from raw data for the exact three supplies and three temperatures. It leaves the other processes open.

```sh
stress=bridge-stress-v2-33a6b3a75cc64054a2e6c4c159096198
grid=bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651
python3 -m zipfile -e "research/evidence/$stress-tt.zip" "results/$stress"
python3 -m zipfile -e "research/evidence/$grid.zip" results/revised-grid
OPENBLAS_NUM_THREADS=1 python3 -m research.audit.check_bias_stress \
  "results/$stress" "results/revised-grid/$grid.json" --process tt
```
