# Research references and reproduction register

## Status and citation policy
Starting bibliography checked against publisher/author records and abstracts in the ChatGPT handoff. Full-paper technical reproduction, exact equations/figures, authorship metadata and licenses are NOT yet verified for every item. Codex must obtain legitimate access, read full papers where possible, record page/equation/figure numbers and cite only what was actually read. Do not use an abstract as proof of a detailed methodology. Do not invent authors, DOI, measured numbers or claims. Papers from different nodes or BiCMOS cannot prove SKY130 performance. Maintain `research/references.bib`, a literature matrix and reproduction notes; no copying copyrighted PDFs into Git. Add recent work and primary sources after systematic search (target 25–35 relevant references only if justified). Keep inaccessible papers as metadata-only with limitations.

## Analog sizing and optimization (verified starting records)

| ID | Reference and stable link | Why relevant / concrete work |
|---|---|---|
| R01 | Settaluri, Haj-Ali, Huang, Hakhamaneshi, Nikolic, *AutoCkt: Deep Reinforcement Learning of Analog Circuit Designs*, DATE 2020. [IEEE 9116200](https://ieeexplore.ieee.org/abstract/document/9116200), [arXiv:2001.01808](https://arxiv.org/abs/2001.01808), [author code](https://github.com/ksettaluri6/AutoCkt) | Specification-conditioned sizing and deployment. Reproduce a small supported benchmark or explicitly document adaptation and tool barriers. Record training vs deployment budgets and unseen specs. Verify code license before reuse. |
| R02 | Settaluri et al., *Automated Design of Analog Circuits Using Reinforcement Learning*, IEEE TCAD 41(9), 2022 (online 2021). [IEEE 9576505](https://ieeexplore.ieee.org/abstract/document/9576505), [Berkeley lab](https://slice.eecs.berkeley.edu/papers/automated-design-of-analog-circuits-using-reinforcement-learning/) | Extended AutoCkt, complex analog circuits/bias and layout-sensitive evaluation. Study generalization, evaluation budgets, parasitic sensitivity, feasibility. |
| R03 | *An Efficient Bayesian Optimization Approach for Automated Optimization of Analog Circuits*, IEEE TCSI, online 2017. [DOI 10.1109/TCSI.2017.2768826](https://doi.org/10.1109/TCSI.2017.2768826), [IEEE 8116661](https://ieeexplore.ieee.org/document/8116661) | Weighted expected-improvement approach; implement defensible Bayesian baseline, same constraints and budget. |
| R04 | *Local Bayesian Optimization For Analog Circuit Sizing*, DAC 2021. [DOI 10.1109/DAC18074.2021.9586172](https://doi.org/10.1109/DAC18074.2021.9586172) | Local BO sizing; compare sample efficiency and scaling. Distinguish exact implementation vs standard BO baseline. |
| R05 | *LoCoMOBO: A Local Constrained Multiobjective Bayesian Optimization for Analog Circuit Sizing*, IEEE 2021 online. [IEEE 9580454](https://ieeexplore.ieee.org/document/9580454) | Constrained tradeoff/Pareto search; use to justify objectives rather than arbitrary reward weights. |
| R06 | Cao et al., *RoSE-Opt: Robust and Efficient Analog Circuit Parameter Optimization With Knowledge-Infused Reinforcement Learning*, 2024. [IEEE 10614385](https://ieeexplore.ieee.org/document/10614385), [arXiv:2407.19150](https://arxiv.org/abs/2407.19150) | Knowledge-informed exploration, robustness and BO/RL methodology; map overlaps with proposed contribution, do not claim physics-aware optimization unprecedented. |
| R07 | *RSizing: Robust Bayesian Optimization for Analog Circuit Sizing Under Process Variations*, 2025. [IEEE 11240990](https://ieeexplore.ieee.org/document/11240990) | Variation-aware baseline and robustness objective; verify venue/algorithm details before adapting. |
| R08 | Schulman et al., *Proximal Policy Optimization Algorithms*, 2017. [arXiv:1707.06347](https://arxiv.org/abs/1707.06347) | Verify PPO clipped objective, advantages, update schedule and policy evaluation. Add source for GAE and squashed Gaussian log density after verification. |
| R09 | Storn & Price, *Differential Evolution – A Simple and Efficient Heuristic for Global Optimization over Continuous Spaces*, 1997. [DOI 10.1023/A:1008202821328](https://doi.org/10.1023/A:1008202821328) | Conventional black-box baseline; verify bibliographic record and use pinned implementation. |

## Implemented receiver architectures and circuit theory

| ID | Reference and stable link | Relevance / action |
|---|---|---|
| R10 | *Five to 25 Gb/s continuous time linear equaliser with transversal architecture*, Electronics Letters, 2017. [DOI 10.1049/el.2017.3120](https://doi.org/10.1049/el.2017.3120) | Reported 28 nm CMOS measured equalization for roughly 20 dB-loss channels over 5–25 Gb/s; examine actual architecture and measurement setup. Not a source-degeneration topology proof. |
| R11 | *10 Gbit/s serial link receiver with speculative decision feedback equaliser using mixed-signal adaption in 65 nm CMOS technology*, Electronics Letters, 2015. [DOI 10.1049/el.2015.1318](https://doi.org/10.1049/el.2015.1318) | Offset-calibrated CTLE, adaptive one-tap speculative DFE and clock/data recovery. Read timing, adaptation, BER methodology; reported 24.85 dB channel compensation and BER claim need exact full-paper context. |
| R12 | *A 36 Gb/s wireline receiver with adaptive CTLE and 1-tap speculative DFE in 0.13 µm BiCMOS technology*, IEICE Electronics Express, 2020. [Publisher article](https://www.jstage.jst.go.jp/article/elex/17/5/17_17.20200009/_article/-char/en) | Adaptive CTLE and half-rate speculative DFE, reported fabricated receiver. Study measurement, backplane and DFE timing; 130 nm BiCMOS not equivalent to SKY130 CMOS. |
| R13 | *Receiver Analog Front-End Cascading Transimpedance Amplifier and Continuous-Time Linear Equalizer for Signals of 5 to 30 Gb/s*, Electronics 11(10), 1546, 2022. [Publisher article](https://www.mdpi.com/2079-9292/11/10/1546) | 180 nm AFE design; use for theory and design tradeoffs. Confirm simulation vs silicon before classifying results. |
| R14 | Proesel and Dickson, *A 20-Gb/s, 0.66-pJ/bit serial receiver with 2-stage continuous-time linear equalizer and 1-tap decision feedback equalizer in 45 nm SOI CMOS* (cited by R10). | Literature lead, not yet independently verified metadata. Locate original publication and check measured power scope, channel and DFE architecture. |

## Official tools, models and standards
- [SkyWater SKY130 documentation: simulation](https://skywater-pdk.readthedocs.io/en/main/sim.html); [file/tool support](https://skywater-pdk.readthedocs.io/en/main/contents/file_types.html). Confirm open PDK limitations and actual model build. Pin upstream commit + open_pdks/Ciel revision, recursive model hashes. This is not proof of production foundry signoff.
- [Ngspice official site](https://ngspice.sourceforge.io/) and [documentation](https://ngspice.sourceforge.io/docs.html): consult exact version manual for `.op`, `.ac`, `.tran`, `.noise`, wrdata, model options, convergence and current sign conventions. Record sections and version. Verify version-specific support rather than guessing.
- [open_pdks](https://github.com/RTimothyEdwards/open_pdks), [Ciel](https://github.com/fossi-foundation/ciel): verify official repository, supported versions, installation and licensing at execution time. Do not blindly fetch unverified third-party packages.
- [MIT license text](https://opensource.org/license/mit): apply only to original code after confirming contributor rights. Third-party notices separate.
- Find official PCI-SIG sources for PCIe 2.0 rate/encoding/electrical specifications if available legally. Distinguish 5 GT/s NRZ signaling from payload throughput; do not claim protocol/electrical compliance. Find original Touchstone specification and licensed channel datasets; check passivity, causality, termination and references.

## Literature extraction template (one entry per paper)
```
Reference ID / verified title / authors / venue / year / DOI / URL:
Full-text access status and date, pages actually read:
Technology, supply, circuit topology and device/passive model:
Channel, data rate, termination, loss at Nyquist, testbench, excitation:
Equation / figure / page and interpretation:
Reported simulation / post-layout / silicon measurement (separate):
Power scope, area, gain, noise, distortion, eye / BER and sample count:
Optimizer/baseline, parameter space, constraints, training cost, seeds, budget:
What is applicable to SKY130 / what is not:
Code or data license / provenance:
Planned reproduction / actual commands, config, artifact IDs / outcome:
Overlap with our hypothesis / unresolved gap:
```

## Reproduction priorities
1. R10–R13: derive physically valid CTLE/DFE and measurement planes, not copy device sizes between nodes. Find source-degenerated CTLE paper with clear circuit and analytical response; verify bias/degeneration and compare a hand-derived model with Ngspice.
2. R01–R02: one small analog benchmark, compare trained and untrained policies and standard baselines; account for offline training.
3. R03–R07, R09: identical evaluator and constraints for Bayesian, DE, random/LHS, analytical; compare nominal vs robust and multi-fidelity.
4. R08 and GAE original: independent PPO algorithm tests and known environment before circuit claims.
5. Receiver/channel validation: reproduce known transfer, pulse and DFE examples and one measured/public channel response if available; do not claim reproduced silicon unless actually measured.
6. Search recent literature before novelty claim, record search terms/date, inclusion/exclusion, citation map. Include negative findings; report honest limits if research gap closes.
