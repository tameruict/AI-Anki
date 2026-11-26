# -*- coding: utf-8 -*-
"""Package anki_ai_supporter into a clean, publish-ready .ankiaddon archive."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import List

REPO_ROOT = Path(__file__).resolve().parent.parent
ADDON_DIR = REPO_ROOT / "anki_ai_supporter"
DIST_DIR = REPO_ROOT / "dist"
OUTPUT_PATH = DIST_DIR / "anki_ai_supporter.ankiaddon"

EXCLUDE_DIRS = {
    "user_files",
    "__pycache__",
    ".git",
    ".pytest_cache",
    ".mypy_cache",
    ".vscode",
    ".idea",
}
EXCLUDE_FILES = {"meta.json", ".DS_Store", "Thumbs.db"}
EXCLUDE_SUFFIXES = (".pyc", ".pyo", ".ankiaddon")
FORBIDDEN_MANIFEST_KEYS = {"mod", "disabled", "branch_index"}


def collect_files(addon_dir: Path) -> List[Path]:
    """Collect add-on files deterministically, excluding runtime and cache artifacts."""
    collected: List[Path] = []
    for root, dirs, files in os.walk(addon_dir):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDE_DIRS)
        for name in sorted(files):
            if name in EXCLUDE_FILES or name.endswith(EXCLUDE_SUFFIXES):
                continue
            collected.append(Path(root) / name)
    return collected


def validate_sources(addon_dir: Path, files: List[Path]) -> None:
    """Validate Python syntax, manifest.json metadata, and config.json safety."""
    manifest_path = addon_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError(f"Missing manifest.json at {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise RuntimeError("manifest.json must be a JSON object")
    if not str(manifest.get("package", "")).strip():
        raise RuntimeError("manifest.json missing non-empty 'package'")
    if not str(manifest.get("name", "")).strip():
        raise RuntimeError("manifest.json missing non-empty 'name'")
    bad_keys = FORBIDDEN_MANIFEST_KEYS.intersection(manifest.keys())
    if bad_keys:
        raise RuntimeError(f"manifest.json contains runtime-only keys: {sorted(bad_keys)}")

    config_path = addon_dir / "config.json"
    if not config_path.is_file():
        raise RuntimeError(f"Missing config.json at {config_path}")

    config = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict):
        raise RuntimeError("config.json must be a JSON object")
    for secret_key in (
        "api_key",
        "custom_api_key",
        "antigravity_client_id",
        "antigravity_client_secret",
        "codex_client_id",
    ):
        if str(config.get(secret_key, "")).strip():
            raise RuntimeError(f"config.json contains non-empty '{secret_key}' — clear before packaging")

    for path in files:
        if path.suffix == ".py":
            source = path.read_text(encoding="utf-8")
            ast.parse(source, filename=str(path))


def build_archive(addon_dir: Path, files: List[Path], output_path: Path) -> None:
    """Write validated files to the root of a ZIP-deflated .ankiaddon archive."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in files:
            arcname = file_path.relative_to(addon_dir).as_posix()
            zf.write(file_path, arcname)


def verify_archive(output_path: Path) -> List[str]:
    """Run archive integrity checks and ensure zero forbidden paths or runtime files."""
    with zipfile.ZipFile(output_path, "r") as zf:
        bad_entry = zf.testzip()
        if bad_entry is not None:
            raise RuntimeError(f"Corrupt ZIP entry detected: {bad_entry}")

        names = zf.namelist()
        required_root = {"__init__.py", "manifest.json", "config.json"}
        missing = required_root - set(names)
        if missing:
            raise RuntimeError(f"Archive missing required root files: {sorted(missing)}")

        for entry in names:
            lowered = entry.lower()
            if "\\" in entry:
                raise RuntimeError(f"Windows backslash in archive entry: {entry}")
            if (
                "user_files" in lowered
                or "oauth_vault" in lowered
                or "__pycache__" in lowered
                or lowered.endswith(".pyc")
                or Path(entry).name == "meta.json"
            ):
                raise RuntimeError(f"Forbidden entry present in archive: {entry}")

        return names


def main() -> int:
    if not ADDON_DIR.is_dir():
        print(f"[ERROR] Add-on directory not found: {ADDON_DIR}", file=sys.stderr)
        return 1

    files = collect_files(ADDON_DIR)
    validate_sources(ADDON_DIR, files)
    build_archive(ADDON_DIR, files, OUTPUT_PATH)
    entries = verify_archive(OUTPUT_PATH)

    raw_bytes = OUTPUT_PATH.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    size_kb = len(raw_bytes) / 1024.0

    print(f"Output : {OUTPUT_PATH}")
    print(f"Files  : {len(entries)}")
    print(f"Size   : {len(raw_bytes)} bytes ({size_kb:.2f} KB)")
    print(f"SHA256 : {sha256}")
    print("Entries:")
    for entry in entries:
        print(f"  - {entry}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
