"""Illustrated demo scenes (retention feature 2).

A demo beat is an app window, not a recording laid over the whole frame.
Beats are 3 to 4 seconds. A beat's label is the recorder's own caption of what
it clicked, typed or highlighted (one to six words), and there is none for a
step that was not recorded: never the step's instruction, the slide's note or
the narration (user, 2026-12-05: "the text shows instructions for the demo").
The cursor glides and clicks. A transition does not cover the start, and a
corner presenter sits off the window.

No network and no model. Pillow paints the cursor; ffmpeg checks the overlay
graph. Chrome is not required.

    python3 scriptcraft-app-v3/tests/test_mockup_scenes.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")


def load_pair(app: str):
    """Import this app's explainer modules, not the other tree's."""
    app_dir = str(ROOT / app)
    for name in list(sys.modules):
        if name.startswith("explainer_"):
            sys.modules.pop(name, None)
    sys.path[:] = [p for p in sys.path if Path(p).name not in APPS]
    sys.path.insert(0, app_dir)
    import explainer_mockup as xm
    import explainer_video as xv
    return xm, xv


def words_of(text: str):
    return text.split()


def check_geometry(xm) -> None:
    assert xm.boxes_clear()
    wx, wy, ww, wh = xm.WINDOW
    sx, sy, sw, sh = xm.SCREEN
    assert sx >= wx and sy >= wy and sx + sw <= wx + ww and sy + sh <= wy + wh
    # The window occupies the presenter's usual corner, so she has to move.
    px, py, pw, ph = xm.PIP_HOME
    assert wx < px + pw and wx + ww > px and wy < py + ph and wy + wh > py
    ax, ay, aw, ah = xm.PIP_AWAY
    assert wx + ww <= 1920 and wy + wh <= 1080
    assert ax >= 0 and ax + aw < wx


def check_beats(xm) -> None:
    for dur in (6, 7, 8, 9, 10, 11, 12, 14, 15, 20, 25, 36):
        spans = xm.beat_spans(dur)
        assert spans, dur
        assert abs(spans[-1][1] - dur) < 0.02, spans
        for a, b in spans:
            length = b - a
            assert xm.BEAT_LO - 0.05 <= length <= xm.BEAT_HI + 0.05, (dur, spans)
        # A new picture at least every 4 seconds.
        for (a, _b), (c, _d) in zip(spans, spans[1:]):
            assert c - a <= xm.BEAT_HI + 0.05
    assert xm.beat_spans(3.2) == [(0.0, 3.2)]
    assert len(xm.beat_spans(4.0)) == 1
    short = xm.beat_spans(5.0)
    assert short and all(b - a <= xm.BEAT_HI + 0.05 for a, b in short)

    for raw, n in (("Publish", 1), ("Save", 1), ("Create a new bot", 4),
                   ("Click the publish button in the corner of the page now please", 6)):
        label = xm.fit_label(raw)
        count = len(words_of(label))
        assert xm.LABEL_LO <= count <= xm.LABEL_HI and count == n, (raw, label)
    # A caption stays as written (a one-word caption is not padded with made-up words, a name keeps its dot),
    # and no words give no label.
    assert xm.fit_label("Publish") == "Publish"
    assert xm.fit_label("Q3.5 Timelines Update post title") == "Q3.5 Timelines Update post title"
    assert xm.fit_label("") == "" and xm.fit_label("   ") == ""


def _slide(i, **kw):
    base = {"id": f"s{i:02d}", "kind": "slide", "t0": 0.0, "t1": 12.0,
            "demo": "", "spoken": "", "idea": ""}
    base.update(kw)
    return base


def check_scene(xm) -> None:
    steps = [
        {"slide": "s01", "do": "Click Create bot", "say": "create", "events": [0]},
        {"slide": "s01", "do": "Type the bot name", "say": "name", "events": [1]},
        {"slide": "s01", "do": "Save and use 35% of the weekly limit", "say": "limit", "events": [2]},
    ]
    events = [
        {"kind": "click", "t": 1.0, "box": [1400, 400, 200, 80], "label": "Create bot button"},
        {"kind": "type", "t": 4.0, "box": [500, 300, 400, 60], "label": "Chief of Staff"},
        {"kind": "click", "t": 8.0, "box": [900, 700, 160, 50], "label": "Save button"},
    ]
    slide = _slide(1, kind="demo", demo="Create a bot", t0=10, t1=22)
    scene = xm.scene_for_slide(slide, steps, events, {"start_url": "https://bothub.example/app"})
    # The tab (user, 2026-12-03: "Scroll the" was "incorrect"): the site, until the recording opens a page;
    # then the page's own title, or the words of the link that opened it. Never words cut from the note.
    assert scene["title"] == "bothub.example"
    nav = [{"kind": "nav", "t": 2.0, "step": 0, "label": "https://bothub.example/bots/new", "title": "New bot - Bothub"}]
    assert xm.scene_for_slide(slide, steps, events + nav, {"start_url": "https://bothub.example/app"})["title"] == "New bot - Bothub"
    linked = [dict(steps[0], actions=[{"tool": "click", "loc": {"name": "Create your first bot"}}])] + steps[1:]
    assert xm.scene_for_slide(slide, linked, events + [dict(nav[0], title="")], {})["title"] == "Create your first bot"
    assert xm.scene_for_slide(slide, steps, events, {})["title"] == "Demo"
    assert scene["t0"] == 10 and scene["t1"] == 22
    assert len(scene["beats"]) >= 3
    kinds = [b["kind"] for b in scene["beats"]]
    assert len(set(kinds)) >= 2
    # The labels are the recorder's captions of what it did, in order, and nothing of the instructions.
    labels = [b["label"] for b in scene["beats"] if b["label"]]
    assert labels == ["Create bot button", "Chief of Staff", "Save button"], labels
    said = " ".join(b["label"] for b in scene["beats"]).lower()
    assert "click" not in said and "type the" not in said and "weekly limit" not in said, said
    for b in scene["beats"]:
        assert len(words_of(b["label"])) <= xm.LABEL_HI, b["label"]
        assert b["kind"] in xm.KINDS
        assert 0.05 <= b["to"][0] <= 0.95 and 0.05 <= b["to"][1] <= 0.95
        assert b["move0"] <= b["click"] <= b["t"] + b["dur"]
    # The click boxes come through as the cursor targets.
    targets = [tuple(b["to"]) for b in scene["beats"]]
    assert any(abs(x - (1400 + 100) / 1920) < 0.05 for x, _y in targets)
    keys = xm.cursor_keys(scene)
    assert len(keys) == len(scene["beats"]) * 2
    assert any(k["click"] for k in keys)
    expr = xm.move_expr(keys, "x")
    assert expr.startswith("if(") and "clip(" in expr

    # The slide's bug of 2026-12-05: a step that opened a search engine. Its instruction was the label
    # ("Open https duckduckgo com search Progress"). A step that only opens or scrolls a page has no caption.
    web = [{"slide": "s01", "do": 'Open https://duckduckgo.com and search for "Progress will still seem fast"', "say": "",
            "events": [0, 1]},
           {"slide": "s01", "do": "Highlight the authors of the article", "say": "", "events": [2]}]
    web_ev = [{"kind": "nav", "t": 1.0, "label": "https://duckduckgo.com/?q=Progress"},
              {"kind": "scroll", "t": 2.0, "label": "down"},
              {"kind": "read", "t": 6.0, "box": [500, 300, 400, 30], "label": "The three authors of the post"}]
    got = [b["label"] for b in xm.scene_for_slide(slide, web, web_ev, {})["beats"]]
    assert "The three authors of the post" in got and all(x in ("", "The three authors of the post") for x in got), got
    # Steps that are only planned (nothing recorded yet) give no label at all: their words are instructions.
    planned = [{"slide": "s01", "do": "Click Create bot", "say": "create"}, {"slide": "s01", "do": "Type the bot name", "say": "name"}]
    assert all(b["label"] == "" and b["text"] == "" for b in xm.scene_for_slide(slide, planned, [], {})["beats"])

    # No capture: the note still becomes a window, including for the final render; it is never its label.
    plain = xm.scene_for_slide(_slide(2, demo="Let me show the invoice bot", t0=0, t1=11))
    assert plain["beats"] and all(b["label"] == "" for b in plain["beats"])
    assert all(b["kind"] != "text" for b in plain["beats"])            # (no empty typed line in the drawn window)
    payloads = xm.mockup_payloads(
        {"slides": [slide, _slide(3, t0=30, t1=40, spoken="the fund paid too much")]},
        [], {"steps": steps, "events": events, "plan": {}})
    assert [p["slide"] for p in payloads] == ["s01"]


def check_video(xv, xm) -> None:
    assert xv.HOST_LAYOUTS["pip-off"]["x"] == xm.PIP_AWAY[0]
    assert xv.HOST_LAYOUTS["pip-off"]["y"] == xm.PIP_AWAY[1]
    assert "pip-off" in xv.HOST_TOP_LAYOUTS
    assert "demo" in xv.SYSTEM_PROMPT and "traffic-light" in xv.SYSTEM_PROMPT
    schema = xv.PLAN_SCHEMA["properties"]["slides"]["items"]["properties"]["kind"]["enum"]
    assert "demo" in schema

    words, t = [], 0.2
    for word in ("Let me show you how the bot sends one invoice today").split():
        words.append({"text": word, "start": round(t, 3), "end": round(t + 0.28, 3)})
        t += 0.34
    for word in ("Then the fund paid the bill and the corner stayed clear of her").split():
        words.append({"text": word, "start": round(t, 3), "end": round(t + 0.28, 3)})
        t += 0.34
    timeline = xv.Timeline(words, t + 2)
    raw = (
        '<section id="s01" data-at="Let me show you" data-kind="demo" data-demo="Send one invoice" data-host="pip" data-frame="laptop">'
        '<h1 class="h1">Send invoice</h1></section>'
        '<section id="s02" data-at="Then the fund paid" data-kind="slide" data-host="pip">'
        '<h1 class="h1">The fund</h1></section>'
    )
    comp = xv.compile_composition(raw, timeline, duration=t + 2, plan={"slides": [
        {"id": "s01", "kind": "demo", "section": "c1"}, {"id": "s02", "kind": "slide", "section": "c1"}],
        "sections": [{"key": "c1", "label": "Demo"}]}, logos={}, values={}, logo_choices={}, host_on=True)
    by = {m["id"]: m for m in comp["slides"]}
    assert by["s01"]["kind"] == "demo"
    assert by["s01"]["host"] == "pip-off" and by["s01"]["frame"] == ""
    assert 'data-host="pip-off"' in comp["html"] and 'data-frame="laptop"' not in comp["html"].split('id="s02"')[0]
    assert by["s02"]["host"] == "pip"
    wins = [w for w in comp["host_windows"] if w["layout"] == "pip-off"]
    assert wins and wins[0]["t0"] <= by["s01"]["t0"] + 0.2
    assert all(w.get("frame") in (None, "") for w in wins)
    # The following slide keeps the usual corner.
    assert any(w["layout"] == "pip" for w in comp["host_windows"])

    page = xv.page_html(comp, mode="render", capture={"steps": [
        {"slide": "s01", "do": "Click Send invoice", "events": []}], "events": [], "plan": {}})
    cfg = json.loads(page.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert cfg["mode"] == "render"
    assert len(cfg["mockups"]) == 1 and cfg["mockups"][0]["slide"] == "s01"
    assert cfg["mockups"][0]["beats"]
    assert "sc-mockup" in page or "placeMockups" in page
    # The dashed placeholder is not what the final render falls back to.
    assert cfg["demos"] == []

    # Preview of the same slide also draws the window, not only a placeholder.
    preview = xv.page_html(comp, mode="preview", demos=[{"slide": "s01", "t0": 0, "t1": 4, "label": "Demo", "note": "x"}])
    pcfg = json.loads(preview.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert pcfg["mockups"] and pcfg["demos"] == []


def check_overlay(xv, xm) -> None:
    slide = {"id": "s01", "kind": "demo", "t0": 2.0, "t1": 10.0, "demo": "Send one invoice", "spoken": "", "fx": "glitch",
             "fx_dur": 0.7}
    folder = Path(tempfile.mkdtemp(prefix="mock-cap-"))
    (folder / "working" / "demo").mkdir(parents=True)
    (folder / "working" / "demo" / "plan.json").write_text(json.dumps({
        "start_url": "https://bothub.example",
        "steps": [{"slide": "s01", "do": "Click Send invoice", "events": [0]}]}), encoding="utf-8")
    run = folder / "working" / "demo" / "run1"
    run.mkdir()
    (run / "steps.json").write_text(json.dumps([
        {"slide": "s01", "do": "Click Send invoice", "t0": 0.2, "events": [0]}]), encoding="utf-8")
    (run / "events.json").write_text(json.dumps([
        {"kind": "click", "t": 1.2, "box": [1200, 500, 180, 60]}]), encoding="utf-8")

    class P:
        dir = folder

    # clip_render_plan needs a project with compile(). Build the plan by calling
    # the same helpers the render uses.
    assert xv._mockup_frame({"source": "upload", "slide": "s01"}, slide)
    keys, clicks = xv._mockup_cursor(P(), slide, 0.0)
    assert keys and clicks and clicks[0]["t"] >= slide["t0"]

    work = folder / "out"
    work.mkdir()
    cmd = xv.build_overlay_cmd(work / "base.mp4", work / "laid.mp4", [{
        "path": "clip.mp4", "show": 8, "offset": 2, "seconds": 8, "src_skip": 0,
        "w": 1920, "h": 1080, "place": "mockup", "pane": list(xm.SCREEN), "radius": xm.SCREEN_RADIUS,
        "cursor": keys, "clicks": clicks, "enter_at": None, "head_fade": 0, "enter_style": "",
        "rise": 0, "audio": "mute"}], 1920, 1080)
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "mockup_arrow.png" in " ".join(cmd)
    assert "overlay=x=" in graph and "eval=frame" in graph
    # The recording is inside the window, not across the whole frame.
    assert f"scale=" in graph
    pane = xm.SCREEN
    assert str(pane[2]) in graph or str(pane[2] // 2 * 2) in graph
    # No full-frame pad. The pad box is the screen.
    assert f"pad={pane[2]}:{pane[3]}" in graph or f"pad={pane[2] // 2 * 2}:{pane[3] // 2 * 2}" in graph
    assert "gt(between(t," in graph  # the click ring
    # The arrow is on screen only for a click (user, 2026-12-04: "get rid of the cursors on these demos unless there
    # is a click of a button or something worth pointing to"): from where its glide to the click starts until a
    # moment after it; between two clicks there is no arrow.
    import re as _re
    arrow = next(c for c in graph.split(";") if "[arrow" in c and "overlay=" in c)
    spans = [(float(a), float(b)) for a, b in _re.findall(r"between\(t,([\d.]+),([\d.]+)\)", arrow.split("enable=")[1])]
    assert len(spans) == len(clicks) and "enable='gt(" in arrow, (len(spans), len(clicks))
    for (a, b), c in zip(spans, clicks):
        assert a < c["t"] <= b and abs(b - (c["t"] + 0.45)) < 0.002 and c["t"] - a <= 3.0, (a, b, c["t"])
    if len(spans) > 1:
        assert sum(b - a for a, b in spans) < (spans[-1][1] - spans[0][0]) + 1e-6
    # A real recording in the window has its own cursor and its own clicks: the render lays no drawn arrow and no
    # ring over it, and the preview hides its arrow and its pulse there (user, 2026-12-04: "there are two cursors
    # here and there should not be a special effect if one of the cursors is not clicking an object like a button").
    src = Path(xv.__file__).read_text(encoding="utf-8")
    assert "cursor, clicks = _mockup_cursor(project, meta, start)" not in src, "no drawn arrow over a recording in the render"
    rt = (Path(xv.__file__).parent / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "var shown = !filmed && local >= (+b.move0) - 0.02 && age < 0.45;" in rt and "var hot = !filmed && age >= 0 && age < 0.32;" in rt


def main() -> None:
    for app in APPS:
        xm, xv = load_pair(app)
        check_geometry(xm)
        check_beats(xm)
        check_scene(xm)
        check_video(xv, xm)
        check_overlay(xv, xm)
        print(f"ok    {app}")
    print("PASS  mockup demo scenes")


if __name__ == "__main__":
    main()
