"""2026-12-09 fixes: click sounds off per slide ("remove the sound effects for this slide"; "revise with claude
rarely works e.g. ... no sound changes"), the preview loads again when a new slide's presenter clip is replaced
("I updated the presenter clip in the subscribe scene and it is frozen"), and the product logo upload on the
scene's own card ("for code assistant please let me upload a logo").

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_slide_sfx_and_faces.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="slide-sfx-"))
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

TITLE = "Slide sounds test"


def check_lever() -> None:
    p = tv.make_project(_TMP / "p1" / "explainer" / xv.new_project_id(), TITLE)
    slides = p.compile()["slides"]
    sid = next(m["id"] for m in slides if m.get("kind") not in ("intro", "end", "video"))
    assert p.compile().get("sfx_off") == []
    assert xv.set_slide_sfx(p, [sid], False) == [sid] and xv.slide_sfx_off_of(p.data) == [sid]
    comp = p.compile()
    m = next(x for x in comp["slides"] if x["id"] == sid)
    assert comp["sfx_off"] == [{"id": sid, "t0": round(m["t0"], 3), "t1": round(m["t1"], 3)}], comp["sfx_off"]
    assert xv.set_slide_sfx(p, [sid], True) == [] and p.compile()["sfx_off"] == []
    print("ok    click sounds go off and on per slide, and the compiled page is told where")


def check_route(web_gui) -> None:
    root = _TMP / "gui"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    web_gui._eleven_key = lambda: ""
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, TITLE)
    sid = next(m["id"] for m in p.compile()["slides"] if m.get("kind") not in ("intro", "end", "video"))
    c = web_gui.app.test_client()
    d = c.post(f"/api/explainer/{pid}/slide-sfx", json={"title": TITLE, "slides": [sid], "on": False}).get_json()
    assert d["success"] and d["slide_sfx_off"] == [sid], d.get("error")
    d = c.post(f"/api/explainer/{pid}/slide-sfx", json={"title": TITLE, "slides": [sid], "on": True}).get_json()
    assert d["success"] and d["slide_sfx_off"] == []
    assert c.post(f"/api/explainer/{pid}/slide-sfx", json={"title": TITLE, "slides": ["nope"]}).status_code == 400
    print("ok    the route turns a slide's click sounds off and on without a Claude call")


def check_sources() -> None:
    for app in APPS:
        base = ROOT / app
        js = (base / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "var quiet = CFG.sfx_off || [];" in js, app
        py = (base / "explainer_video.py").read_text(encoding="utf-8")
        assert 'data-sfx=\\"off\\" on its <section>' in py and '"sfx_off": compiled.get("sfx_off") or [],' in py, app
        gui = (base / "web_gui.py").read_text(encoding="utf-8")
        assert '"host_file": (rec.get("host") or {}).get("file") or "",' in gui, app
        page = (base / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvSfxCell(m, running)", "function _xvProductCell(m, running)", "s.slide_spots, s.slide_sfx_off, s.inserts,",
                       "_xvProductCell(m, running), _xvGrainCell(m, running), _xvSfxCell(m, running),"):
            assert needle in page, (app, needle)
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/runtime.js", "static/explainer/scene3d.js",
                 "explainer_scenes3d.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the page filters the quiet slides, Revise is told the sound lever, a replaced presenter clip reloads the preview")


if __name__ == "__main__":
    check_lever()
    import web_gui  # noqa: E402
    check_route(web_gui)
    check_sources()
    print("PASS  click sounds per slide; presenter clip reload; product logo on the card")
