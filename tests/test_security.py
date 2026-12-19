"""Regression tests for public-repo security controls."""
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

from pacerai.cli import _redact_secrets, main
from pacerai.local_store import (
    facts_dir,
    notes_dir,
    push_coaching_note,
    read_facts,
    save_facts,
    user_dir,
    validate_user,
)
from pacerai.telegram import TelegramError, send_message

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def plans(tmp_path, monkeypatch):
    monkeypatch.setenv("PACERAI_PLANS_DIR", str(tmp_path))
    return tmp_path


class TestLocalStoreSecurity:
    def test_accepts_simple_user_names(self):
        assert validate_user("me") == "me"
        assert validate_user("alice") == "alice"

    def test_rejects_path_traversal_and_separators(self):
        for bad in ("../etc", "..", ".", "a/b", "a\\b", "", "me/../alice", "foo bar"):
            with pytest.raises(ValueError, match="Invalid user"):
                validate_user(bad)

    def test_user_dir_stays_inside_plans_root(self, plans):
        path = user_dir("me")
        assert path == (plans / "me").resolve()
        assert facts_dir("me").is_relative_to(plans.resolve())
        assert notes_dir("alice").is_relative_to(plans.resolve())

    def test_save_facts_cannot_escape_via_user(self, plans):
        with pytest.raises(ValueError, match="Invalid user"):
            save_facts("../outside", [])
        assert not (plans.parent / "outside").exists()

    def test_note_filename_cannot_escape(self, plans):
        saved = push_coaching_note("me", "2026-04-07", "body", title="../../etc/passwd")
        note_path = plans / "me" / "notes" / Path(saved["path"]).name
        assert note_path.is_file()
        assert note_path.resolve().is_relative_to((plans / "me" / "notes").resolve())

    def test_read_facts_rejects_injected_source(self, plans):
        with pytest.raises(ValueError, match="Invalid source"):
            read_facts("me", "2026-01-01", "2026-01-02", source="sleep,user_name=eq.x")

    def test_cli_rejects_traversal_user(self, capsys):
        with pytest.raises(SystemExit):
            main(["--user", "../etc", "list-exercises"])
        payload = __import__("json").loads(capsys.readouterr().out)
        assert payload["status"] == "error"
        assert "Invalid user" in payload["message"]


class TestSecretRedaction:
    def test_redacts_telegram_bot_url(self):
        leaked = "401 for url: https://api.telegram.org/bot123456:ABC-DEF/sendMessage"
        out = _redact_secrets(leaked)
        assert "123456:ABC-DEF" not in out
        assert "<redacted>" in out

    def test_redacts_jwt(self):
        jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.e30.signature"
        assert "<redacted-jwt>" in _redact_secrets(f"token {jwt}")

    @patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "123456:SECRET", "TELEGRAM_CHAT_ID": "1"})
    def test_telegram_http_error_omits_token(self):
        resp = MagicMock()
        resp.status_code = 401
        err = requests.HTTPError("401 Client Error for url: https://api.telegram.org/bot123456:SECRET/sendMessage")
        err.response = resp
        mock_resp = MagicMock()
        mock_resp.raise_for_status.side_effect = err
        with patch("requests.post", return_value=mock_resp):
            with pytest.raises(TelegramError) as ei:
                send_message("hi")
        assert "SECRET" not in str(ei.value)
        assert "123456" not in str(ei.value)


class TestRepoLockdowns:
    def test_ci_restricts_token_permissions(self):
        yml = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
        assert "permissions:" in yml
        assert "contents: read" in yml

    def test_daily_sync_does_not_interpolate_into_python(self):
        script = (ROOT / "scripts" / "daily_sync.sh").read_text()
        assert "date.fromisoformat('$LAST_SYNCED')" not in script
        assert 'os.environ["LAST_SYNCED"]' in script
        assert "print(d.get('$1'))" not in script

    def test_coaching_plans_are_gitignored(self):
        gitignore = (ROOT / ".gitignore").read_text()
        assert ".coaching_plans/" in gitignore
