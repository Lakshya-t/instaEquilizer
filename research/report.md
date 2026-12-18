# SKY130A continuous-time linear equalizer reconstruction

The reconstruction investigates automated sizing of a continuous-time linear equalizer (CTLE) for 5 Gb/s NRZ. A canonical source-bridge circuit with finite-compliance mirror bias achieved valid nominal operation. The first bridge failed a 50 mV current-sink guard at five hot corners. Raising its input common mode from 1.20 V to 1.30 V moved the minimum DC sink reserve from 13.90 mV to 92.97 mV across the same 45-point OP/AC grid. The revised receiver experiments show a channel-dependent eye change. The optimization results remain limited to the declared integration pilots. [Progress and gate status](../PROGRESS.md)

## Historical reference and authenticity

The original recovered summaries satisfy the archived numerical predicate at all 45 listed corners. The original decks, logs, model identity and 180 raw files were unavailable. A separate reproduction with official SKY130A forced the historical design's ideal tail node to −0.927 V. Its current sink delivered 3.16 mW. At the requested 1.2 V supply, the balanced load and source resistors would require 1.523 V before accounting for transistor VDS. The forensic fixtures also reproduced false-pass paths in HD3, noise, corner ranking and target parsing. [Historical audit](audit/README.md) · [Independent replay](independent-review.md)

The simulator is pinned Ngspice 44.2 and the PDK is a verified FOSSi Ciel SKY130A release. The lock covers all 319 pre-read model files and the selected per-corner include closure. Each run records an exact deck, source identity, tool hash, PDK identity, raw outputs and simulator logs. Fresh calculations check selected quantities directly from those outputs. [Installation](installation.md) · [Model provenance](pdk-provenance.md) · [Evidence archive](evidence/README.md)

## Circuit and measurement

Two NMOS banks share a differential R–C source bridge. A resistor-fed diode-connected reference and two physical sink banks provide bias. The direct-drive bench fixes 250 fF to ground per drain and applies a calibrated differential excitation. In the odd-mode half-circuit the source bridge admittance is twice its branch admittance. With $Y_s=2/R_s+2sC_s+g_{ds,\mathrm{sink}}$ and $Y_d=1/R_d+sC_L$, the finite-conductance small-signal gain is

```math
A_v(s) =
\frac{-g_m Y_s}
{(Y_d+g_{ds})Y_s+(g_m+g_{mb}+g_{ds})Y_d}.
```

The model predicts an intended high-frequency boost. Extracted operating-point conductances, body effect, load capacitance and transistor charge determine the measured poles and peak. The derivation compares these approximations with the actual differential response. [Theory and scope](theory.md)

| Direct-drive condition | DC or tone reserve | HD3, finer resolution | Integrated input noise |
| --- | ---: | ---: | ---: |
| v1, nominal TT, 1.80 V, 27 °C | 118.28 mV under tone | −55.091 dBc | 0.30067 mVrms |
| v2, nominal TT, 1.80 V, 27 °C | 201.08 mV under tone | −55.518 dBc | 0.30679 mVrms |
| v2, FS, 1.89 V, 125 °C | 73.86 mV under tone | −58.208 dBc | 0.33903 mVrms |

HD3 uses 2.5 GHz and a 100 mV peak differential input at two time resolutions. Noise is input-referred and integrated from 100 kHz to 2.5 GHz. The revised OP power ranged from 3.267 to 4.883 mW across the grid, with bias included. [Measurement protocol](measurement-protocol.md) · [Grid results](bias-grid-results.md) · [Hot-corner replay](bias-stress-results.md)

![Smaller sink reserve across both measured 45-corner grids](evidence/bias-grid-sink-reserve.png)

## Linked receiver and optimization

Two passive matched channel models have 1.647 and 6.020 dB insertion losses at Nyquist. Authenticated pulse and short mixed-NRZ captures validate a linear pulse model for subsequent held-out blocks. The recursive one-tap behavioral DFE takes feedback from its previous decision. The DFE tap and sampling phase are calibrated before held-out evaluation. For the revised design, the CTLE reduced the low-loss channel's vertical opening from roughly 190 to 170 mV and increased the high-loss opening from roughly 115 to 144 mV. The fitted DFE measured approximately 182 and 146 mV respectively. Every evaluated block observed zero errors among 4,032 scored symbols at its locked phase. The sample length leaves low-BER ranking unresolved. [Receiver protocol](receiver-protocol.md) · [V2 evidence](evidence/README.md)

The conventional pilot evaluated five proposal methods with seed 4101, the same canonical evaluator, TT nominal and the hot FS corner. The analytical reference incurred four search analyses and measured 4.372338 mW worst-case power. The four stochastic methods incurred 24 search analyses each. Their selected worst-case powers ranged from 4.073815 to 4.130690 mW. The fresh validation of each selection repeated both corners. The ledgers retain all infeasible candidates and distinguish measured evaluations from version probes and cache events. [Pilot measurements and replay](bias-pilot-results.md)

The trained PPO arm used 16 additional training analyses and the same 24 search and four validation analyses as the untrained control. Both arms passed fresh validation. Their worst-corner powers were 4.068727 and 4.109039 mW. The audit replayed policy checkpoints and all 72 electrical analyses. At 24 cumulative analyses including training, the measured powers were 4.254069 mW for PPO and 4.109039 mW for the untrained control. The result has one seed. [PPO pilot and replay](ppo-pilot-results.md)

## Variation and release boundary

The deterministic TT control reproduced equal currents. At the original 4 µm paired test geometry, the local-mismatch section produced reproducible seed-dependent differences. The global-process section lacks a model bin at the tested 4 µm by 0.5 µm geometry. A separately registered 5 µm by 0.5 µm probe verified the global section's seed behavior after a complete repeat. Full CTLE statistical variation and yield remain open. [Statistical measurements](statistical-results.md)

The design remains schematic-level with ideal passives, input bias fixtures and a behavioral DFE. Complete multi-seed optimizer comparison, clean-machine replication, remaining electrical checks, physical implementation and contributor authorization govern release eligibility. The literature matrix documents access limits and avoids a novelty claim. [Verification](verification.md) · [Literature](literature.md) · [Rights status](../THIRD_PARTY_NOTICES.md)
