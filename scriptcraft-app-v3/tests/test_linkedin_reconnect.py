"""🔗 Reconnect LinkedIn: a new member token without editing .env.

LinkedIn member tokens last about 60 days. When one expires, posting answers
401 EXPIRED_ACCESS_TOKEN. The composer now offers 🔗 Reconnect LinkedIn: the
browser signs in on LinkedIn (OAuth authorization code), the GUI trades the
code for a token and saves it like a key from the API Keys dialog.

LinkedIn is faked here (no network, no real keys):

    python scriptcraft-app-v3/tests/test_linkedin_reconnect.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
SETTINGS = Path(tempfile.mkdtemp(prefix="li-settings-")) / "settings.json"
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(SETTINGS)
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))


class Reply:
    def __init__(self, status: int, body, headers=None):
        self.status_code = status
        self._body = body
        self.text = body if isinstance(body, str) else json.dumps(body)
        self.content = self.text.encode()
        self.headers = headers or {}

    def json(self):
        return self._body if not isinstance(self._body, str) else json.loads(self._body)


def main() -> None:
    sys.path.insert(0, str(ROOT / APPS[0]))
    import web_gui

    calls = []

    def fake_post(url, data=None, json=None, headers=None, timeout=None):
        calls.append((url, data, json))
        if url.endswith("/oauth/v2/accessToken"):
            assert data["grant_type"] == "authorization_code" and data["code"] == "the-code", data
            assert data["redirect_uri"] == "http://localhost/api/linkedin/callback", data
            return Reply(200, {"access_token": "NEW-TOKEN-123456", "expires_in": 5184000,
                               "scope": "openid,profile,w_member_social"})
        if url.endswith("/oauth/v2/introspectToken"):
            return Reply(200, {"active": False, "status": "expired", "expires_at": int(time.time()) - 86400})
        if url.endswith("/rest/posts"):
            return Reply(401, {"status": 401, "serviceErrorCode": 65602, "code": "EXPIRED_ACCESS_TOKEN",
                               "message": "The token used in the request has expired"})
        raise AssertionError(url)

    web_gui.requests.post = fake_post
    import requests
    requests.post = fake_post
    os.environ["LINKEDIN_CLIENT_ID"] = "client-id"
    os.environ["LINKEDIN_CLIENT_SECRET"] = "client-secret"
    os.environ["LINKEDIN_ACCESS_TOKEN"] = "OLD-EXPIRED-TOKEN"
    os.environ["LINKEDIN_AUTHOR_URN"] = "urn:li:person:abc"
    os.environ.pop("LINKEDIN_REDIRECT_URI", None)
    client = web_gui.app.test_client()

    # The old .env token: LinkedIn says it expired, so Post is off and Reconnect is offered.
    st = client.get("/api/linkedin/status").get_json()
    assert st["configured"] and st["expired"] is True and st["can_reconnect"], st
    assert st["redirect_uri"] == "http://localhost/api/linkedin/callback", st

    # Posting with it gives the plain reconnect message, not the raw 401 body.
    res = client.post("/api/linkedin/post", json={"text": "Hello"})
    body = res.get_json()
    assert res.status_code == 401 and body["reconnect"] and "Reconnect LinkedIn" in body["error"], body
    assert "expired" in body["error"]

    # Reconnect: off to LinkedIn's sign-in with the app's client ID and the callback URL.
    res = client.get("/api/linkedin/connect")
    assert res.status_code == 302, res.status_code
    loc = urllib.parse.urlparse(res.headers["Location"])
    q = dict(urllib.parse.parse_qsl(loc.query))
    assert loc.netloc == "www.linkedin.com" and loc.path == "/oauth/v2/authorization", loc
    assert q["client_id"] == "client-id" and q["response_type"] == "code" and q["state"], q
    assert q["scope"] == "openid profile w_member_social", q
    assert "client-secret" not in res.headers["Location"]

    # A made-up or reused state is refused; nothing is saved.
    res = client.get("/api/linkedin/callback?code=x&state=not-ours")
    assert res.status_code == 400 and b"old or was already used" in res.data
    res = client.get("/api/linkedin/callback?error=user_cancelled_login&error_description=The+user+cancelled")
    assert res.status_code == 400 and b"The user cancelled" in res.data
    assert not SETTINGS.exists() or "linkedin_access_token" not in json.loads(SETTINGS.read_text())

    # LinkedIn comes back with a code: traded for a token, saved, used at once.
    res = client.get(f"/api/linkedin/callback?code=the-code&state={q['state']}")
    assert res.status_code == 200 and b"LinkedIn connected" in res.data, res.data[:300]
    assert b"NEW-TOKEN" not in res.data                       # the token never reaches the page
    saved = json.loads(SETTINGS.read_text())
    assert saved["linkedin_access_token"] == "NEW-TOKEN-123456"
    assert abs(saved["linkedin_token_expires_at"] - (time.time() + 5184000)) < 60
    assert os.environ["LINKEDIN_ACCESS_TOKEN"] == "NEW-TOKEN-123456"
    res = client.get(f"/api/linkedin/callback?code=the-code&state={q['state']}")
    assert res.status_code == 400                             # the state works once

    st = client.get("/api/linkedin/status").get_json()
    assert st["configured"] and st["expired"] is False and st["days_left"] in (59, 60), st
    assert st["connected_at"], st
    introspects = [c for c in calls if c[0].endswith("introspectToken")]
    assert len(introspects) == 1, introspects               # the saved expiry is used; no new lookup

    # At the next start the saved token wins over the expired .env one.
    os.environ["LINKEDIN_ACCESS_TOKEN"] = "OLD-EXPIRED-TOKEN"
    web_gui._hydrate_env_from_settings()
    assert os.environ["LINKEDIN_ACCESS_TOKEN"] == "NEW-TOKEN-123456"

    # From another computer on the network (no APP_AUTH_TOKEN), sign-in is refused.
    if not web_gui.APP_AUTH_TOKEN:
        res = client.get("/api/linkedin/connect", environ_base={"REMOTE_ADDR": "10.0.0.50"})
        assert res.status_code == 403
        res = client.get("/api/linkedin/callback?code=a&state=b", environ_base={"REMOTE_ADDR": "10.0.0.50"})
        assert res.status_code == 403
        st = client.get("/api/linkedin/status", environ_base={"REMOTE_ADDR": "10.0.0.50"}).get_json()
        assert st["can_reconnect"] is False

    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert 'id="liReconnectBtn"' in html and "async function reconnectLinkedIn(" in html
        assert "async function refreshLinkedInStatus(" in html and "if (data.reconnect)" in html
        assert "Authorized redirect URLs" in html
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '"/api/linkedin/connect"' in gui and '"/api/linkedin/callback"' in gui
        assert '"linkedin_access_token": "LINKEDIN_ACCESS_TOKEN"' in gui
    print("PASS  LinkedIn reconnect: sign-in, token saved over the expired one, plain 401 message")


if __name__ == "__main__":
    main()
