# Extended nominal v2 receiver results

The replay scored eight independent blocks of 16,384 NRZ positions each at the original calibration phase. All four receiver configurations had **0 errors in 131,072 scored positions** for each combination of channel profile and clean or stressed condition. No consecutive error runs were observed. The two 1.30 V common-mode channel/CTLE pulse models and their six authenticated nominal direct probes are from the original linked v2 capture. The clean calibration reproduced the archived settings exactly. Lower-loss used 0.60 UI at the channel tap and 0.55 UI at the CTLE, with a fitted tap of −6 mV. Higher-loss used 0.85 UI and 0.95 UI, respectively, with a fitted tap of −1 mV. The stressed replay used the registered sample jitter, ±2 mV offsets and 0.33683 mV RMS differential noise. [Protocol](heldout-receiver-protocol.md) · [Seed registration](heldout-receiver-registration.json) · [Original v2 archive](evidence/linked-receiver-v2-89b12f531f144e969dc042729728073e.zip)

| Profile and condition | Channel only | CTLE | CTLE + fixed 20 mV DFE | CTLE + calibrated DFE |
| --- | ---: | ---: | ---: | ---: |
| Lower-loss, clean | 190.04–190.23 mV | 169.70–169.77 mV | 129.70–129.77 mV | 181.70–181.76 mV |
| Lower-loss, stressed | 189.82–189.90 mV | 170.05–170.27 mV | 130.05–130.27 mV | 180.00–180.47 mV |
| Higher-loss, clean | 115.46–115.50 mV | 144.37–144.40 mV | 104.37–104.40 mV | 145.97–145.99 mV |
| Higher-loss, stressed | 115.26–115.34 mV | 144.99–145.25 mV | 105.01–105.34 mV | 145.70–145.80 mV |

The table reports the range of block eye heights using the 5th-percentile high and 95th-percentile low at the locked sample. On lower-loss, the fitted tap recovered part of the CTLE's eye-height decrease relative to the channel tap. On higher-loss, the CTLE increased eye height and the fitted tap added a smaller improvement. The +20 mV tap reduced eye height in both profiles. The higher-loss CTLE decision phase is at the original 20-point calibration grid's edge. A phase-width comparison requires the shorter original replay.

The nominal one-sided 95% per-symbol upper bound is **2.29 × 10⁻⁵** per row and assumes independent Bernoulli errors with a common probability across the stressed offsets. Pairing the same seeds across all configurations gives correlated comparisons, and the channel pulse memory and DFE recurrence can correlate errors within a block. Using only the independent blocks, the exact one-sided 95% upper bound on the probability of at least one error in a 16,384-symbol block is **31.23%** for clean (0 of 8 blocks) and **52.71%** within each stressed offset (0 of 4 blocks). These bounds are conditional on the modeled conditions and apply individually to each profile and configuration. The zero counts offer no error-rate ranking. Physical qualification comes from the archived short transients, including a 32-symbol direct transistor check per profile. The extended result supports a nominal pulse-model eye comparison. Rare BER, receiver hardware, silicon performance, PVT link robustness and PCIe compliance remain unverified.

## Evidence and reproduction

The full [result JSON](evidence/nominal-v2-heldout-pulse-replay-v1.json) records qualification metrics, frozen calibration, seeds, sampled-voltage and decision hashes, per-block eye percentiles, error counts and burst histograms. Its SHA-256 is `26525d93b2715a4ff82e01128182e0d6b30b6e02723ad70968695fb82165fded`. The run used the NumPy 2.3.5 version declared by the parent capture. The command uses the sealed archive and runs without an Ngspice or PDK installation. The output path must be new.

```sh
OPENBLAS_NUM_THREADS=1 .venv/bin/python -m research.instaequilizer.link_heldout \
  research/evidence/linked-receiver-v2-89b12f531f144e969dc042729728073e.zip \
  results/nominal-v2-heldout-pulse-replay-v1.json
```

The revised legacy replay reproduced the archived v1 repeat and v2 receiver metrics and input identities exactly. An extended repeat reproduced all metrics and sample digests. The recorded scoring-source identity reflects the checkout at execution. The sampling regression matches every point of the legacy dense waveform interpolation at all 20 phases on a synthetic test with clipped jitter and finite stream boundaries. A separate dense convolution and scalar DFE verified the first registered block's error counts and eye percentiles across both profiles, both conditions and all four configurations.
