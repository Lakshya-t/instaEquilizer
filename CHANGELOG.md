# Changelog

## Research reconstruction in progress

- Preserved the historical submission and audited its numerical summaries, model checks, circuit topology, measurement paths and optimizer accounting.
- Pinned the official Ciel SKY130A build and Ngspice distribution. Added isolated simulator runs, raw data and log manifests, and a verified evidence archive.
- Characterized four transistor profiles and reproduced the historical bias failure. Added a source-bridge CTLE with a physical mirror bias, analytical derivation, calibrated differential measurements and a live schematic demonstration.
- Recorded the failed v1 hot-corner compliance checks and a preregistered manual common-mode retest. Kept the original results and criteria.
- Validated two passive channel profiles, implemented recursive behavioral DFE, and reproduced linked nominal receiver measurements with held-out pulse-model evaluation.
- Added a strict specification loader, screening evaluator and budget ledger as a foundation for controlled optimizer experiments.
- Documented contributor attribution and prepared a proposed MIT license pending rights confirmation.

See [progress](PROGRESS.md) and the [independent review](research/independent-review.md) for the scope of the evidence and open release criteria.
