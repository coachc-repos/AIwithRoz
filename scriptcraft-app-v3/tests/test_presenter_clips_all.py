"""All presenter clips in one run (user, 2026-12-08: "if the subscribe scene has a presenter clips just add that to
the presenter clips total so I can just render all presenter clips at once. Anytime I add or remove a presenter
clips it should just add or delete the from the presenter clips count"). The new slides that show the presenter
(the subscribe slide too) count with the narration's stretches and are made by the same button.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_presenter_clips_all.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="presenter-all-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", str(_TMP / "channel"))
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

TITLE = "Presenter clips test"


def check_todo(web_gui) -> None:
    recs = [{"id": "vi_sub", "kind": "slide", "role": "subscribe", "host": {"layout": "right"}, "talk": {"seconds": 6.24}},
            {"id": "vi_made", "kind": "slide", "host": {"layout": "left"}, "talk": {"seconds": 4.0}},
            {"id": "vi_novoice", "kind": "slide", "host": {"layout": "left"}, "talk": {}},
            {"id": "vi_nohost", "kind": "slide", "host": {}, "talk": {"seconds": 3.0}},
            {"id": "vi_video", "kind": "video", "host": {"layout": "left"}}]
    keep = (xv.inserts_of, xv._talk_ready, xv.insert_host_ready)
    xv.inserts_of = lambda data: recs
    xv._talk_ready = lambda p, rec: bool((rec.get("talk") or {}).get("seconds"))
    xv.insert_host_ready = lambda p, rec: {"file": "x.mp4"} if rec["id"] == "vi_made" else None
    try:
        got = web_gui._xv_newslide_host_todo(type("P", (), {"data": {}})())
    finally:
        xv.inserts_of, xv._talk_ready, xv.insert_host_ready = keep
    assert got == [{"id": "vi_sub", "role": "subscribe", "seconds": 6.2}], got
    print("ok    a new slide counts when it shows the presenter, has its voice and has no clip of her yet")


def check_route(web_gui) -> None:
    root = _TMP / "gui"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, TITLE)
    p.presenter = lambda: {"source": "heygen"}
    p.missing = lambda compiled: []
    todo = [{"id": "vi_sub", "role": "subscribe", "seconds": 6.2}]
    made, ran = [], {}
    web_gui._xv_newslide_host_todo = lambda proj: list(todo)
    web_gui._heygen_key = lambda: "k" * 20
    web_gui._xv_state = lambda proj: {}          # (the stand-in presenter above is not a real one)
    web_gui._heygen_template_avatar = lambda key, tid, engine=None: {"template_name": "T", "avatar_name": "A"}
    web_gui._xv_newslide_host_clip = lambda proj, iid, *a, **k: made.append(iid) or 6.2
    web_gui._xv_make_clips = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no narration stretch: not called"))

    def start_job(proj, kind, job, log):
        ran["kind"] = kind
        ran["result"] = job(proj, threading.Event(), lambda *a, **k: None)
        return True
    keep = xv.start_job
    xv.start_job = start_job
    try:
        c = web_gui.app.test_client()
        url = f"/api/explainer/{pid}/heygen-make"
        q = c.post(url, json={"title": TITLE}).get_json()
        assert q["success"] and q["quote"]["clips"] == 1 and q["quote"]["spans"] == [] and q["quote"]["seconds"] == 6.2, q
        assert q["quote"]["new_slides"] == todo
        # No ElevenLabs MP3 is needed when only a new slide's clip is made (it has its own voice).
        r = c.post(url, json={"title": TITLE, "confirm": True, "template_id": "tpl_123456", "resolution": "1080p"})
        assert r.status_code == 200 and made == ["vi_sub"] and ran["kind"] == "heygen", (r.status_code, r.get_data(as_text=True)[-600:], made)
        assert "1 of 1 new-slide presenter clip(s) made" in ran["result"]["message"], ran["result"]
        # Nothing to make: refused.
        todo.clear()
        r = c.post(url, json={"title": TITLE, "confirm": True, "template_id": "tpl_123456"})
        assert r.status_code == 400 and c.post(url, json={"title": TITLE}).get_json()["quote"]["clips"] == 0
    finally:
        xv.start_job = keep
    print("ok    one run makes the new slide's presenter clip with the rest; the count and the seconds include it")


def check_page() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        panel = html[html.index("function _xvMakePanel(h, running)"):html.index("async function _xvMkLoad()")]
        for needle in ("const more = waiting.filter(v => v.talk_seconds)", "const total = spans.length + more.length;",
                       "'>🎬 Make ' + total + ' HeyGen clip(s)</button>'", "the subscribe slide", "clip(s) in all, "):
            assert needle in panel, (app, needle)
        assert "const extra = qq.new_slides || [], count = qq.spans.length + extra.length;" in html, app
    for name in ("web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the Presenter tab's count and its button include the new slides; the container has the same code")


if __name__ == "__main__":
    import web_gui
    check_todo(web_gui)
    check_route(web_gui)
    check_page()
    print("PASS  all presenter clips are counted and made in one run")
