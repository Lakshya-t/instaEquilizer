# Revised-bias hot-corner distortion and noise

The corrected evidence verifier accepted all four analyses executed from clean commit `0eae96c` at FS, 1.89 V and 125 °C. This was the lowest DC-reserve point in the 45-corner revised grid. The previous three-run attempt and its provenance rejection remain in the [original archive](evidence/bridge-stress-v2-28a7c0f0cf5c4b559e5d2115d03483c5.zip).

| Quantity | Result |
| --- | ---: |
| Input differential sine | 100 mV peak at 2.5 GHz |
| HD3, coarse and fine | −58.216904 and −58.207914 dBc |
| HD3 difference | 0.008990 dB |
| Minimum sink VDS−VDSAT, fine tone | 73.862970 mV |
| Bias-inclusive average power, fine tone | 4.373087 mW |
| Differential input-referred noise, 100 kHz–2.5 GHz | 0.339029 mVrms |
| Differential output noise, same band | 0.364459 mVrms |

Independent FFT and cubic interpolation reproduced both HD3 values within 0.000002 dB. Independent PSD integration gave 0.339021 mVrms input and 0.364455 mVrms output. The recheck also recomputed time-domain supply power and all bank margins from the native raw vectors. The approved measurement protocol retains the same 50 mV physical guard and the 0.5 dB HD3 convergence tolerance.

These are direct-drive results for one corner with the canonical 1.30 V input common mode. [Protocol](bias-stress-protocol.md) · [Raw evidence and replay](evidence/bridge-stress-v2-53b5807d6a7d41cd9d4d1f30a20404ea.zip) · [SHA-256 index](evidence/bridge-stress-v2-53b5807d6a7d41cd9d4d1f30a20404ea-index.json)

For an independent replay, extract the hot-corner archive into a directory named by its experiment ID. Extract the grid archive separately, then pass its original aggregate to the checker.

```sh
hot=bridge-stress-v2-53b5807d6a7d41cd9d4d1f30a20404ea
grid=bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651
python3 -m zipfile -e "research/evidence/$hot.zip" "results/$hot"
python3 -m zipfile -e "research/evidence/$grid.zip" results/revised-grid
OPENBLAS_NUM_THREADS=1 python3 -m research.audit.check_bias_stress "results/$hot" "results/revised-grid/$grid.json"
```
