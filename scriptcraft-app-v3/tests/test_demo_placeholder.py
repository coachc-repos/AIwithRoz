"""No "Demo video" placeholder on a slide that is itself a video (user, 2026-12-03: "its putting this
demo video placeholder on scenes that have clips on them -- in this case a video was added with sound
after a scene but has this placeholder behind it").

Checks: an added video slide, the intro and the end never ask for a demo recording; the preview shows no
placeholder on them, even when an older version left an empty Demo video clip there; a slide that asks
for a recording and has none still shows its placeholder; the sync removes the stale ones. Plus the demo
recorder's click ring goes off at once and each page change keeps the page's title. No network.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_demo_placeholder.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402


def main() -> None:
    assert xv.never_a_demo({"id": "vi_1a2b3c4d", "kind": "video"}) and xv.never_a_demo({"id": "xv-intro", "kind": "intro"})
    assert xv.never_a_demo({"id": "vi_9", "kind": "slide", "new_slide": True}) and not xv.never_a_demo({"id": "s05", "kind": "scene"})
    slides = [{"id": "s05", "kind": "scene", "t0": 0.0, "t1": 4.0, "demo": "Scroll the post"},
              {"id": "vi_1a2b3c4d", "kind": "video", "t0": 4.0, "t1": 20.0, "spoken": "let me show you the post on screen"},
              {"id": "s06", "kind": "slide", "t0": 20.0, "t1": 24.0}]
    stale = [{"id": "yc_old", "slide": "vi_1a2b3c4d", "status": "placeholder", "source": "demo", "note": "Scroll the post"}]
    shown = xv.demo_payloads({"slides": slides}, stale, "preview")
    assert [d["slide"] for d in shown] == ["s05"], ("only the slide that asks for a recording", shown)
    assert xv.demo_payloads({"slides": slides}, stale, "render") == [], "the render never draws a placeholder"
    src = (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    assert "if not sid or not note or sid in taken or never_a_demo(s):" in src
    assert 'if c.get("status") == "placeholder" and c.get("source") == "demo" and c.get("slide") in stale]' in src
    demo = (ROOT / APPS[0] / "explainer_demo.py").read_text(encoding="utf-8")
    assert "await asyncio.sleep(RING_HOLD)\n                await page.ring_off()\n                await page.settle(SETTLE_MAX)" in demo, \
        "the click ring goes off before the page settles (it sat over the next page's text)"
    assert 'title=after.get("title") or ""' in demo and 'ev["title"] = str(title)[:120]' in demo
    # The preview itself never draws a placeholder while a clip is on screen (on that slide, or one
    # still running over from the slide before).
    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "if (on && (clipAt(t) || clipTail(t))) on = false;" in rt
    assert (ROOT / APPS[0] / "static/explainer/runtime.js").read_bytes() == (ROOT / APPS[1] / "static/explainer/runtime.js").read_bytes()
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert "capture=_xv._page_capture(p)," in gui, "the preview draws the demo window from the recorder's run, as the render does"
    for name in ("explainer_video.py", "explainer_demo.py", "explainer_mockup.py", "web_gui.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    no Demo video placeholder on an added video slide, the intro or the end (an old empty one is removed); "
          "the recorder's ring goes off at once and page changes keep the page's title")
    print("PASS  demo placeholders only where a recording is asked for")


if __name__ == "__main__":
    main()
