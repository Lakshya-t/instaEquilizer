# Reproduce the research environment

Use the files already installed in the existing Cloud checkout for this task.

```sh
export NGSPICE_EXE="$PWD/.venv/usr/bin/ngspice"
export SKY130_PDK_ROOT="$PWD/.ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A"
"$NGSPICE_EXE" -n -v
python3 -VV
```

For a fresh x86-64 Linux checkout, the binary path below targets Debian 13 (trixie), requires glibc ≥2.38 and was chosen to match the observed Ngspice release. Install the distribution's Python 3.12 where available, or use the existing Cloud Python 3.12.14. The RC/runner tests use the Python standard library. Python 3.11 is the API minimum for those tests. Other experiments may have additional dependencies listed with their protocol. Debian 13's default Python 3.13 is a separate reproduction environment for the standard-library checks.

```sh
sudo apt-get install ca-certificates curl git python3 zstd \
  libfontconfig1 libgcc-s1 libgomp1 libreadline8t64 libstdc++6 libtinfo6 \
  libx11-6 libxaw7 libxft2 libxt6t64
scripts/fetch-research-tools.sh results/pinned-tools --with-pdk
export NGSPICE_EXE="$PWD/results/pinned-tools/ngspice/usr/bin/ngspice"
export SKY130_PDK_ROOT="$PWD/results/pinned-tools/sky130A"
NGSPICE_EXE="$NGSPICE_EXE" python3 -m unittest discover -s tests -p test_spice.py -v
python3 -m research.instaequilizer.rc --ngspice "$NGSPICE_EXE" --output results/research
```

For measurements and benchmarks that use NumPy or SciPy, create a CPython 3.12 environment and verify the pinned x86-64 Linux wheels.

```sh
python3.12 -m venv results/research-python
results/research-python/bin/python -m pip install --only-binary=:all: --require-hashes \
  -r research/requirements-linux-cp312.lock
```

The script verifies the Debian package and executable SHA-256, then the two release archive SHA-256 values before unpacking. Authenticated model runs additionally verify the selected library and recursive includes against the committed official release lock. The extraction includes supporting files shipped in the two official archives. This is a schematic simulation environment. System-library versions depend on the chosen Debian snapshot; preserve the simulator manifest and host package versions for bit-level reproduction.

The Ngspice Debian package includes its copyright and licensing details under `ngspice/usr/share/doc/ngspice/`. Model files remain local and retain upstream licensing.
