"""Tests for keychain module — subprocess calls are mocked."""
from unittest.mock import patch, MagicMock
import stat
import pytest
from pacerai import keychain


class TestKeychainAccount:
    def test_account_format(self):
        assert keychain._account("me") == "garmin:me"
        assert keychain._account("alice") == "garmin:alice"
        assert keychain._account("bob") == "garmin:bob"


class TestKeychainSave:
    def test_calls_security_with_correct_args(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            keychain.save("me", "myblob")
            args = mock_run.call_args[0][0]
            assert "security" in args
            assert "add-generic-password" in args
            assert "-U" in args
            assert "garmin:me" in args
            assert "pacerai" in args
            assert "myblob" in args

    def test_passes_check_true(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            keychain.save("me", "blob")
            kwargs = mock_run.call_args[1]
            assert kwargs.get("check") is True


class TestKeychainLoad:
    def test_returns_blob_on_success(self):
        mock_result = MagicMock(returncode=0, stdout="myblob\n")
        with patch("subprocess.run", return_value=mock_result):
            result = keychain.load("me")
        assert result == "myblob"

    def test_returns_none_on_failure(self):
        mock_result = MagicMock(returncode=44, stdout="")
        with patch("subprocess.run", return_value=mock_result):
            result = keychain.load("me")
        assert result is None

    def test_returns_none_on_empty_stdout(self):
        mock_result = MagicMock(returncode=0, stdout="   ")
        with patch("subprocess.run", return_value=mock_result):
            result = keychain.load("me")
        assert result is None

    def test_calls_find_generic_password(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=1, stdout="")
            keychain.load("alice")
            args = mock_run.call_args[0][0]
            assert "find-generic-password" in args
            assert "garmin:alice" in args


class TestKeychainDelete:
    def test_calls_delete_generic_password(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            keychain.delete("me")
            args = mock_run.call_args[0][0]
            assert "delete-generic-password" in args
            assert "garmin:me" in args

    def test_silent_on_failure(self):
        # Should not raise even if key not found
        with patch("subprocess.run", return_value=MagicMock(returncode=44)):
            keychain.delete("nonexistent")


class TestKeychainNoSecurityBinary:
    """Without the macOS `security` tool, tokens go to a user-only file."""

    @pytest.fixture(autouse=True)
    def token_dir(self, tmp_path, monkeypatch):
        monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path / "pacerai")

    def test_load_returns_none(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            assert keychain.load("me") is None

    def test_exists_returns_false(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            assert keychain.exists("me") is False

    def test_save_does_not_raise(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            keychain.save("me", "blob")

    def test_delete_does_not_raise(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            keychain.delete("me")

    def test_file_roundtrip_and_permissions(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            assert keychain.using_keychain() is False
            keychain.save("me", "secret-blob")
            path = keychain._file_path("me")
            assert path.name == "garmin-me.token"
            assert path.read_text() == "secret-blob"
            assert stat.S_IMODE(path.stat().st_mode) == 0o600
            assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
            assert keychain.load("me") == "secret-blob"
            assert keychain.exists("me") is True
            keychain.save("me", "updated")
            assert keychain.load("me") == "updated"
            keychain.delete("me")
            assert not path.exists()
            keychain.delete("me")  # silent when already gone
            assert keychain.load("me") is None
            assert keychain.exists("me") is False

    def test_blank_file_is_not_a_token(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            keychain._ensure_token_dir()
            path = keychain._file_path("alice")
            path.write_text("   \n")
            assert keychain.load("alice") is None
            assert keychain.exists("alice") is False

    def test_rejects_path_traversal_in_user(self):
        with patch("subprocess.run", side_effect=FileNotFoundError):
            with pytest.raises(ValueError):
                keychain.save("../etc", "blob")
            with pytest.raises(ValueError):
                keychain.load("a/b")


class TestKeychainDoesNotTouchFileWhenPresent:
    def test_save_skips_token_file(self, tmp_path, monkeypatch):
        monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
        with patch("subprocess.run", return_value=MagicMock(returncode=0)) as mock_run:
            keychain.save("me", "blob")
        assert list(tmp_path.iterdir()) == []
        assert "add-generic-password" in mock_run.call_args[0][0]


class TestKeychainExists:
    def test_returns_true_when_found(self):
        with patch("subprocess.run", return_value=MagicMock(returncode=0)):
            assert keychain.exists("me") is True

    def test_returns_false_when_not_found(self):
        with patch("subprocess.run", return_value=MagicMock(returncode=44)):
            assert keychain.exists("unknown") is False

    def test_calls_find_generic_password(self):
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = MagicMock(returncode=0)
            keychain.exists("bob")
            args = mock_run.call_args[0][0]
            assert "find-generic-password" in args
            assert "garmin:bob" in args
