"""Login form against a mocked garminconnect 0.3 client. No network."""
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request

from pacerai import keychain, login_server
from pacerai.auth import _decode_blob, token_kind


DI = json.dumps({
    "di_token": "access-token",
    "di_refresh_token": "refresh-token",
    "di_client_id": "client-id",
})


class _Client:
    def dumps(self):
        return DI


class _Garmin:
    def __init__(self, email=None, password=None, return_on_mfa=False, **kwargs):
        self.email = email
        self.password = password
        self.return_on_mfa = return_on_mfa
        self.display_name = ""
        self.client = _Client()
        self.calls = []

    def login(self):
        self.calls.append("login")
        if self.return_on_mfa:
            return "needs_mfa", {"ticket": "state-1", "cookies": ["a=b"]}
        self.display_name = "Ada"
        return None, None

    def resume_login(self, client_state, mfa_code):
        self.calls.append(("resume", client_state, mfa_code))
        self.display_name = "Ada"
        return None, None

    def connectapi(self, path):
        return {"displayName": self.display_name or "Ada"}


def _csrf(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match, html
    return match.group(1)


def _start(monkeypatch, garmin_cls):
    monkeypatch.setattr(login_server, "Garmin", garmin_cls)
    monkeypatch.setattr(login_server.webbrowser, "open", lambda url: None)
    monkeypatch.setattr(login_server, "USERS", {})
    box = {}

    def run():
        # Capture the URL from stderr by wrapping log_status.
        box["result"] = login_server.run("ada", timeout=5)

    # The server prints LOGIN_URL before it accepts connections. Patch the
    # announcer to record it and unblock the client.
    real_announce = login_server.announce_login_url

    def capture(url):
        real_announce(url)
        box["url"] = url
        box["ready"].set()

    box["ready"] = threading.Event()
    monkeypatch.setattr(login_server, "announce_login_url", capture)
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert box["ready"].wait(3), "login server did not start"
    box["thread"] = thread
    return box


def _post(url: str, form: dict) -> str:
    data = urllib.parse.urlencode(form).encode()
    request = urllib.request.Request(url, data=data, method="POST")
    # Follow redirects ourselves so a 302 still counts as the server handling it.
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            return None

    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=3) as response:
            return response.read().decode()
    except urllib.error.HTTPError as exc:
        location = exc.headers.get("Location", "")
        if exc.code in (302, 303) and location:
            if location.startswith("/"):
                parsed = urllib.parse.urlparse(url)
                location = f"{parsed.scheme}://{parsed.netloc}{location}"
            with opener.open(location, timeout=3) as response:
                return response.read().decode()
        raise


def test_mfa_login_saves_a_di_token(monkeypatch, tmp_path):
    monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
    monkeypatch.setattr(keychain, "_has_keychain", lambda: False)
    created = {}

    class Recording(_Garmin):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            created["client"] = self

    box = _start(monkeypatch, Recording)
    page = urllib.request.urlopen(box["url"], timeout=3).read().decode()
    base = box["url"].rsplit("/", 1)[0]
    _post(base + "/login", {
        "csrf": _csrf(page),
        "email": "ada@example.com",
        "password": "secret",
    })
    otp = urllib.request.urlopen(base + "/otp", timeout=3).read().decode()
    assert 'action="/otp"' in otp
    _post(base + "/otp", {"csrf": _csrf(otp), "otp": "123456"})
    box["thread"].join(3)

    client = created["client"]
    assert client.return_on_mfa is True
    assert client.email == "ada@example.com"
    assert client.calls[0] == "login"
    assert client.calls[1][0] == "resume"
    assert client.calls[1][1] == {"ticket": "state-1", "cookies": ["a=b"]}
    assert client.calls[1][2] == "123456"
    saved = keychain.load("ada")
    assert token_kind(saved) == "di"
    payload, display = _decode_blob(saved)
    assert json.loads(payload)["di_refresh_token"] == "refresh-token"
    assert display == "Ada"
    assert box["result"] is True


def _http(port: int, method: str, path: str, host: str, body: bytes | None = None, headers: dict | None = None):
    import http.client

    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    hdrs = {"Host": host}
    if headers:
        hdrs.update(headers)
    conn.request(method, path, body=body, headers=hdrs)
    response = conn.getresponse()
    payload = response.read()
    status = response.status
    location = response.getheader("Location")
    conn.close()
    return status, location, payload


def test_trycloudflare_host_can_load_and_submit_the_form(monkeypatch, tmp_path):
    """Quick Tunnel forwards Host: <random>.trycloudflare.com to localhost."""
    monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
    monkeypatch.setattr(keychain, "_has_keychain", lambda: False)

    class NoMfa(_Garmin):
        def login(self):
            self.display_name = "Ada"
            return None, None

    box = _start(monkeypatch, NoMfa)
    port = int(urllib.parse.urlparse(box["url"]).port)
    tunnel_host = "demo.trycloudflare.com"

    status, _, page = _http(port, "GET", "/login", tunnel_host)
    assert status == 200
    html = page.decode()
    assert 'action="/login"' in html
    assert "http://127.0.0.1" not in html

    form = urllib.parse.urlencode({
        "csrf": _csrf(html),
        "email": "ada@example.com",
        "password": "secret",
    }).encode()
    status, location, _ = _http(
        port,
        "POST",
        "/login",
        tunnel_host,
        body=form,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status in (302, 303)
    assert location == "/success"

    status, _, _ = _http(port, "GET", "/success", tunnel_host)
    assert status == 200
    box["thread"].join(3)
    assert box["result"] is True
    assert token_kind(keychain.load("ada")) == "di"


def test_unknown_host_header_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
    monkeypatch.setattr(keychain, "_has_keychain", lambda: False)
    box = _start(monkeypatch, _Garmin)
    port = int(urllib.parse.urlparse(box["url"]).port)
    status, _, body = _http(port, "GET", "/login", "evil.example")
    assert status == 403
    assert body == b"Forbidden"
    status, _, body = _http(port, "GET", "/login", "demo.trycloudflare.com.evil.example")
    assert status == 403
    assert body == b"Forbidden"
    # Unblock the login thread so the process does not linger.
    login_server._shutdown_event.set()
    box["thread"].join(3)


def test_login_without_mfa_still_saves(monkeypatch, tmp_path):
    monkeypatch.setattr(keychain, "_FILE_DIR", tmp_path)
    monkeypatch.setattr(keychain, "_has_keychain", lambda: False)

    class NoMfa(_Garmin):
        def login(self):
            self.display_name = "Ada"
            return None, None

    box = _start(monkeypatch, NoMfa)
    page = urllib.request.urlopen(box["url"], timeout=3).read().decode()
    base = box["url"].rsplit("/", 1)[0]
    _post(base + "/login", {
        "csrf": _csrf(page),
        "email": "ada@example.com",
        "password": "secret",
    })
    # Success page shuts the server down; open it if the POST stopped at the redirect.
    try:
        urllib.request.urlopen(base + "/success", timeout=3).read()
    except Exception:
        pass
    box["thread"].join(3)
    saved = keychain.load("ada")
    assert token_kind(saved) == "di"
    assert box["result"] is True
