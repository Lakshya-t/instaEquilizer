# Documentation and Evidence

This directory contains the final project report, reviewer documentation and a compact evidence subset that can be inspected without running Ngspice.

- `instaEquilizer_Final_Submission_Report.pdf`: 12-page technical report submitted with the project.
- `REPRODUCIBILITY.md`: prerequisites, environment setup and run commands.
- `REVIEWER_GUIDE.md`: code map, reward/search explanation and review checklist.
- `LLM_WRAPPER.md`: local human-interaction wrapper guide.

## Evidence Subset

- `evidence/signoff_validation.json`: selected design, specifications, measured nominal metrics and 45-corner validation metadata.
- `evidence/pvt_metrics.csv`: one row for each process, voltage and temperature corner.
- `evidence/selected_design.json`: selected CTLE sizing values.
- `evidence/signoff_summary.txt`: short human-readable validation summary.

The evidence was recovered from preserved raw Ngspice `wrdata` output files. It documents electrical simulation only; no physical-layout signoff is claimed.
