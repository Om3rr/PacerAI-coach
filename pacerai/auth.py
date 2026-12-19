import base64
import json
import os
import sys
from pathlib import Path

from garminconnect import Garmin
from pacerai import keychain

# Diagnostic lines (the "[user] Logged in via ..." banner) go to stderr so
# command stdout stays pure JSON. --quiet on the CLI sets this.
_quiet = False


def set_quiet(quiet: bool) -> None:
    global _quiet
    _quiet = bool(quiet)


def log_status(msg: str) -> None:
    """Non-JSON diagnostic. Stderr, so callers can parse stdout as JSON."""
    if _quiet:
        return
    print(msg, file=sys.stderr)

# Load user profiles from users.json (gitignored — contains personal emails).
# Falls back to empty dict; unknown users can still log in via `pacerai login`.
_USERS_FILE = Path(__file__).parent.parent / "users.json"
USERS: dict = {}
if _USERS_FILE.exists():
    with open(_USERS_FILE) as f:
        _raw = json.load(f)
    # Resolve token_store paths relative to the project root (legacy field, optional)
    for _name, _cfg in _raw.items():
        cfg = dict(_cfg)
        if "token_store" in cfg:
            cfg["token_store"] = os.path.abspath(
                _USERS_FILE.parent / cfg["token_store"]
            )
        USERS[_name] = cfg


def default_user() -> str:
    """CLI default: the sole users.json profile, otherwise 'me'."""
    if len(USERS) == 1:
        return next(iter(USERS))
    return "me"


# Version 2 blobs wrap garminconnect 0.3 `client.dumps()` JSON
# ({di_token, di_refresh_token, di_client_id}). Version-less blobs wrap a
# garth.dumps() string from garminconnect 0.2 and cannot be imported.
TOKEN_VERSION = 2

# Set by get_garmin_client so main() can persist a refreshed DI token.
_session_user: str | None = None
_session_client: Garmin | None = None


class LegacyGarminToken(RuntimeError):
    """A stored blob is a garth-era token. It is left untouched."""


def _encode_blob(token_json: str, display_name: str | None) -> str:
    """Pack a garminconnect 0.3 token dump and display name into one string."""
    payload = json.dumps({
        "version": TOKEN_VERSION,
        "tokens": token_json,
        "display_name": display_name,
    })
    return base64.b64encode(payload.encode()).decode()


def _decode_blob(blob: str) -> tuple[str, str | None]:
    """Return (token payload, display_name).

    Accepts the current wrapper and the pre-0.3 wrapper
    ({"tokens": <garth.dumps() string>, "display_name": ...}). A string that
    is not that wrapper is returned unchanged so a bare dump still decodes.
    """
    try:
        payload = json.loads(base64.b64decode(blob))
        if isinstance(payload, dict) and "tokens" in payload:
            return payload["tokens"], payload.get("display_name")
    except Exception:
        pass
    return blob, None


def _is_di_token(token_payload: str) -> bool:
    """True when the payload is a garminconnect 0.3 client.dumps() document."""
    try:
        data = json.loads(token_payload)
    except Exception:
        return False
    return isinstance(data, dict) and bool(
        data.get("di_token") or data.get("di_refresh_token")
    )


def token_kind(blob: str) -> str:
    """'di' for a 0.3 token, 'garth' for anything this version cannot import."""
    token_payload, _display = _decode_blob(blob)
    return "di" if _is_di_token(token_payload) else "garth"


def legacy_token_message(user: str) -> str:
    return (
        f"Saved tokens for '{user}' are in the old garth format from "
        f"garminconnect 0.2. garminconnect 0.3 cannot import them, so they "
        f"were left in place. Run: pacerai --user {user} login"
    )


def _env_token_var(user: str) -> str:
    """Env var name checked for a headless (e.g. CI) token blob for this user."""
    return f"GARMIN_TOKEN_{user.upper()}"


def _store_label() -> str:
    """Where save/load put tokens on this machine."""
    if keychain.using_keychain():
        return "Keychain"
    return "token file"


def _remember_client(user: str, g: Garmin) -> None:
    global _session_user, _session_client
    _session_user = user
    _session_client = g


def clear_session() -> None:
    """Forget the client main() would persist. Called at the start of each command."""
    global _session_user, _session_client
    _session_user = None
    _session_client = None


def _client_from_di_payload(token_payload: str, display_name: str | None) -> Garmin:
    """Restore a client from a 0.3 token dump. Does not contact Garmin."""
    g = Garmin()
    g.client.loads(token_payload)
    if display_name:
        g.display_name = display_name
    return g


def get_garmin_client(user: str | None = None) -> Garmin:
    if user is None:
        user = default_user()
    # 1. Local token store — macOS Keychain, or ~/.pacerai on other systems.
    blob = keychain.load(user)
    if blob:
        if token_kind(blob) == "garth":
            # Do not delete. The next `pacerai login` overwrites it on success.
            raise LegacyGarminToken(legacy_token_message(user))
        token_payload, display_name = _decode_blob(blob)
        try:
            g = _client_from_di_payload(token_payload, display_name)
            _remember_client(user, g)
            log_status(f"[{user}] Logged in via {_store_label()}")
            return g
        except Exception:
            # Corrupt 0.3 blob only. A garth blob never reaches this branch.
            keychain.delete(user)

    # 2. Fall back to a token directory from users.json (optional legacy field).
    # garminconnect 0.3 reads garmin_tokens.json. A directory that only has
    # garth's oauth1_token.json / oauth2_token.json cannot be converted; the
    # library raises and those files are left on disk.
    cfg = USERS.get(user)
    if cfg and "token_store" in cfg:
        token_store = cfg["token_store"]
        try:
            g = Garmin()
            g.login(token_store)
            keychain.save(user, _encode_blob(g.client.dumps(), g.display_name or ""))
            _remember_client(user, g)
            log_status(f"[{user}] Logged in via saved tokens (migrated to {_store_label()})")
            return g
        except Exception as e:
            if "garth" in str(e).lower():
                raise LegacyGarminToken(legacy_token_message(user)) from e

    # 3. Fall back to an env var token blob — for CI and machines with no saved
    # login. Same blob format as the local store; export it with `pacerai export-token`.
    env_blob = os.environ.get(_env_token_var(user))
    if env_blob:
        if token_kind(env_blob) == "garth":
            raise LegacyGarminToken(
                f"{_env_token_var(user)} is in the old garth format from "
                f"garminconnect 0.2 and cannot be imported. "
                f"Run: pacerai --user {user} login"
            )
        token_payload, display_name = _decode_blob(env_blob)
        try:
            g = _client_from_di_payload(token_payload, display_name)
        except Exception as e:
            raise RuntimeError(
                f"{_env_token_var(user)} could not be loaded ({type(e).__name__}). "
                f"Log in again and re-export the token."
            ) from e
        _remember_client(user, g)
        log_status(f"[{user}] Logged in via {_env_token_var(user)}")
        return g

    raise RuntimeError(
        f"No valid tokens for '{user}'. "
        f"Run: pacerai --user {user} login"
    )


def persist_token(user: str, g: Garmin) -> None:
    """Re-save the (possibly refreshed) DI token blob to the local token store.

    garminconnect 0.3 refreshes the DI access token on use and may rotate the
    refresh token. The refreshed dump has to be stored or the next process
    reloads a refresh token Garmin will reject.
    Swallows errors so a failed write never breaks the command that just
    succeeded.
    """
    try:
        blob = _encode_blob(g.client.dumps(), getattr(g, "display_name", None) or "")
        keychain.save(user, blob)
    except Exception:
        pass


def persist_session() -> None:
    """Save the client opened by get_garmin_client, if any."""
    if _session_client is not None and _session_user:
        persist_token(_session_user, _session_client)
