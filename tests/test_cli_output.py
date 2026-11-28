"""Stdout is JSON; diagnostics stay on stderr."""
import argparse
import json

from pacerai.cli import build_parser, main


def _auth(monkeypatch):
    import json

    from pacerai.auth import _encode_blob

    token = json.dumps({
        "di_token": "access",
        "di_refresh_token": "refresh",
        "di_client_id": "cid",
    })
    monkeypatch.setattr(
        "pacerai.auth.keychain.load",
        lambda user: _encode_blob(token, "Omer"),
    )
    monkeypatch.setattr("pacerai.auth.keychain.using_keychain", lambda: True)

    class TokenClient:
        def loads(self, payload):
            json.loads(payload)

    class Client:
        def __init__(self):
            self.client = TokenClient()
            self.display_name = None

        def get_personal_record(self):
            return [{"distance": "5k"}]

    monkeypatch.setattr("pacerai.auth.Garmin", Client)


class TestStdoutIsJson:
    def test_banner_is_not_on_stdout(self, monkeypatch, capsys):
        _auth(monkeypatch)
        main(["personal-records"])
        out, err = capsys.readouterr()
        payload = json.loads(out)
        assert payload["status"] == "ok"
        assert payload["data"][0]["distance"] == "5k"
        assert "Logged in via" not in out
        assert err.strip() == "[omer] Logged in via Keychain"

    def test_quiet_suppresses_the_banner(self, monkeypatch, capsys):
        _auth(monkeypatch)
        main(["--user", "omer", "--quiet", "personal-records"])
        out, err = capsys.readouterr()
        assert json.loads(out)["status"] == "ok"
        assert err == ""

    def test_command_without_login_is_json(self, capsys):
        main(["list-exercises"])
        out, err = capsys.readouterr()
        payload = json.loads(out)
        assert payload["status"] == "ok"
        assert err == ""
        assert "SQUAT" in payload["data"]


class TestAuthHelpText:
    def setup_method(self):
        parser = build_parser()
        action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        self.helps = {name: choice.format_help() for name, choice in action.choices.items()}

    def test_login_describes_file_store_same_machine_and_mfa(self):
        text = " ".join(self.helps["login"].split())
        assert "~/.pacerai" in text
        assert "same machine" in text
        assert "MFA" in text
        assert "GARMIN_TOKEN_<USER>" in text
        assert "Keychain" in text

    def test_logout_and_export_are_not_keychain_only(self):
        assert "~/.pacerai" in self.helps["logout"]
        export = " ".join(self.helps["export-token"].split())
        assert "~/.pacerai" in export
        assert "GARMIN_TOKEN_<USER>" in export
        assert "Keychain token blob" not in export

    def test_quiet_is_a_global_flag(self):
        help_text = build_parser().format_help()
        assert "--quiet" in help_text
        assert "laps" in help_text
