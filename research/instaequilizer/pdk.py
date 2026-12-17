"""Authenticate the model files selected by a locked Ciel SKY130A corner."""

from __future__ import annotations

import hashlib
import json
import posixpath
import re
from pathlib import Path, PurePosixPath

LOCK_PATH = Path(__file__).resolve().parents[1] / "pdk-lock.json"
DIRECTIVES = re.compile(rb"^[ \t]*\.(include|inc|lib|endl)\b([^\r\n]*)", re.I | re.M)
SECTION_NAME = re.compile(rb"[a-z0-9_]+", re.I)
QUOTED_PATH = re.compile(rb'"([!-~]+)"')
STATISTICAL_SECTIONS = {
    "tt_mm": {
        "file_count": 170,
        "sha256": "981ffe5b30e4d347081e38c8fe83a12c27bdfc75915973080547cd8df84c56d3",
    },
    "mc": {
        "file_count": 123,
        "sha256": "313973b37fd073e4cb2af250a0fc8a8f53f53fb5c3980749855f767c6ea2d9f7",
    },
}


class PdkValidationError(ValueError):
    """The requested model cannot be authenticated against the research lock."""


def _read_file(root: Path, name: str) -> bytes:
    path = root / name
    try:
        if path.resolve(strict=True) != path or not path.is_relative_to(root):
            raise PdkValidationError(f"model path leaves the tree or uses a symlink: {name}")
        if not path.is_file():
            raise PdkValidationError(f"model path is not a regular file: {name}")
        return path.read_bytes()
    except (OSError, RuntimeError) as error:
        raise PdkValidationError(f"cannot read PDK file {name}: {error}") from error


def _includes(content: bytes, path: str, section: str | None, library: bool) -> list[str]:
    """Read only the include and library syntax used by the pinned build."""
    selected = section.encode("ascii") if section is not None else None
    active = None
    seen = set()
    includes = []
    for match in DIRECTIVES.finditer(content):
        directive, arguments = match.group(1).lower(), match.group(2).strip()
        if directive == b"lib":
            name = arguments.lower()
            if not library or active is not None or name in seen or not SECTION_NAME.fullmatch(name):
                raise PdkValidationError(f"unsupported or duplicate .lib in {path}")
            active = name
            seen.add(name)
        elif directive == b"endl":
            if active is None or arguments.lower() != active:
                raise PdkValidationError(f"unmatched .endl in {path}")
            active = None
        elif selected is None or active == selected:
            filename = QUOTED_PATH.fullmatch(arguments)
            if filename is None or b'"' in filename[1]:
                raise PdkValidationError(f"unsupported include path syntax in {path}")
            include = PurePosixPath(filename[1].decode("ascii"))
            resolved = posixpath.normpath(PurePosixPath(path).parent / include)
            if include.is_absolute() or resolved == ".." or resolved.startswith("../"):
                raise PdkValidationError(f"include leaves the model tree in {path}: {include}")
            includes.append(resolved)
    if active is not None or (library and not seen) or (selected is not None and selected not in seen):
        raise PdkValidationError(f"missing or unterminated .lib section {section!r} in {path}")
    return includes


def _model_closure(
    root: Path, entrypoint: str, corner: str | None, expected: dict[str, str] | None = None
) -> dict[str, str]:
    files: dict[str, str] = {}
    active: set[str] = set()

    def visit(path: str) -> None:
        if path in active:
            raise PdkValidationError(f"cyclic model include: {path}")
        if path in files:
            return
        if expected is not None and path not in expected:
            raise PdkValidationError(f"model file is absent from the release lock: {path}")
        content = _read_file(root, path)
        digest = hashlib.sha256(content).hexdigest()
        if expected is not None and digest != expected[path]:
            raise PdkValidationError(f"model SHA-256 mismatch: {path}")
        active.add(path)
        library = path == entrypoint
        for include in _includes(content, path, corner if library else None, library):
            visit(include)
        active.remove(path)
        files[path] = digest

    visit(entrypoint)
    return dict(sorted(files.items()))


def _closure_digest(files: dict[str, str]) -> str:
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(canonical).hexdigest()


def verify(pdk_root: Path, corner: str) -> tuple[dict, Path]:
    """Return the authenticated model identity and absolute .lib entry point.

    pdk_root points to the installed sky130A variant. The returned identity is
    JSON serializable and includes the relative file hashes of the selected
    closure and the full library that Ngspice pre-reads.
    """
    return _verify(pdk_root, corner)


def verify_statistical(pdk_root: Path, section: str) -> tuple[dict, Path]:
    """Authenticate an explicitly supported statistical library section."""
    return _verify(pdk_root, section, statistical=True)


def _verify(pdk_root: Path, corner: str, statistical: bool = False) -> tuple[dict, Path]:
    try:
        policy_bytes = LOCK_PATH.read_bytes()
        policy = json.loads(policy_bytes)
        if policy["schema"] != 1:
            raise PdkValidationError("unsupported PDK lock schema")
        corner = corner.lower()
        sections = STATISTICAL_SECTIONS if statistical else policy["corners"]
        if corner not in sections:
            raise PdkValidationError(f"unsupported PDK corner: {corner!r}")
        root = pdk_root.resolve(strict=True)
        if not root.is_dir():
            raise PdkValidationError(f"PDK root is not a directory: {root}")
        nodeinfo = _read_file(root, policy["nodeinfo"]["path"])
        nodeinfo_digest = hashlib.sha256(nodeinfo).hexdigest()
        if nodeinfo_digest != policy["nodeinfo"]["sha256"]:
            raise PdkValidationError("nodeinfo SHA-256 mismatch")
        entrypoint = policy["entrypoint"]
        library_files = _model_closure(root, entrypoint, None, policy["files"])
        library_digest = _closure_digest(library_files)
        if library_files != policy["files"] or library_digest != policy["library_sha256"]:
            raise PdkValidationError("pre-read model library differs from the release lock")
        files = _model_closure(root, entrypoint, corner, library_files)
        digest = _closure_digest(files)
        if {"file_count": len(files), "sha256": digest} != sections[corner]:
            raise PdkValidationError(f"model include closure differs for corner {corner}")
    except (OSError, RuntimeError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise PdkValidationError(f"cannot verify official PDK: {error}") from error
    identity = {
        "schema": policy["schema"],
        "variant": policy["variant"],
        "source": policy["source"],
        "lock_sha256": hashlib.sha256(policy_bytes).hexdigest(),
        "nodeinfo_sha256": nodeinfo_digest,
        "corner": corner,
        "entrypoint": entrypoint,
        "closure_sha256": digest,
        "files": files,
        "library_sha256": library_digest,
        "library_files": library_files,
    }
    return identity, root / entrypoint
