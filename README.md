# instaEquilizer

This branch is a schematic-level research reconstruction of the original 5 Gb/s NRZ equalizer prototype. Follow [the research plan](RESEARCH_MASTER_PLAN.md), [acceptance criteria](ACCEPTANCE_CRITERIA.md), and [progress log](PROGRESS.md) for current evidence and limits. The design target is inspired by PCIe Gen2. No PCIe compliance, yield, silicon measurement, or physical signoff has been established.

The [original README and contributor attribution](https://github.com/Lakshya-t/instaEquilizer/blob/d95bd38cb1d4155a8b84fb13e8ac6dea59bcc362/README.md), submission PDF, demo, and evidence remain historical records. The archived 45-corner summaries lack the original simulator decks, logs, outputs, and model identity needed to validate their electrical claims.

## Original team

- Nachiket Choudhary
- Lakshya Tambi
- BITS Pilani, K. K. Birla Goa Campus

## Research entry points

The reconstruction uses an isolated Python package under `research/instaequilizer`. The original prototype and its educational model remain available under `source/` for historical audit.

- [Toolchain and pinned setup](research/installation.md)
- [Historical evidence audit](research/audit/README.md)
- [Differential RC simulation protocol](research/rc-protocol.md)
- [Attribution and licensing](THIRD_PARTY_NOTICES.md)

- [Live schematic demo](research/demonstration.md)
- [Archived raw Ngspice evidence](research/evidence/README.md)
- [Bridge CTLE derivation](research/theory.md)
- [Literature and reference reproduction](research/literature.md)

## Measured checkpoint

The authenticated 1.8 V bridge design passed the nominal DC and 2.5 GHz tone checks. At nominal it drew 3.93 mW including bias and produced 3.65 dB of peaking near 1.74 GHz. A separate 45-corner OP/AC screen recorded five physical failures at 125 °C due to insufficient current-sink compliance. The fresh legacy reproduction showed that the selected 1.2 V design's ideal sink forces a tail voltage below ground. See [PROGRESS.md](PROGRESS.md) for the exact experiment scope and run IDs.

Increasing the input common mode to 1.30 V cleared the OP compliance guard at all 45 corners. The minimum measured sink reserve was 92.97 mV. The revised nominal receiver experiment also tested two terminated passive profiles. The CTLE widened the modeled vertical opening on the higher-loss channel and reduced it on the lower-loss channel before DFE. [Corner results](research/bias-grid-results.md) · [Receiver evidence](research/evidence/README.md)

- [Automated verification map](research/verification.md)
- [Five-method optimization pilot](research/bias-pilot-results.md)
- [Device variation probes](research/statistical-results.md)
- [Interim technical report](research/report.md)
