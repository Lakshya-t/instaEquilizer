# SKY130A model provenance

The research model comes from FOSSi Foundation’s Ciel release `sky130-ff08c23db8359afce3f134c454e7930586d0641c`. The release was published on 2025-09-26. GitHub’s release API publishes the SHA-256 digests below. Both archives already in the Cloud checkout matched the published digests. A second download from the release URLs also matched both digests. [Ciel release](https://github.com/fossi-foundation/ciel-releases/releases/tag/sky130-ff08c23db8359afce3f134c454e7930586d0641c) · [GitHub release metadata](https://api.github.com/repos/fossi-foundation/ciel-releases/releases/250215181)

| Official release asset | Bytes | SHA-256 |
| --- | ---: | --- |
| `common.tar.zst` | 6,596,884 | `7f7e8dcbb7b98ab15a5f9ed0acd3bd3f933f1925171724a9af25b18a1cd6f457` |
| `sky130_fd_pr.tar.zst` | 14,233,105 | `a6bdab2e6ff8f8eeb818898b2b4841d9d53fa3dfef6dd2548380ae32f344eb4f` |

The archived `sky130A/.config/nodeinfo.json` identifies open_pdks `1.0.547` at `ff08c23db8359afce3f134c454e7930586d0641c`. Open PDKs publishes that version and pins the same primitive library revision as the archived metadata, `1232782c1b9fab3aacda74d67ce7c92bf7da8105`, which is present in the SkyWater primitive repository. Independently extracted archives matched all 856 files in the installed `libs.tech/ngspice` and `libs.ref/sky130_fd_pr/spice` directories and the installed node metadata. [Open PDKs build revision](https://github.com/fossi-foundation/open-pdks/commit/ff08c23db8359afce3f134c454e7930586d0641c) · [Open PDKs version](https://github.com/fossi-foundation/open-pdks/blob/ff08c23db8359afce3f134c454e7930586d0641c/VERSION) · [Open PDKs SKY130 revision template](https://github.com/fossi-foundation/open-pdks/blob/ff08c23db8359afce3f134c454e7930586d0641c/sky130/sky130.json) · [SkyWater primitive revision](https://github.com/google/skywater-pdk-libs-sky130_fd_pr/commit/1232782c1b9fab3aacda74d67ce7c92bf7da8105)

The provenance anchor is the upstream HTTPS release and its published digests. GitHub reports that this release is mutable. The repository keeps the observed digests so a later replacement fails verification. The primitive models and Open PDKs declare Apache-2.0. Install the upstream archives locally using the pinned setup. [Installation](installation.md) · [Primitive license](https://github.com/google/skywater-pdk-libs-sky130_fd_pr/blob/1232782c1b9fab3aacda74d67ce7c92bf7da8105/LICENSE) · [Open PDKs license](https://github.com/fossi-foundation/open-pdks/blob/ff08c23db8359afce3f134c454e7930586d0641c/LICENSE)

## Model verification

`verify(pdk_root, corner)` accepts the installed `sky130A` path and returns the model identity and absolute Ngspice `.lib` entry point. It checks the node metadata and each recursive model include against the committed release lock. A missing file, unexpected file, hash mismatch, unsupported corner or symlink inside the resolved PDK tree causes verification to fail. The lock accepts the five deterministic process corners `tt`, `ss`, `ff`, `sf`, and `fs`. Each activates 170 files, including the `.lib` entry point, and selects the typical resistor and capacitor models. [Model lock](pdk-lock.json)

Ngspice 44.2 pre-reads `.include` files under other `.lib` sections while loading the main library. An independent `strace -f -e trace=openat` of a TT 1.8 V NMOS operating point observed 319 distinct successful opens inside the PDK tree. The observed relative path set exactly matched the full locked library, including every file in the 170-file TT closure. The identity records `files` and `closure_sha256` for the selected corner and `library_files` and `library_sha256` for all 319 files.

After setup, run the following from the repository root. The same command produced identical identities for the Cloud install and a clean extraction of the independently downloaded assets.

```sh
python3 - "$SKY130_PDK_ROOT" <<'PY'
import sys
from pathlib import Path
from research.instaequilizer.pdk import verify

for corner in ('tt', 'ss', 'ff', 'sf', 'fs'):
    identity, entrypoint = verify(Path(sys.argv[1]), corner)
    print(corner, len(identity['files']), identity['closure_sha256'])
    assert len(identity['library_files']) == 319
PY
```

## Statistical model sections for G7

The official library also ships mismatch and process-statistical sections. The source inspection below establishes which switches and model files those sections use. Paired-device probes verified local mismatch at 4 µm width and global-process seed behavior at 5 µm width. Full CTLE statistical coverage remains open. [Results](statistical-results.md) [Pinned SkyWater library entry point](https://github.com/google/skywater-pdk-libs-sky130_fd_pr/blob/1232782c1b9fab3aacda74d67ce7c92bf7da8105/models/sky130.lib.spice)

| Section | `mc_mm_switch` | `mc_pr_switch` | Source behavior |
| --- | ---: | ---: | --- |
| `tt`, `ss`, `ff`, `sf`, `fs` | 0 | 0 | Uses the selected deterministic MOS corner and typical passives. |
| `tt_mm`, `ss_mm`, `ff_mm`, `sf_mm`, `fs_mm` | 1 | 0 | Reuses the corresponding process-corner includes with device mismatch enabled. The 1.8 V NMOS model applies `AGAUSS` terms to parameters including threshold and oxide thickness, with scaling that depends on model geometry and multiplicity. |
| `mc` | 0 | 1 | Brings in `parameters/critical.spice` and `parameters/montecarlo.spice`. Critical parameters include `AGAUSS` process terms, and the derived parameters and device models use those parameters across devices. |

The G7 protocol needs separate validation of seed reproducibility, between-seed spread, and behavior of matched instances for each statistical section used. The selected device and passive geometries determine which model terms apply. A combined process-and-mismatch study needs a documented supported configuration because the reviewed sections activate one switch at a time. Adding a statistical corner to the research API also requires pinning its selected closure and validating the corresponding Ngspice run. [Global parameter definitions](https://github.com/google/skywater-pdk-libs-sky130_fd_pr/blob/1232782c1b9fab3aacda74d67ce7c92bf7da8105/models/parameters/critical.spice) · [1.8 V NMOS model](https://github.com/google/skywater-pdk-libs-sky130_fd_pr/blob/1232782c1b9fab3aacda74d67ce7c92bf7da8105/cells/nfet_01v8/sky130_fd_pr__nfet_01v8.pm3.spice)
