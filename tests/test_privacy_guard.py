"""Fail if tracked files contain personal names that should not ship in the repo."""
from __future__ import annotations

import base64
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Names are stored encoded so this file never contains the forbidden strings.
_ENCODED = (
    "b21lcg==",
    "c2hhY2hhbQ==",
    "eXV2YWw=",
    "cmFtaQ==",
)


def _forbidden() -> list[str]:
    return [base64.b64decode(item).decode("ascii") for item in _ENCODED]


def _tracked_files() -> list[Path]:
    listed = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    paths = []
    for raw in listed.split(b"\0"):
        if not raw:
            continue
        paths.append(ROOT / raw.decode())
    return paths


def test_tracked_files_omit_personal_names():
    names = _forbidden()
    # Whole-token match so ordinary English words are not treated as names,
    # while identifiers such as GARMIN_TOKEN_<NAME> still fail.
    patterns = [
        re.compile(rf"(?i)(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])")
        for name in names
    ]
    hits = []
    for path in _tracked_files():
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for pattern, name in zip(patterns, names):
            if pattern.search(text):
                hits.append(f"{path.relative_to(ROOT)} contains a forbidden personal name")
                break
    assert hits == [], "Personal names must not appear in tracked files:\n" + "\n".join(hits)
