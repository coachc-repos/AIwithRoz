"""A slide or a 2D scene the user revises stays 2D (user, 2026-12-05: "when I make a small edit with 'revise
with claude' and the scene is 2D don't render the 3D unless I ask it to re-render any scene from the scene card.
Give me the option to always").

Before: every revise of a flat slide ended with the 3D build of whatever had no 3D scene, so a slide the user had
just redrawn as a "2D scene" from its card was built in 3D in the same job. Now a revise of chosen slides leaves
them 2D (they get the pick "slide", so no later build takes them either); "3D scene" on the slide's card asks
for 3D; and a tick box, off unless ticked and remembered, builds revised slides in 3D as before.

No network and no Claude.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_revise_stays_2d.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="stay2d-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402

xv, s3d = ts.xv, ts.s3d

RAW = ('<section id="s01" data-at="markets moved by" data-kind="slide"><h1>A</h1></section>'
       '<section id="s02" data-at="the research bot" data-kind="scene"><svg viewBox="0 0 1920 1080"><rect width="9" height="9"/></svg></section>'
       '<section id="d1" data-at="then the index" data-kind="slide" data-demo="record the site"><h1>C</h1></section>'
       '<section id="s04" data-at="fund paid" data-kind="slide"><h1>D</h1></section>'
       '<section id="s05" data-at="too much" data-kind="slide"><h1>E</h1></section>')


def check_keep_flat() -> None:
    p = ts.FakeProject(RAW)
    p.data["film_look"] = "model-world"
    s3d.set_pick(p, "s04", "scene")                     # the user asked for this one in 3D on its card
    before = s3d.summary(p)
    assert {"s01", "s02", "s04", "s05"} <= set(before["missing"]) and before["ids"]["d1"] == "off", before["ids"]
    saved = p.saved
    # The revise changed s01, s02 (flat slides the build would take), d1 (a demo slide: not the build's) and s04.
    marked = s3d.keep_flat(p, ["s01", "s02", "d1", "s04", "nope"])
    assert marked == ["s01", "s02"] and p.saved == saved + 1, marked
    assert s3d.picks_of(p) == {"s01": "slide", "s02": "slide", "s04": "scene"}, s3d.picks_of(p)
    after = s3d.summary(p)
    # They are no longer waiting for the 3D build, now or after any later job; the others are as they were.
    assert after["ids"]["s01"] == "off" and after["ids"]["s02"] == "off", after["ids"]
    assert "s01" not in after["missing"] and "s02" not in after["missing"] and "s04" in after["missing"] and "s05" in after["missing"]
    assert s3d.keep_flat(p, ["s01", "s02"]) == [], "nothing to mark twice"
    # "3D scene" on the slide's card asks for it again.
    s3d.set_pick(p, "s02", "scene")
    assert "s02" in s3d.summary(p)["missing"]
    print("ok    a revised slide or 2D scene is marked to stay 2D: no 3D build takes it; the user's own 3D pick is kept, and the card can ask for 3D")


def check_route_and_page() -> None:
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        body = gui[gui.index("def explainer_revise(pid):"):gui.index("def explainer_revise(pid):") + 6000]
        flat = body[body.index("if flat_ids:"):]
        # After a revise of chosen slides: the 3D build only when asked, else the slides are kept 2D.
        asked = flat.index('if data.get("build3d"):')
        build = flat.index("_xv_3d_after_job(proj, client, status, cancel)")
        keep = flat.index("stay = _s3d.keep_flat(proj, changed)")
        assert asked < build < keep and "elif in3d:" in flat[build:keep], (asked, build, keep)
        assert flat.count("_xv_3d_after_job(") == 1, "no other 3D build after a slide's revise"
        # A whole-video rewrite still builds its 3D scenes (3D by default).
        assert "_xv_3d_after_job(proj, client, status, cancel, notes=feedback)" in body
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ('id="xvBuild3d" onchange="xvBuild3dSet(this.checked)"> Always build revised slides in 3D',
                       "build3d: _xvBuild3d() });", "localStorage.getItem('xvBuild3d') === '1'",
                       "localStorage.setItem('xvBuild3d', on ? '1' : '0')", "if (cb3) cb3.checked = _xvBuild3d();"):
            assert needle in html, (app, needle)
        # The card's own redraw (Scene type → 2D scene / Slide) never asks for the 3D build.
        card = html[html.index("async function xvSceneType(sel)"):html.index("async function xv3dPick(slide, pick)")]
        assert "build3d" not in card and "scope: 'slides', slides: [id]" in card
    for name in ("web_gui.py", "explainer_scenes3d.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the revise builds 3D only when 'Always build revised slides in 3D' is ticked (remembered); a whole-video rewrite still does")


def main() -> None:
    check_keep_flat()
    check_route_and_page()
    print("PASS  a revised 2D slide stays 2D")


if __name__ == "__main__":
    main()
