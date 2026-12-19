"""Login CLI flags and machine-readable LOGIN_URL output."""
import argparse
import socket
import threading
import urllib.request

from pacerai.cli import build_parser
from pacerai import login_server


def test_login_parser_accepts_timeout_no_browser_and_port():
    parser = build_parser()
    args = parser.parse_args(["login", "--timeout", "12", "--no-browser", "--port", "8765"])
    assert args.timeout == 12
    assert args.no_browser is True
    assert args.port == 8765
    assert args.force is False


def test_login_help_mentions_agent_flags():
    parser = build_parser()
    action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    text = " ".join(action.choices["login"].format_help().split())
    assert "--timeout" in text
    assert "--no-browser" in text
    assert "--port" in text


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_no_browser_prints_login_url_and_skips_webbrowser(monkeypatch, capsys):
    opened = {"called": False}

    def fail_open(url):
        opened["called"] = True
        raise AssertionError("browser should not open")

    monkeypatch.setattr(login_server.webbrowser, "open", fail_open)
    port = _free_port()
    box = {}

    def run():
        box["result"] = login_server.run(
            "me",
            timeout=2,
            open_browser=False,
            port=port,
        )

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/login"
    deadline_ok = False
    for _ in range(30):
        try:
            urllib.request.urlopen(url, timeout=0.2).read()
            deadline_ok = True
            break
        except Exception:
            threading.Event().wait(0.05)
    assert deadline_ok, "login server did not bind the requested port"
    thread.join(3)
    err = capsys.readouterr().err
    assert f"LOGIN_URL={url}" in err
    assert opened["called"] is False
    assert box.get("result") is False


def test_timeout_flag_stops_the_server(monkeypatch, capsys):
    monkeypatch.setattr(login_server.webbrowser, "open", lambda url: None)
    result = login_server.run("me", timeout=1, open_browser=False)
    assert result is False
    err = capsys.readouterr().err
    assert "LOGIN_URL=http://127.0.0.1:" in err
    assert "/login" in err
