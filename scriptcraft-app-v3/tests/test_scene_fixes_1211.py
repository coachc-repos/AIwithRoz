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


def test_mix_the_forms():
    """A 3D scene that repeats its neighbours plays as its slide (user: "if the 3D scene is nearly
    identical to the scene before, after or earlier/later in the video mix it up")."""
    import threading
    import explainer_scenes3d as s3

    def obj(*names):
        return {"objects": [{"kind": "model", "text": n} for n in names], "place": "room"}

    class P:
        lock = threading.RLock()
        saved = 0
        data = {"scenes3d": {
            "s1": {"spec": obj("a desk", "a lamp")},
            "s2": {"spec": obj("a desk", "a lamp", "a phone")},                 # one new thing: nearly the same
            "s3": {"spec": obj("a desk", "a lamp", "a phone", "a map", "a globe")},
            "s4": {"spec": obj("a desk", "a map", "a globe", "a clock", "a safe")},
            "s5": {"spec": obj("a safe", "a clock", "a ladder", "a crate of files")},
            "s6": {"spec": obj("a ladder", "a van", "a gate", "a guard")},
            "s7": {"spec": obj("a van", "a gate", "a drone", "a fence")},
            "q1": {"spec": obj("a desk", "a lamp")},                            # a quick cut: left alone
        }, "scenes3d_pick": {}}

        def save(self):
            self.saved += 1

        def compile(self):
            return {"slides": [{"id": k, "t0": 0, "t1": 2 if k == "q1" else 9} for k in self.data["scenes3d"]]}

    rows = [({"id": k}, "scene" if k == "s6" else "slide", True) for k in ("s1", "q1", "s2", "s3", "s4", "s5", "s6", "s7")]
    real = s3._section_rows
    s3._section_rows = lambda project, n=None: rows
    try:
        p = P()
        got = s3.variety_picks(p)
        assert "s2" in got and "nearly the same" in got["s2"], got
        assert "q1" not in got and "s1" not in got and "s6" not in got        # quick cut, first of its place, a 2D drawing
        ids = [r[0]["id"] for r in rows]
        flat = [i for i, k in enumerate(ids) if k in got]
        assert all(b - a > 1 for a, b in zip(flat, flat[1:])), got            # never two in a row
        assert any("in a row" in w for w in got.values()), got                # the long run gets one slide
        res = s3.apply_variety(p)
        assert res["flat"] == got and all(p.data["scenes3d_pick"][k] == "slide" for k in got)
        assert s3.variety_picks(p) == got                                     # the same answer the second time
        p.data["scenes3d_pick"]["s2"] = "scene"                               # the user's own pick wins
        p.data["scenes3d_variety"].pop("s2")
        assert "s2" not in s3.variety_picks(p)
    finally:
        s3._section_rows = real
    src = (APP / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert "MIX THE FORMS" in src and "3D is the default, not a rule" in src


def test_logo_comes_in_on_its_name():
    """A logo in a 3D scene comes in when its own name is said (user: "the order of the logos appearing
    in 3D style should be aligned with the audio")."""
    import explainer_scenes3d as s3
    assert s3.spoken_forms("xAI") == ["xAI", "x A I", "x ai"]
    assert "G P T" in s3.spoken_forms("GPT") and "open ai" in [f.lower() for f in s3.spoken_forms("openai")]
    assert s3.spoken_forms("Fox News", "", None) == ["Fox News"]
    src = (APP / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert "said = named_at(o)" in src and 'hit[2] == "exact"' in src        # only a sure match moves a logo
    assert src.index("said = named_at(o)") < src.index("prev = t\n            index[o[\"key\"]] = len(objs)")


def test_container_copy():
    for name in ("explainer_mockup.py", "explainer_scenes3d.py", "explainer_video.py", "explainer_articles.py",
                 "web_gui.py", "templates/index.html", "static/explainer/scene3d.js"):
        assert (APP / name).read_bytes() == (ROOT / "scriptcraft-app-v3-container" / name).read_bytes(), name


if __name__ == "__main__":
    test_no_clip_means_no_demo_window()
    test_star_sits_on_the_map()
    test_no_chapter_number_or_label_in_3d()
    test_things_make_sense()
    test_mix_the_forms()
    test_logo_comes_in_on_its_name()
    test_container_copy()
    print("PASS  no demo window on a No clip scene; a city's star on its map; no chapter number in 3D; things that make sense")
