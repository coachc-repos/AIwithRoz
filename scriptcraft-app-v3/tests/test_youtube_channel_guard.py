"""The podcast app works only on its own YouTube channel (the creator, 2026-12-24: the publish dialog listed the
family channel's playlists and an episode was uploaded there, private, because the sign-in was that channel's).

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_youtube_channel_guard.py

No network: a stand-in YouTube service answers channels().list(mine=True).
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "scriptcraft-app-v3"
sys.path.insert(0, str(APP))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ.pop("SCRIPTCRAFT_YOUTUBE_CHANNEL", None)
import youtube_publisher as yp  # noqa: E402


class _Svc:
    def __init__(self, title, handle):
        self.title, self.handle, self.calls = title, handle, 0

    def channels(self):
        svc = self

        class _C:
            def list(self, **kw):
                assert kw.get("mine") is True

                class _R:
                    def execute(self_inner):
                        svc.calls += 1
                        return {"items": [{"id": "UC1", "snippet": {"title": svc.title, "customUrl": svc.handle}}]}
                return _R()
        return _C()


def main():
    tmp = Path(tempfile.mkdtemp())
    yp.TOKEN_PATH = tmp / "youtube_token.json"
    yp.TOKEN_PATH.write_text("{}")
    want = yp.expected_channel()
    assert want == {"name": "AI with Roz", "handle": "@AIwithRozChannel"}, want
    # the right channel, by name or by handle; asked once a sign-in
    ok = _Svc("AI with Roz", "@aiwithrozchannel")
    assert yp.check_channel(ok)["title"] == "AI with Roz" and yp.check_channel(ok) and ok.calls == 1
    assert yp.channel_matches("AI With  Roz", "") and yp.channel_matches("Roz renamed", "@AIwithRozChannel")
    # another channel: refused, with its name and the way out in the message
    yp.TOKEN_PATH.write_text('{"x": 1}')            # (a new sign-in: asked again)
    try:
        yp.check_channel(_Svc("Thilmany Family", "@linedrivecompany"))
        raise AssertionError("the family channel was not refused")
    except yp.WrongChannel as e:
        assert e.title == "Thilmany Family" and e.handle == "@linedrivecompany" and e.want == "AI with Roz"
        assert "Sign in as AI with Roz" in str(e) and "Nothing was read or uploaded" in str(e)
        assert isinstance(e, PermissionError)
    # every service the publisher builds is checked
    src = (APP / "youtube_publisher.py").read_text(encoding="utf-8")
    assert "    check_channel(service)          # (never this app's work on another channel)" in src
    assert 'prompt="select_account consent"' in src and "christian.thilmany" not in src
    # set aside, not deleted
    assert yp.forget_sign_in() and not yp.TOKEN_PATH.exists() and (tmp / "youtube_token.previous.json").exists()
    assert yp.forget_sign_in() is False
    assert yp.signed_in_channel() is None
    # the override (an empty one turns the check off)
    os.environ["SCRIPTCRAFT_YOUTUBE_CHANNEL"] = ""
    assert yp.channel_matches("Thilmany Family", "")
    os.environ.pop("SCRIPTCRAFT_YOUTUBE_CHANNEL")
    gui = (APP / "web_gui.py").read_text(encoding="utf-8")
    page = (APP / "templates" / "index.html").read_text(encoding="utf-8")
    assert '"wrong_channel": True' in gui and '"/api/youtube/sign-in-again"' in gui and '"channel": yp.signed_in_channel()' in gui
    assert "async function ytSignInAgain()" in page and "if (j.wrong_channel) {" in page and "christian.thilmany" not in page
    for name in ("youtube_publisher.py", "web_gui.py", "templates/index.html"):      # (the cloud copy has no publisher file)
        other = ROOT / "scriptcraft-app-v3-container" / name
        if other.exists():
            assert (APP / name).read_bytes() == other.read_bytes(), name
    print("PASS  the podcast app lists, uploads and changes only on the AI with Roz channel")


if __name__ == "__main__":
    main()
