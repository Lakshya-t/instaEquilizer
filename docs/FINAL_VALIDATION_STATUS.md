# Final Validation Status

## Released Evidence

The final evidence included in this repository is the selected-design electrical validation recovered from preserved Ngspice outputs. It is stored under `docs/evidence/` and reports **45/45 passing PVT corners** across:

- Process: TT, SS, FF, SF and FS
- Supply: 1.14 V, 1.20 V and 1.26 V
- Temperature: 0 C, 27 C and 125 C

At the nominal TT, 1.20 V, 27 C point, the selected design measured 4.991 dB peaking at 2.164 GHz, -77.03 dB HD3, 0.279 mVrms input-referred noise, a 0.750 UI by 642.9 mV equalized eye, and 4.10 mW power.

## Evidence Files

- `evidence/signoff_validation.json`: selected design, targets and nominal metrics.
- `evidence/pvt_metrics.csv`: one measured row per PVT corner.
- `evidence/selected_design.json`: the chosen CTLE parameter values.
- `evidence/signoff_summary.txt`: concise human-readable summary.

## Scope Boundary

These are electrical simulation results. The reported area is a pre-layout device/passive proxy. The design does not claim extracted layout area, DRC, LVS, PEX or transistor-level DFE circuitry.

## Re-running the Flow

The code writes a new `results/` tree for every fresh optimization; these simulator work products are intentionally excluded from version control. Use `REPRODUCIBILITY.md` for installation and run commands. Do not mix a newly generated run with the preserved evidence above when reporting results.
