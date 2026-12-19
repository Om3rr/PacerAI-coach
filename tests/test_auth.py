"""Tests for auth blob encoding/decoding and login diagnostics."""
import base64
import json
from unittest.mock import patch, MagicMock
import pytest
from pacerai.auth import (
    TOKEN_VERSION,
    LegacyGarminToken,
    _decode_blob,
    _encode_blob,
    default_user,
    get_garmin_client,
    persist_token,
    set_quiet,
    token_kind,
)


class TestDefaultUser:
    def test_falls_back_to_me_when_users_json_is_missing_or_multi(self, monkeypatch):
        monkeypatch.setattr("pacerai.auth.USERS", {})
        assert default_user() == "me"
        monkeypatch.setattr("pacerai.auth.USERS", {"alice": {}, "bob": {}})
        assert default_user() == "me"

    def test_uses_the_sole_users_json_profile(self, monkeypatch):
        monkeypatch.setattr("pacerai.auth.USERS", {"alice": {"email": "alice@example.com"}})
        assert default_user() == "alice"


class TestEncodeBlob:
    def test_roundtrip(self):
        garth = '{"some": "token_data"}'
        display = "Ada Lovelace"
        blob = _encode_blob(garth, display)
        decoded_garth, decoded_display = _decode_blob(blob)
        assert decoded_garth == garth
        assert decoded_display == display

    def test_output_is_base64(self):
        blob = _encode_blob("tokens", "name")
        # Should not raise
        base64.b64decode(blob)

    def test_none_display_name(self):
        blob = _encode_blob("tokens", None)
        _, display = _decode_blob(blob)
        assert display is None

    def test_empty_display_name(self):
        blob = _encode_blob("tokens", "")
        garth, display = _decode_blob(blob)
        assert garth == "tokens"
        assert display == ""

    def test_encoded_contains_tokens_key(self):
        blob = _encode_blob("my_token", "Alice")
        payload = json.loads(base64.b64decode(blob))
        assert "tokens" in payload
        assert payload["tokens"] == "my_token"

    def test_encoded_contains_display_name_key(self):
        blob = _encode_blob("t", "Bob")
        payload = json.loads(base64.b64decode(blob))
        assert payload["display_name"] == "Bob"


class TestDecodeBlob:
    def test_new_format(self):
        payload = json.dumps({"tokens": "abc123", "display_name": "Alice"})
        blob = base64.b64encode(payload.encode()).decode()
        garth, display = _decode_blob(blob)
        assert garth == "abc123"
        assert display == "Alice"

    def test_old_format_fallback(self):
        # Old format: blob is just a raw garth token string (not JSON-wrapped)
        old_blob = "raw_garth_token_data_not_json"
        garth, display = _decode_blob(old_blob)
        assert garth == old_blob
        assert display is None

    def test_missing_display_name_key(self):
        # JSON blob but no display_name field
        payload = json.dumps({"tokens": "tok"})
        blob = base64.b64encode(payload.encode()).decode()
        garth, display = _decode_blob(blob)
        assert garth == "tok"
        assert display is None

    def test_no_tokens_key_falls_back(self):
        # Valid base64 JSON but no "tokens" key → treat as old format
        payload = json.dumps({"something_else": "value"})
        blob = base64.b64encode(payload.encode()).decode()
        garth, display = _decode_blob(blob)
        # Falls back to returning the blob as-is
        assert display is None


class TestPersistToken:
    def test_saves_refreshed_blob_to_keychain(self):
        dumped = json.dumps({
            "di_token": "access",
            "di_refresh_token": "refreshed",
            "di_client_id": "cid",
        })
        g = MagicMock()
        g.client.dumps.return_value = dumped
        g.display_name = "Ada Lovelace"
        with patch("pacerai.auth.keychain.save") as mock_save:
            persist_token("me", g)
        mock_save.assert_called_once()
        user_arg, blob_arg = mock_save.call_args[0]
        assert user_arg == "me"
        token_payload, display = _decode_blob(blob_arg)
        assert token_payload == dumped
        assert display == "Ada Lovelace"
        assert token_kind(blob_arg) == "di"
        wrapped = json.loads(base64.b64decode(blob_arg))
        assert wrapped["version"] == TOKEN_VERSION

    def test_does_not_raise_if_save_fails(self):
        g = MagicMock()
        g.client.dumps.return_value = "{}"
        g.display_name = "Ada Lovelace"
        with patch("pacerai.auth.keychain.save", side_effect=Exception("no keychain")):
            persist_token("me", g)  # should not raise

    def test_handles_missing_display_name(self):
        g = MagicMock()
        g.client.dumps.return_value = "{}"
        g.display_name = None
        with patch("pacerai.auth.keychain.save") as mock_save:
            persist_token("me", g)
        _, blob_arg = mock_save.call_args[0]
        _, display = _decode_blob(blob_arg)
        assert display == ""


def _di(token: str = "access", refresh: str = "refresh") -> str:
    return json.dumps({
        "di_token": token,
        "di_refresh_token": refresh,
        "di_client_id": "cid",
    })


def _garth_blob(display: str = "Ada") -> str:
    """Pre-0.3 wrapper: base64 JSON {tokens: garth.dumps(), display_name}."""
    garth_dump = json.dumps({"oauth1_token": "o1", "oauth2_token": "o2"})
    raw = json.dumps({"tokens": garth_dump, "display_name": display})
    return base64.b64encode(raw.encode()).decode()


class _FakeClient:
    def __init__(self):
        self.payload = None

    def loads(self, payload):
        if not json.loads(payload).get("di_token"):
            raise RuntimeError("not a DI token")
        self.payload = payload

    def dumps(self):
        return self.payload


class _FakeGarmin:
    def __init__(self):
        self.client = _FakeClient()
        self.display_name = None


class TestGetGarminClientDiagnostics:
    def setup_method(self):
        set_quiet(False)

    def teardown_method(self):
        set_quiet(False)

    def _patch_client(self, monkeypatch, blob):
        monkeypatch.setattr("pacerai.auth.keychain.load", lambda user: blob)
        monkeypatch.setattr("pacerai.auth.Garmin", _FakeGarmin)

    def test_keychain_banner_goes_to_stderr(self, monkeypatch, capsys):
        token = _di("garth-blob")
        blob = _encode_blob(token, "Ada")
        self._patch_client(monkeypatch, blob)
        monkeypatch.setattr("pacerai.auth.keychain.using_keychain", lambda: True)
        client = get_garmin_client("me")
        out, err = capsys.readouterr()
        assert out == ""
        assert err.strip() == "[me] Logged in via Keychain"
        assert client.client.payload == token
        assert client.display_name == "Ada"

    def test_token_file_banner_names_the_file_store(self, monkeypatch, capsys):
        blob = _encode_blob(_di(), "Ada")
        self._patch_client(monkeypatch, blob)
        monkeypatch.setattr("pacerai.auth.keychain.using_keychain", lambda: False)
        get_garmin_client("me")
        out, err = capsys.readouterr()
        assert out == ""
        assert err.strip() == "[me] Logged in via token file"

    def test_quiet_suppresses_banner(self, monkeypatch, capsys):
        blob = _encode_blob(_di(), "Ada")
        self._patch_client(monkeypatch, blob)
        monkeypatch.setattr("pacerai.auth.keychain.using_keychain", lambda: True)
        set_quiet(True)
        get_garmin_client("me")
        out, err = capsys.readouterr()
        assert out == ""
        assert err == ""

    def test_env_var_fallback_still_works(self, monkeypatch, capsys):
        monkeypatch.setattr("pacerai.auth.keychain.load", lambda user: None)
        monkeypatch.setattr("pacerai.auth.USERS", {})
        monkeypatch.setattr("pacerai.auth.Garmin", _FakeGarmin)
        token = _di("from-env")
        monkeypatch.setenv("GARMIN_TOKEN_ALICE", _encode_blob(token, "Alice"))
        client = get_garmin_client("alice")
        out, err = capsys.readouterr()
        assert out == ""
        assert "GARMIN_TOKEN_ALICE" in err
        assert client.client.payload == token
        assert client.display_name == "Alice"

    def test_env_var_is_not_used_when_local_token_exists(self, monkeypatch, capsys):
        local = _encode_blob(_di("from-file"), "Ada")
        monkeypatch.setattr("pacerai.auth.keychain.load", lambda user: local)
        monkeypatch.setattr("pacerai.auth.keychain.using_keychain", lambda: False)
        monkeypatch.setattr("pacerai.auth.Garmin", _FakeGarmin)
        monkeypatch.setenv("GARMIN_TOKEN_ME", _encode_blob(_di("from-env"), "Other"))
        client = get_garmin_client("me")
        capsys.readouterr()
        assert json.loads(client.client.payload)["di_token"] == "from-file"


class TestLegacyGarthTokens:
    def test_kind_detects_garth_wrapper_and_di_wrapper(self):
        assert token_kind(_garth_blob()) == "garth"
        assert token_kind(_encode_blob(_di(), "Ada")) == "di"

    def test_real_library_leaves_a_garth_token_directory_in_place(self, tmp_path):
        from garminconnect import Garmin

        store = tmp_path / "tokens"
        store.mkdir()
        (store / "oauth1_token.json").write_text("{}")
        (store / "oauth2_token.json").write_text("{}")
        with pytest.raises(Exception, match="garth"):
            Garmin().login(str(store))
        assert (store / "oauth1_token.json").is_file()
        assert (store / "oauth2_token.json").is_file()

    def test_library_cannot_load_a_garth_dump(self):
        """garminconnect 0.3 client.loads() rejects a garth.dumps() document."""
        from garminconnect import Garmin

        garth_dump = json.dumps({"oauth1_token": "o1", "oauth2_token": "o2"})
        client = Garmin().client
        with pytest.raises(Exception):
            client.loads(garth_dump)
        di = Garmin().client
        di.loads(_di())
        assert json.loads(di.dumps())["di_refresh_token"] == "refresh"

    def test_stored_garth_blob_is_not_deleted(self, tmp_path, monkeypatch):
        from pacerai import keychain

        monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
        monkeypatch.setattr(keychain, "_has_keychain", lambda: False)
        monkeypatch.setattr("pacerai.auth.USERS", {})
        blob = _garth_blob()
        keychain.save("me", blob)
        path = keychain._file_path("me")
        with pytest.raises(LegacyGarminToken, match="left in place"):
            get_garmin_client("me")
        assert path.read_text() == blob
        with pytest.raises(LegacyGarminToken, match="pacerai --user me login"):
            get_garmin_client("me")
        assert path.read_text() == blob

    def test_env_garth_blob_is_rejected(self, monkeypatch):
        monkeypatch.setattr("pacerai.auth.keychain.load", lambda user: None)
        monkeypatch.setattr("pacerai.auth.USERS", {})
        monkeypatch.setenv("GARMIN_TOKEN_ME", _garth_blob())
        with pytest.raises(LegacyGarminToken, match="GARMIN_TOKEN_ME"):
            get_garmin_client("me")

    def test_login_replaces_a_garth_blob_without_requiring_force(self, tmp_path, monkeypatch, capsys):
        from types import SimpleNamespace

        from pacerai import keychain
        from pacerai.cli import cmd_login

        monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
        monkeypatch.setattr(keychain, "_has_keychain", lambda: False)
        keychain.save("me", _garth_blob())
        called = {}

        def fake_run(user, timeout=300, open_browser=True, port=None):
            called["user"] = user
            return False

        monkeypatch.setattr("pacerai.login_server.run", fake_run)
        with pytest.raises(SystemExit):
            cmd_login(SimpleNamespace(user="me", force=False))
        assert called["user"] == "me"
        # Failed login must not delete the old blob.
        assert keychain.load("me") == _garth_blob()

    def test_login_skips_when_a_di_token_is_already_stored(self, tmp_path, monkeypatch, capsys):
        from types import SimpleNamespace

        from pacerai import keychain
        from pacerai.cli import cmd_login

        monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
        monkeypatch.setattr(keychain, "_has_keychain", lambda: False)
        keychain.save("me", _encode_blob(_di(), "Ada"))

        def fail_run(user, timeout=300, open_browser=True, port=None):
            raise AssertionError("should not open the login form")

        monkeypatch.setattr("pacerai.login_server.run", fail_run)
        cmd_login(SimpleNamespace(user="me", force=False))
        message = json.loads(capsys.readouterr().out)["data"]["message"]
        assert "Already logged in" in message

    def test_corrupt_di_blob_is_removed_so_login_can_replace_it(self, tmp_path, monkeypatch):
        from pacerai import keychain

        monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
        monkeypatch.setattr(keychain, "_has_keychain", lambda: False)
        monkeypatch.setattr("pacerai.auth.USERS", {})

        class Rejecting(_FakeGarmin):
            def __init__(self):
                super().__init__()
                self.client.loads = lambda payload: (_ for _ in ()).throw(RuntimeError("bad"))

        monkeypatch.setattr("pacerai.auth.Garmin", Rejecting)
        keychain.save("me", _encode_blob(_di(), "Ada"))
        path = keychain._file_path("me")
        with pytest.raises(RuntimeError, match="No valid tokens"):
            get_garmin_client("me")
        assert not path.exists()
