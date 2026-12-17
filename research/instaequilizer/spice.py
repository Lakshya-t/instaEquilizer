"""Isolate an Ngspice analysis and retain its unmodified execution evidence."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

REPO = Path(__file__).resolve().parents[2]
EVIDENCE_SCHEMA = 1
FILES = {"deck.cir", "stdout.txt", "stderr.txt", "raw.tsv", "metrics.json"}
REQUIRED = {"deck.cir", "stdout.txt", "stderr.txt", "metrics.json"}
FATAL = re.compile(
    r"^\s*(?:fatal\b|error\b|panic\b)|timestep too small|simulation interrupted|"
    r"analysis\s+(?:aborted|failed)|(?:gmin|source) stepping failed|"
    r"doAnalyses:|failed to converge|singular matrix",
    re.IGNORECASE | re.MULTILINE,
)


class EvidenceError(ValueError):
    """Execution or data evidence did not satisfy the declared contract."""


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path: Path, value: object) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def _git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(REPO), *args], timeout=15)


def source_identity() -> dict:
    """Record the committed tree and the tracked and untracked present changes."""
    diff = _git("diff", "--binary", "HEAD")
    untracked = _git("ls-files", "--others", "--exclude-standard", "-z")
    return {
        "commit": _git("rev-parse", "HEAD").decode().strip(),
        "tracked_diff_sha256": hashlib.sha256(diff).hexdigest() if diff else None,
        "untracked_sha256": {
            os.fsdecode(name): sha256(REPO / os.fsdecode(name))
            for name in untracked.split(b"\0") if name
        },
    }


def resolve_executable(executable: str) -> Path:
    if os.sep in executable:
        return Path(executable).resolve()
    return Path(shutil.which(executable) or executable).resolve()


def _capture(args: list[str], run: Path, env: dict, timeout: float,
             metadata: dict, launched_key: str) -> subprocess.CompletedProcess:
    with subprocess.Popen(args, cwd=run, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
        metadata[launched_key] = True
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
            raise
    return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)


def execute(
    root: Path, name: str, deck: str, executable: str, inputs: dict, timeout: float = 60, *,
    expected_tool_sha256: str | None = None,
) -> tuple[Path, dict]:
    """Return the isolated directory and metadata even when analysis fails.

    Finalize exactly once with seal() after measuring or rejecting the raw data.
    """
    if not re.fullmatch(r"[a-z0-9_-]+", name):
        raise ValueError("invalid analysis name")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and positive")
    source = source_identity()
    run_id = f"{name}-{uuid4().hex}"
    run = root.resolve() / run_id
    run.mkdir(parents=True)
    (run / "deck.cir").write_text(deck, encoding="utf-8")
    exe = resolve_executable(executable)
    args = [str(exe), "-n", "-b", "deck.cir"]
    env = {**os.environ, "LC_ALL": "C", "OMP_NUM_THREADS": "1"}
    metadata = {
        "schema": EVIDENCE_SCHEMA,
        "run_id": run_id,
        "analysis": name,
        "started_utc": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "args": args,
        "tool_sha256": None,
        "version": None,
        "version_stderr": None,
        "version_exit_code": None,
        "timeout_seconds": timeout,
        "controlled_environment": {"LC_ALL": "C", "OMP_NUM_THREADS": "1"},
        "inputs": inputs,
        "exit_code": None,
        "execution_status": "failed",
        "failure_reason": None,
        "analysis_subprocess_attempted": False,
        "analysis_subprocess_started": False,
        "version_subprocess_started": False,
    }
    stdout, stderr = b"", b""
    start = time.monotonic()
    try:
        metadata["tool_sha256"] = sha256(exe)
        if expected_tool_sha256 is not None and metadata["tool_sha256"] != expected_tool_sha256:
            raise EvidenceError("Ngspice executable SHA-256 differs from the declared pin")
        version = _capture(
            [str(exe), "-n", "-v"], run, env, timeout, metadata, "version_subprocess_started",
        )
        metadata["version_exit_code"] = version.returncode
        metadata["version"] = version.stdout.decode(errors="replace")
        metadata["version_stderr"] = version.stderr.decode(errors="replace")
        if version.returncode or not re.search(r"\bngspice-\d", metadata["version"]):
            raise EvidenceError("Ngspice version probe failed")
        if expected_tool_sha256 is not None and sha256(exe) != expected_tool_sha256:
            raise EvidenceError("Ngspice executable changed during the version probe")
        metadata["analysis_subprocess_attempted"] = True
        result = _capture(args, run, env, timeout, metadata, "analysis_subprocess_started")
        stdout, stderr = result.stdout, result.stderr
        metadata["exit_code"] = result.returncode
        if result.returncode:
            raise EvidenceError(f"Ngspice exited with code {result.returncode}")
        error = FATAL.search((stdout + b"\n" + stderr).decode(errors="replace"))
        if error:
            raise EvidenceError(f"Ngspice diagnostic: {error.group().strip()}")
        metadata["execution_status"] = "completed"
    except subprocess.TimeoutExpired as error:
        stdout, stderr = error.stdout or b"", error.stderr or b""
        metadata["failure_reason"] = "Ngspice timeout"
    except (OSError, EvidenceError) as error:
        metadata["failure_reason"] = str(error)
    (run / "stdout.txt").write_bytes(stdout)
    (run / "stderr.txt").write_bytes(stderr)
    metadata["elapsed_seconds"] = time.monotonic() - start
    return run, metadata


def seal(run: Path, metadata: dict, metrics: dict) -> dict:
    """Bind the declared deck, outputs and metrics to a single run manifest."""
    write_json(run / "metrics.json", metrics)
    present = {p.name for p in run.iterdir()}
    if not REQUIRED <= present <= FILES:
        raise EvidenceError(f"unexpected evidence files: {sorted(present ^ REQUIRED)}")
    manifest = {**metadata, "sha256": {name: sha256(run / name) for name in sorted(present)}}
    temporary = run / ".manifest.tmp"
    write_json(temporary, manifest)
    temporary.rename(run / "manifest.json")
    return manifest


def verify_evidence(run: Path) -> dict:
    """Check archived file integrity. A manifest must be trusted externally."""
    manifest = json.loads((run / "manifest.json").read_text())
    present = {p.name for p in run.iterdir()} - {"manifest.json"}
    if (not isinstance(manifest, dict) or manifest.get("schema") != EVIDENCE_SCHEMA
            or manifest.get("run_id") != run.name):
        raise EvidenceError("run identity or schema mismatch")
    hashes = manifest.get("sha256")
    if not isinstance(hashes, dict) or set(hashes) != present or not REQUIRED <= present <= FILES:
        raise EvidenceError("unexpected or incomplete evidence inventory")
    for name, expected in hashes.items():
        path = run / name
        if path.is_symlink() or not path.is_file() or sha256(path) != expected:
            raise EvidenceError(f"invalid evidence hash or file: {name}")
    return manifest


def read_wrdata(path: Path, columns: tuple[str, ...]) -> list[tuple[float, ...]]:
    """Read one explicitly declared wrdata output. Never repair malformed rows."""
    rows = []
    try:
        with path.open(encoding="ascii") as stream:
            if tuple(next(stream, "").split()) != columns:
                raise EvidenceError("unexpected wrdata header or column order")
            for line_number, line in enumerate(stream, 2):
                fields = line.split()
                if len(fields) != len(columns):
                    raise EvidenceError(f"wrong column count at row {line_number}")
                try:
                    row = tuple(map(float, fields))
                except ValueError as error:
                    raise EvidenceError(f"malformed float at row {line_number}") from error
                if not all(map(math.isfinite, row)):
                    raise EvidenceError(f"nonfinite value at row {line_number}")
                if rows and row[0] <= rows[-1][0]:
                    raise EvidenceError(f"nonmonotonic scale at row {line_number}")
                rows.append(row)
    except (OSError, UnicodeError) as error:
        raise EvidenceError(f"unreadable output {path.name}: {error}") from error
    if not rows:
        raise EvidenceError("no data rows")
    return rows


def read_log_sweep(
    path: Path, columns: tuple[str, ...], start: float, end: float, per_decade: int
) -> list[tuple[float, ...]]:
    rows = read_wrdata(path, columns)
    intervals = round(math.log10(end / start) * per_decade)
    if len(rows) != intervals + 1:
        raise EvidenceError(f"expected {intervals + 1} sweep rows, found {len(rows)}")
    for index, (scale, *_) in enumerate(rows):
        expected = start * (end / start) ** (index / intervals)
        if not math.isclose(scale, expected, rel_tol=1e-8):
            raise EvidenceError(f"inadequate or incompatible sweep scale at index {index}")
    return rows
