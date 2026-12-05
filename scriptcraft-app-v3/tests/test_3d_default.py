"""3D by default (user, 2026-12-04): "Moving forward, I want to make all scenes by default 3D unless it's
truly clear that it should be a slide or potentially a 2D scene. I prefer to lean on 3D, given that we now
have frames, a movie screen, and things like that to put two-dimensional objects in."

Checks: a NEW video starts in the Model world look (the setup picker starts on it and sends it), while a
video made before keeps its own look; after a build, an extension, a new take or a whole-video rewrite in a
3D look, the sections with no 3D scene are built in the same job (a revise of chosen slides builds them only
when the user ticks "Always build revised slides in 3D": tests/test_revise_stays_2d.py); in Model world every kind of section is 3D on
Auto except a demo, a quote read word for word and a photo slide; the writer is told to keep a slide only
when it is plainly the right form. No network and no Claude.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_3d_default.py
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="default3d-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402

xv, s3d = ts.xv, ts.s3d


def main() -> None:
    assert xv.FILM_LOOK_NEW == "model-world" and xv.FILM_LOOK_NEW in xv.THREE_LOOKS
    assert xv.film_look_key(None, None) == xv.FILM_LOOK_DEFAULT == "waves", "a video made before, with no look saved, stays as it was"
    assert xv.film_look_key(None, "tilt") == "tilt" and xv.film_look_key(xv.FILM_LOOK_NEW) == "model-world"
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    # The setup picker starts on it and always sends its value; a caller that names no look gets the plain default.
    assert 'film_look = _xv.film_look_key(data.get("film_look"))' in gui
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    pick = ui[ui.index('<select id="xvSetupLook"'):]
    pick = pick[:pick.index("</select>")]
    assert re.findall(r'<option value="([^"]+)" selected>', pick) == [xv.FILM_LOOK_NEW], "the setup picker starts on Model world"
    assert "{}).value || 'model-world'," in ui
    # The 3D scenes are built in the same job as the slides, and follow a whole-video rewrite (a revise of chosen
    # slides: only when asked, since 2026-12-05).
    assert 'def _xv_3d_after_job(proj, client, status=None, cancel=None, notes: str = "") -> None:' in gui
    assert gui.count("_xv_3d_after_job(") >= 6, "after a build, an extension, a new take, a whole rewrite and (when asked) a slide rewrite"
    body = gui[gui.index("def _xv_3d_after_job("):gui.index("def _xv_subscribe_after_job(")]
    for needle in ("_xv.project_look(proj) not in _xv.THREE_LOOKS", 'len(info.get("missing") or []) + len(info.get("stale") or [])',
                   "_s3d.make_scenes_3d(proj, client, cancel, status or (lambda *a, **k: None), _xv_log, notes=notes)", "except Exception as e:"):
        assert needle in body, needle
    # In Model world every kind of section is 3D on Auto, except a demo, a quote and a photo slide.
    raw = ('<section id="h1" data-at="markets moved by" data-kind="hook-card"><h1>A</h1></section>'
           '<section id="c1" data-at="the research bot" data-kind="chapter"><h1>B</h1></section>'
           '<section id="p1" data-at="then the index" data-kind="slide" data-host="right-half"><h1>C</h1></section>'
           '<section id="d1" data-at="fund paid" data-kind="slide" data-demo="a demo"><h1>D</h1></section>')
    p = ts.FakeProject(raw)
    p.data["film_look"] = "model-world"
    rows = {s["id"]: auto for s, _kind, auto in s3d._section_rows(p)}
    assert rows == {"h1": True, "c1": True, "p1": True, "d1": False}, rows
    ref = s3d._reference("model-world")
    for needle in ("3D BY DEFAULT", "Keep a slide ONLY when it is plainly the right form", "When in doubt, build it in 3D.",
                   "on the movie screen while the scene plays"):
        assert needle in ref, needle
    assert "3D BY DEFAULT" not in s3d._reference("tabletop"), "the other looks keep their own rules"
    for name in ("web_gui.py", "explainer_styles.py", "explainer_video.py", "explainer_scenes3d.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    a new video starts in Model world (an older one keeps its look); its 3D scenes are built with its slides "
          "and follow a whole rewrite; every kind of section is 3D on Auto but a demo, a quote and a photo slide; the writer "
          "keeps a slide only when it is plainly the right form")
    print("PASS  3D by default")


if __name__ == "__main__":
    main()
