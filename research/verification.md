# Verification map

These checks exercise the stated failure modes or known answers. Inspection of archived runs is separate from executing a fresh candidate. The [independent evidence review](independent-review.md) gives the replay commands and audit boundaries. The [acceptance criteria](../ACCEPTANCE_CRITERIA.md) define release status.

| Criterion | Current evidence |
| --- | --- |
| T01, T11 | Missing executable, failed exit, timeout, misleading successful exit and stale sibling output. Fresh manifests preserve outputs and execution status. [Runner tests](../tests/test_spice.py) |
| T02 | Absent, modified, symlinked and educational model inputs fail authentication. Selected official corner and statistical closure locks have separate checks. [PDK tests](../tests/test_research_pdk.py) |
| T03–T05 | Absent and truncated files, swapped or wrong vectors, duplicate or unordered axes, invalid units and nonfinite payloads. Fixture captures with resealed wrong decks or numerical evidence fail. [Runner](../tests/test_spice.py) · [Metrics](../tests/test_metrics.py) · [Adapter](../tests/test_ctle_adapter.py) |
| T06 | Real differential Ngspice reference reproduced magnitude, phase, 401-point sweep coverage and analytical cutoff. [RC protocol](rc-protocol.md) |
| T07–T08 | Known third-harmonic amplitudes, fit windows, insufficient coverage and irregular sampling tested explicitly. [HD3 tests](../tests/test_metrics.py) |
| T09–T10 | Real resistor thermal-noise reference and independent known PSD integration pass. Corrupt, negative and out-of-band spectra fail. [Noise protocol](measurement-protocol.md) |
| T12–T13 | Missing, duplicated and extra corners, altered reports, payloads, manifests and wrong circuit lineage rejected. Exact 45-triple OP/AC audit completed. [Grid tests](../tests/test_bias_grid.py) · [Evidence replay](../tests/audit/test_grid_replay.py) |
| T14 | Impossible limits, missing metrics, nonfinite data, insufficient electrical headroom and partial scope fail to produce a release pass. [Evaluator tests](../tests/test_evaluator.py) |
| T15 | Zero bridge capacitance removes the analytical degeneration zero. [Derivation](theory.md) · [CTLE tests](../tests/test_ctle.py) |
| T16 | Synthetic open/closed and polarity/time-reference eyes, inadequate data and startup discard checks. [Receiver tests](../tests/test_receiver.py) |
| T17 | Known correction recurrence demonstrates propagation from an erroneous prior decision. [Receiver tests](../tests/test_receiver.py) |
| T18–T21 | Reject incomplete and physically invalid candidates, verify attempt and cache accounting, ignore the legacy DFE parameter in AC design identity and validate JSON specs. [Evaluator tests](../tests/test_evaluator.py) |
| T22 | Concurrent output requests use distinct run directories. Wrong parent manifests, out-of-scope results and altered deck evidence fail closed. [Evidence](../tests/test_evidence.py) · [Adapter](../tests/test_ctle_adapter.py) · [Link](../tests/test_link.py) |
| T23 | Fresh clean checkout nominal and adverse Ngspice runs produce a ZIP and a report with independently matched raw plot data. [Live demonstration](demonstration.md) |
| T24 | Legacy operating-point analysis completed with a negative tail and ideal sink power delivery. Revised checks require circuit guard values even after successful simulator execution. [Independent review](independent-review.md) |
| T25 | Missing PDK and historical, synthetic or unverified evidence cannot supply live plot data or a valid result. [Demo tests](../tests/test_demo.py) |

Collect the tests with `OPENBLAS_NUM_THREADS=1 NGSPICE_EXE=.venv/usr/bin/ngspice .venv/bin/python -m unittest discover -s tests -v`. Run the separate archive-integrity suite with `.venv/bin/python -m unittest research.audit.test_evidence_review -v`. These results establish the listed checks within their declared scope.
