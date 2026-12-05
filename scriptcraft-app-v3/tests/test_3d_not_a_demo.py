"""A slide that plays as a 3D scene is not turned into a demo window by a phrase in its words (user,
2026-12-04, of a 3D scene whose narration says "Later I'll show you that an action did follow it": the
illustrated browser window lay over its drawing, the recording did not fit and "the scene doesn't go
into 3D when selected").

Checks: the phrase alone makes a demo slide, not when the slide plays in 3D; a slide marked as a demo
stays one; which slides play in 3D (set to 3D scene, or built and not set to Slide; none in a flat
look); a window on a slide that only has a recording is not labelled with its drawing's notes; the
closing quote mark hangs under the last line; the frame beside a boxed 3D scene is the faded world;
the code is the same in both apps. No network.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_3d_not_a_demo.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="notdemo-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_mockup as xm  # noqa: E402
import explainer_video as xv  # noqa: E402

SAID = "Later I'll show you that an action did follow it. So piece one is a stated goal."


class Fake:
    def __init__(self, look, data):
        self.data = {"film_look": look, **data}


def main() -> None:
    slide = {"id": "s39", "kind": "scene", "spoken": SAID, "idea": "Scene: a speech bubble (skeleton bars only) on the left", "t0": 0, "t1": 8}
    assert xm.is_demo_slide(slide), "the phrase alone: a demo window"
    assert not xm.is_demo_slide({**slide, "plays3d": True}), "it plays as a 3D scene: no demo window"
    assert not xv.enters_demo_clip({**slide, "plays3d": True}) and xv.enters_demo_clip(slide)
    assert xm.is_demo_slide({**slide, "kind": "demo", "plays3d": True}) and xm.is_demo_slide({**slide, "demo": "open the app", "plays3d": True}), \
        "a slide marked as a demo stays one"
    clip = [{"slide": "s39", "source": "upload", "status": "ready"}]
    assert not xm.wants_mockup({**slide, "plays3d": True}, clip), "its recording is a clip in its spot, beside the 3D scene"
    # Which slides play in 3D.
    data = {"scenes3d": {"a": {"spec": {"objects": []}}, "b": {"keep": True}, "c": {"spec": {"objects": []}}, "d": {"spec": {"objects": []}}},
            "scenes3d_pick": {"c": "slide", "e": "scene"}}
    assert xv.plays_3d_ids(Fake("model-world", data)) == {"a", "d", "e"}, xv.plays_3d_ids(Fake("model-world", data))
    assert xv.plays_3d_ids(Fake("none", data)) == set(), "a flat look has no 3D scenes"
    # The window on a slide that only has a recording does not show the drawing's notes as its label.
    scene = xm.scene_for_slide({**slide, "spoken": "Now look at the results page."}, [], [], {})
    labels = " ".join(str(st.get("label") or "") for st in scene.get("steps") or [])
    assert "skeleton" not in labels.lower() and "speech bubble" not in labels.lower(), labels
    for app in APPS:
        css = (ROOT / app / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
        assert '.quote-split blockquote::after { content: "\\201D"; right: -8px; top: 100%; }' in css, app
        js = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        assert "if (around && boxed) ctx.drawImage(around, 0, 0, 1920, 1080);" in js, app
        src = (ROOT / app / "explainer_video.py").read_text(encoding="utf-8")
        assert 'm["plays3d"] = True' in src and "key = json.dumps([n, sorted(plays3d)," in src, app
    for name in ("explainer_video.py", "explainer_mockup.py", "static/explainer/design.css", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    a 3D scene is not made a demo window by a phrase in its words; a marked demo stays one; the window's label "
          "is not the drawing's notes; the closing quote mark hangs under the last line")
    print("PASS  a 3D scene wins over a demo phrase")


if __name__ == "__main__":
    main()
