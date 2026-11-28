"""Token storage for Garmin OAuth blobs produced by garminconnect's client.dumps().

On macOS this uses the Keychain via the `security` binary. On any system
where that tool is missing (Linux, a remote agent box, GitHub Actions) the
same blob is stored in a user-only file:

    ~/.pacerai/garmin-<user>.token

The directory is mode 0700 and the file is mode 0600. auth.py still prefers
an explicit GARMIN_TOKEN_<USER> environment variable when nothing is stored
locally. See _env_token_var() in pacerai/auth.py.
"""

import os
import subprocess
from pathlib import Path

SERVICE = "pacerai"
_FILE_DIR = Path.home() / ".pacerai"


def _account(user: str) -> str:
    return f"garmin:{user}"


def _file_path(user: str) -> Path:
    if (
        not user
        or user in {".", ".."}
        or "/" in user
        or "\\" in user
        or "\x00" in user
    ):
        raise ValueError(f"Invalid user name: {user!r}")
    return _FILE_DIR / f"garmin-{user}.token"


def _run(args: list, **kwargs) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, **kwargs)
    except FileNotFoundError:
        return None


def _has_keychain() -> bool:
    """True when the macOS `security` tool can be executed."""
    return _run(["security", "help"], capture_output=True) is not None


def using_keychain() -> bool:
    """True when tokens are stored in the macOS Keychain rather than a file."""
    return _has_keychain()


def _ensure_token_dir() -> None:
    _FILE_DIR.mkdir(mode=0o700, exist_ok=True)
    _FILE_DIR.chmod(0o700)


def _write_private(path: Path, text: str) -> None:
    """Create or replace path with mode 0600 (umask cannot loosen this)."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.chmod(fd, 0o600)
        fh = os.fdopen(fd, "w")
    except Exception:
        os.close(fd)
        raise
    with fh:
        fh.write(text)


def save(user: str, token_blob: str):
    """Store a token blob (creates or updates)."""
    if _has_keychain():
        _run(
            [
                "security", "add-generic-password",
                "-U",                   # update if already exists
                "-a", _account(user),
                "-s", SERVICE,
                "-w", token_blob,
            ],
            check=True,
            capture_output=True,
        )
        return
    _ensure_token_dir()
    _write_private(_file_path(user), token_blob)


def load(user: str) -> str | None:
    """Return the stored token blob, or None if not found."""
    if _has_keychain():
        result = _run(
            [
                "security", "find-generic-password",
                "-a", _account(user),
                "-s", SERVICE,
                "-w",
            ],
            capture_output=True,
            text=True,
        )
        if result is None or result.returncode != 0:
            return None
        blob = result.stdout.strip()
        return blob or None
    path = _file_path(user)
    if not path.is_file():
        return None
    blob = path.read_text().strip()
    return blob or None


def delete(user: str):
    """Remove tokens (silent if not present)."""
    if _has_keychain():
        _run(
            [
                "security", "delete-generic-password",
                "-a", _account(user),
                "-s", SERVICE,
            ],
            capture_output=True,
        )
        return
    path = _file_path(user)
    if path.is_file():
        path.unlink()


def exists(user: str) -> bool:
    if _has_keychain():
        result = _run(
            [
                "security", "find-generic-password",
                "-a", _account(user),
                "-s", SERVICE,
            ],
            capture_output=True,
        )
        return result is not None and result.returncode == 0
    return load(user) is not None
