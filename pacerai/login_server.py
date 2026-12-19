"""
Local web login server for Garmin Connect authentication.

Opens a browser form on 127.0.0.1 (open it from a browser on this same machine)
→ handles password + optional OTP → saves tokens to the macOS Keychain, or to
~/.pacerai/garmin-<user>.token when Keychain is not available.

Usage:
    uv run pacerai --user me login --no-browser
"""

import http.server
import json
import os
import secrets
import socket
import sys
import threading
import urllib.parse
import webbrowser
from html import escape

from pacerai import keychain
from pacerai.auth import USERS, _encode_blob, log_status
from garminconnect import Garmin

# ─── State (single-session, so module-level is fine) ──────────────────────────

_state = {
    "status": "pending",   # pending | awaiting_mfa | done | error
    "error": None,
    "garmin": None,
    "client_state": None,
}
_shutdown_event = threading.Event()
_user: str = "me"
_csrf: str = ""
_MAX_POST_BYTES = 64 * 1024


# ─── HTML pages ───────────────────────────────────────────────────────────────

_CSS = """
* { box-sizing: border-box; margin: 0; padding: 0; }
body {
  font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, sans-serif;
  background: #f0f2f5; min-height: 100vh;
  display: flex; align-items: center; justify-content: center;
}
.card {
  background: #fff; border-radius: 14px; padding: 44px 40px;
  width: 100%; max-width: 400px;
  box-shadow: 0 4px 32px rgba(0,0,0,0.09);
}
.logo { text-align: center; margin-bottom: 32px; }
.logo h1 { font-size: 22px; color: #111; font-weight: 700; letter-spacing: -0.5px; }
.logo p  { color: #888; font-size: 13px; margin-top: 5px; }
.badge {
  background: #f6f8fa; border: 1px solid #e4e7eb; border-radius: 8px;
  padding: 11px 15px; margin-bottom: 26px;
  font-size: 13px; color: #555;
}
.badge strong { color: #111; }
.field { margin-bottom: 18px; }
label { display: block; font-size: 13px; font-weight: 500; color: #333; margin-bottom: 6px; }
input[type=password], input[type=text] {
  width: 100%; padding: 11px 14px;
  border: 1.5px solid #dde1e7; border-radius: 9px;
  font-size: 14px; outline: none; transition: border-color .15s;
  background: #fafbfc;
}
input:focus { border-color: #1DB954; background: #fff; }
.hint { font-size: 12px; color: #999; margin-top: 5px; }
button {
  width: 100%; padding: 13px; background: #1DB954; color: #fff;
  border: none; border-radius: 9px; font-size: 15px; font-weight: 600;
  cursor: pointer; margin-top: 8px; transition: background .15s;
}
button:hover  { background: #17a348; }
button:active { background: #148f3e; }
.error {
  background: #fff5f5; border: 1px solid #ffd0d0; color: #c53030;
  padding: 12px 14px; border-radius: 9px; margin-bottom: 20px; font-size: 13px;
}
.success {
  background: #f0fff4; border: 1px solid #9ae6b4; color: #276749;
  padding: 16px; border-radius: 9px; text-align: center; font-size: 14px;
}
.success h2 { font-size: 20px; margin-bottom: 8px; }
"""

def _csrf_field() -> str:
    return f'<input type="hidden" name="csrf" value="{escape(_csrf)}">'


def _page(body: str, extra_head: str = "") -> bytes:
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Garmin Login — Pacerai</title>
  <style>{_CSS}</style>
  {extra_head}
</head>
<body><div class="card">{body}</div></body>
</html>"""
    return html.encode()


def _login_page(error: str = None, prefill_email: str = "") -> bytes:
    cfg = USERS.get(_user)
    known_email = cfg["email"] if cfg else ""
    err_html = f'<div class="error">{escape(error)}</div>' if error else ""

    if known_email:
        # Known user — email is fixed, just ask for password
        email_field = f'<div class="badge">Logging in as <strong>{_user}</strong> · {escape(known_email)}</div>'
        email_input = f'<input type="hidden" name="email" value="{escape(known_email)}">'
    else:
        # New user — show email field
        email_field = f'<div class="badge">New profile: <strong>{_user}</strong></div>'
        email_input = f"""
          <div class="field">
            <label>Garmin Connect Email</label>
            <input type="text" name="email" autofocus placeholder="you@example.com"
                   value="{escape(prefill_email)}" required>
          </div>
        """

    autofocus = "" if not known_email else " autofocus"
    return _page(f"""
      <div class="logo">
        <h1>Pacerai</h1>
        <p>Sign in to Garmin Connect</p>
      </div>
      {email_field}
      {err_html}
      <form method="POST" action="/login">
        {_csrf_field()}
        {email_input}
        <div class="field">
          <label>Password</label>
          <input type="password" name="password"{autofocus} placeholder="Garmin Connect password" required>
        </div>
        <button type="submit">Sign In</button>
      </form>
    """)


def _otp_page(error: str = None) -> bytes:
    err_html = f'<div class="error">{escape(error)}</div>' if error else ""
    return _page(f"""
      <div class="logo">
        <h1>Two-Factor Auth</h1>
        <p>Check your email or authenticator app</p>
      </div>
      {err_html}
      <form method="POST" action="/otp">
        {_csrf_field()}
        <div class="field">
          <label>One-Time Code</label>
          <input type="text" name="otp" autofocus placeholder="6-digit code"
                 inputmode="numeric" pattern="[0-9]{{4,8}}" maxlength="8" required>
          <div class="hint">Sent to your email or generated by your authenticator app</div>
        </div>
        <button type="submit">Verify</button>
      </form>
    """)


def _success_page() -> bytes:
    return _page(
        """
        <div class="logo"><h1>Pacerai</h1></div>
        <div class="success">
          <h2>Logged in!</h2>
          <p>Tokens saved on this machine.<br>You can close this tab.</p>
        </div>
        """,
        extra_head='<script>setTimeout(()=>window.close(),2500)</script>',
    )


# ─── Request handler ──────────────────────────────────────────────────────────

class _Handler(http.server.BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        pass  # suppress request logs

    def _request_hostname(self) -> str:
        host = (self.headers.get("Host") or "").split("%")[0]
        return host.rsplit(":", 1)[0].strip("[]").lower()

    def _is_allowed_host(self) -> bool:
        """Allow loopback Hosts, plus Cloudflare Quick Tunnel public Hosts.

        cloudflared forwards the browser Host (`<random>.trycloudflare.com`)
        to this localhost server. Other Host values stay rejected so a
        DNS-rebinding page cannot submit the form.
        """
        hostname = self._request_hostname()
        if hostname in {"127.0.0.1", "localhost", "::1"}:
            return True
        return hostname.endswith(".trycloudflare.com") and hostname != ".trycloudflare.com"

    def _send(self, body: bytes, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _redirect(self, path: str):
        self.send_response(302)
        self.send_header("Location", path)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _parse_post(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            self._send(b"Bad request", 400)
            return None
        if length < 0 or length > _MAX_POST_BYTES:
            self._send(b"Payload too large", 413)
            return None
        raw = self.rfile.read(length).decode()
        return {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}

    def _valid_csrf(self, data: dict) -> bool:
        got = data.get("csrf", "")
        return bool(_csrf) and secrets.compare_digest(got, _csrf)

    def do_GET(self):
        if not self._is_allowed_host():
            self._send(b"Forbidden", 403)
            return
        path = urllib.parse.urlparse(self.path).path
        if path in ("/", "/login"):
            self._send(_login_page())
        elif path == "/otp":
            if _state["status"] != "awaiting_mfa":
                self._redirect("/login")
            else:
                self._send(_otp_page())
        elif path == "/success":
            self._send(_success_page())
            threading.Thread(target=_shutdown_event.set, daemon=True).start()
        else:
            self._send(b"Not found", 404)

    def do_POST(self):
        if not self._is_allowed_host():
            self._send(b"Forbidden", 403)
            return
        path = urllib.parse.urlparse(self.path).path
        data = self._parse_post()
        if data is None:
            return
        if not self._valid_csrf(data):
            self._send(_login_page(error="Session expired. Reload the page and try again."), 403)
            return

        if path == "/login":
            password = data.get("password", "")
            cfg = USERS.get(_user)
            email = cfg["email"] if cfg else data.get("email", "").strip()
            if not email:
                self._send(_login_page(error="Email is required."))
                return
            try:
                # garminconnect 0.3 logs in through Garmin's mobile SSO and
                # chooses its own client fingerprint. return_on_mfa hands the
                # one-time code back to this form instead of prompting on stdin.
                g = Garmin(email, password, return_on_mfa=True)
                result, client_state = g.login()
                if result == "needs_mfa":
                    _state["status"] = "awaiting_mfa"
                    _state["garmin"] = g
                    _state["client_state"] = client_state
                    self._redirect("/otp")
                else:
                    _finalise(g)
                    self._redirect("/success")
            except Exception as e:
                msg = str(e)
                if "422" in msg:
                    msg = "Garmin returned 422 — try again in a few minutes. If it persists, check that you can log in at connect.garmin.com and accept any pending terms."
                elif "429" in msg or "427" in msg or "too many" in msg.lower():
                    msg = "Garmin is rate-limiting login attempts. Wait 5–10 minutes and try again."
                elif "invalid" in msg.lower() or "incorrect" in msg.lower() or "401" in msg:
                    msg = "Incorrect email or password. Please try again."
                else:
                    msg = "Login failed. Please try again."
                self._send(_login_page(error=msg, prefill_email=email))

        elif path == "/otp":
            if _state["status"] != "awaiting_mfa":
                self._redirect("/login")
                return
            otp = data.get("otp", "").strip()
            try:
                g = _state["garmin"]
                g.resume_login(client_state=_state["client_state"], mfa_code=otp)
                _finalise(g)
                self._redirect("/success")
            except Exception as e:
                msg = str(e)
                if "invalid" in msg.lower() or "incorrect" in msg.lower():
                    msg = "Invalid code. Please try again."
                else:
                    msg = "Verification failed. Please try again."
                self._send(_otp_page(error=msg))

        else:
            self._send(b"Not found", 404)


def _finalise(g: Garmin):
    """Save the 0.3 DI token dump and display name, then mark login done."""
    display_name = getattr(g, "display_name", None) or ""
    if not display_name:
        try:
            prof = g.connectapi("/userprofile-service/socialProfile")
            if isinstance(prof, dict):
                display_name = prof.get("displayName") or ""
                g.display_name = display_name
        except Exception:
            pass
    blob = _encode_blob(g.client.dumps(), display_name)
    keychain.save(_user, blob)
    _state["status"] = "done"
    _state["garmin"] = g


# ─── Entry point ──────────────────────────────────────────────────────────────

def announce_login_url(url: str) -> None:
    """Always print the machine-readable URL, even under --quiet."""
    print(f"LOGIN_URL={url}", file=sys.stderr, flush=True)


def run(
    user: str = "me",
    timeout: int = 300,
    *,
    open_browser: bool = True,
    port: int | None = None,
):
    """Start the login server, optionally open a browser, block until done or timeout."""
    global _user, _shutdown_event, _csrf
    _user = user
    _csrf = secrets.token_urlsafe(32)
    _state.update({
        "status": "pending",
        "error": None,
        "garmin": None,
        "client_state": None,
    })
    _shutdown_event = threading.Event()  # reset for re-use

    if timeout is None or int(timeout) <= 0:
        raise ValueError("timeout must be a positive number of seconds")
    timeout = int(timeout)

    if port is None:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
    else:
        port = int(port)
        if port < 1 or port > 65535:
            raise ValueError("port must be between 1 and 65535")

    server = http.server.HTTPServer(("127.0.0.1", port), _Handler)
    server.timeout = 1  # allow periodic checks

    url = f"http://127.0.0.1:{port}/login"
    announce_login_url(url)
    log_status(f"Open {url} in a browser on this same machine. It is not reachable remotely.")
    if open_browser:
        webbrowser.open(url)

    deadline = __import__("time").time() + timeout
    while not _shutdown_event.is_set():
        if __import__("time").time() > deadline:
            log_status("Login timed out.")
            break
        server.handle_request()

    server.server_close()
    return _state["status"] == "done"
