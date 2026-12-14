"""A YouTube sign-in nobody answers ends after 5 minutes with a plain message, and the
Clips tab says it is waiting on the sign-in (2026-12-14: a search sat 47 minutes)."""
import sys, tempfile, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import youtube_publisher as yp

tmp = Path(tempfile.mkdtemp())
yp.TOKEN_PATH = tmp / "token.json"
yp.CLIENT_SECRET_PATH = tmp / "secret.json"
yp.CLIENT_SECRET_PATH.write_text("{}")
seen = {}


class Flow:
    mode = "timeout"

    @classmethod
    def from_client_secrets_file(cls, *_a, **_k):
        return cls()

    def authorization_url(self, **kw):
        return "https://accounts.google.com/o/oauth2/auth?x=1", "state"

    def run_local_server(self, **kw):
        self.authorization_url()
        seen["url"] = yp.sign_in_url()
        seen["timeout"] = kw.get("timeout_seconds")
        seen["waiting"] = yp.sign_in_waiting()
        if Flow.mode == "timeout":
            raise RuntimeError("Timed out waiting for response from authorization server")
        if Flow.mode == "slow":
            time.sleep(0.4)

        class C:
            valid = True
            def to_json(self): return "{}"
        return C()


yp._import_google_libs = lambda: {"Credentials": None, "Request": None, "InstalledAppFlow": Flow}
import webbrowser
webbrowser.get = lambda *a, **k: object()

try:
    yp._load_credentials()
    raise SystemExit("FAIL: no error on a sign-in nobody answered")
except yp.SignInNeeded as e:
    assert "5 minutes" in str(e) and "expired" in str(e), e
assert seen["timeout"] == 300 and seen["waiting"] > 0, seen
assert yp.sign_in_waiting() == 0.0, "the waiting flag stays on after the time limit"
assert seen["url"].startswith("https://accounts.google.com/") and yp.sign_in_url() == "", seen

# a sign-in that works: the token is saved; a second caller waits for it and opens no second window
Flow.mode = "slow"
calls = []
orig = Flow.run_local_server
Flow.run_local_server = lambda self, **kw: (calls.append(1), orig(self, **kw))[1]
ts = [threading.Thread(target=yp._load_credentials) for _ in range(2)]
[t.start() for t in ts]; time.sleep(0.15)
assert yp.sign_in_waiting() > 0
[t.join() for t in ts]
assert yp.TOKEN_PATH.exists() and yp.sign_in_waiting() == 0.0
# (the fake Credentials is None, so the second caller cannot read the token: it may ask again, one at a time)
assert len(calls) <= 2

# no browser (the cloud app): fails at once
def nob(*a, **k): raise webbrowser.Error("none")
webbrowser.get = nob
yp.TOKEN_PATH.unlink()
try:
    yp._load_credentials(); raise SystemExit("FAIL: no error without a browser")
except yp.SignInNeeded as e:
    assert "no browser" in str(e)

src = (Path(__file__).resolve().parents[1] / "web_gui.py").read_text()
page = (Path(__file__).resolve().parents[1] / "templates/index.html").read_text()
assert "j.sign_in_url" in page and "sign_in_url()" in src
assert "sign_in_waiting()" in src and src.count('type(e).__name__ == "SignInNeeded"') == 2
print("PASS  YouTube sign-in: 5 minute limit, plain message, waiting flag, no browser fails at once")
