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
