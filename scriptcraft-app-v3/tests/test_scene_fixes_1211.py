#!/usr/bin/env python3
"""Four fixes of 2026-12-11. No network, no model call.

- A scene set to "No clip" gets no illustrated demo window.
- A city's star sits on its country's map (scene3d.js), and the builder is told so.
- No chapter number in the corner of a 3D scene and no "Chapter N" in its caption.
- A 3D thing must make sense without its label (no blank white box for an idea).

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_scene_fixes_1211.py
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "scriptcraft-app-v3"
sys.path.insert(0, str(APP))
import explainer_mockup as xm  # noqa: E402


def test_no_clip_means_no_demo_window():
    comp = {"slides": [{"id": "s1", "kind": "demo", "t0": 0, "t1": 8, "demo": "Screen capture of a page", "spoken": "x"},
                       {"id": "s2", "kind": "demo", "t0": 8, "t1": 16, "demo": "Another page", "spoken": "y"}]}
    assert [m["slide"] for m in xm.mockup_payloads(comp, [], {})] == ["s1", "s2"]
    assert [m["slide"] for m in xm.mockup_payloads(comp, [], {}, {"s1"})] == ["s2"]
    src = (APP / "explainer_video.py").read_text(encoding="utf-8")
    assert "no_clip=no_clip_slides(project)" in src                      # renders
    assert "no_clip=_xv.no_clip_slides(p)" in (APP / "web_gui.py").read_text(encoding="utf-8")   # the viewer


def test_star_sits_on_the_map():
    js = (APP / "static/explainer/scene3d.js").read_text(encoding="utf-8")
    assert "th.onMap = true" in js and "a.o.kind === 'star' && mapCountry(baseItem.o)" in js
    assert "kid.beside || kid.onMap ? 0" in js                           # it is not fanned off the map
    start = js.index("var MAP_CITIES = {")
    end = js.index("window.__s3dCityOnMap = cityOnMap;")
    code = js[start:end] + ("\nvar b = cityOnMap({label: 'Beijing'}, 0.5), m = cityOnMap({label: 'Moscow'}, 0), "
                            "u = cityOnMap({label: 'Springfield'}, 0.5);\n"
                            "console.log(JSON.stringify([b, m, u]));")
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    import json
    b, m, u = json.loads(out.stdout)
    assert b[0] > 0.1 and b[1] > 0.5            # Beijing: east and north on China's map
    assert m[0] < -0.3                          # Moscow: far west on Russia's map
    assert u == [0.2, 0.6]                      # a city the table does not know: on the map, toward its side
    rule = (APP / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert "a star ON the map" in rule


def test_no_chapter_number_or_label_in_3d():
    js = (APP / "static/explainer/scene3d.js").read_text(encoding="utf-8")
    assert "b.kind === 'chapter' && b.t0 <= t + 0.01) n++" not in js     # the corner number is never counted up
    src = (APP / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert 'strip_chapter_prefix(spec.get("kicker") or "")' in src


def test_things_make_sense():
    src = (APP / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert "A THING MUST MAKE SENSE WITHOUT ITS LABEL" in src
    assert "Never a clear, glass, acrylic, transparent or plain white thing" in src


def test_container_copy():
    for name in ("explainer_mockup.py", "explainer_scenes3d.py", "explainer_video.py", "explainer_articles.py",
                 "web_gui.py", "templates/index.html", "static/explainer/scene3d.js"):
        assert (APP / name).read_bytes() == (ROOT / "scriptcraft-app-v3-container" / name).read_bytes(), name


if __name__ == "__main__":
    test_no_clip_means_no_demo_window()
    test_star_sits_on_the_map()
    test_no_chapter_number_or_label_in_3d()
    test_things_make_sense()
    test_container_copy()
    print("PASS  no demo window on a No clip scene; a city's star on its map; no chapter number in 3D; things that make sense")
