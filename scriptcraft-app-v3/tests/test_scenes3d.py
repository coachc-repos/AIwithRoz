"""3D scenes: illustrated scenes built as dioramas in the 3D looks.

Since 2026-11-25 a scene with a 3D description (explainer_scenes3d) is built in
a 3D look as kit objects at the look's scene spot: they come in on their words,
labels ride over them, the camera flies down to them, and the scene's flat
drawing stays hidden on the surface. Claude writes the descriptions in one
call, only when the user asks; a revised scene shows flat until they are
updated. Planning asks for scenes in about half of the runtime.

No Claude and no network (the Claude call is stubbed); Chrome is used when it
is installed.

    python scriptcraft-app-v3/tests/test_scenes3d.py
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))


def load(name: str, app: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / app / "explainer_video.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


xv = load("explainer_video", APPS[0])
import explainer_scenes3d as s3d  # noqa: E402

RAW = ('<section id="s01" data-at="Markets moved by more" data-kind="slide">'
       '<h1 class="h1" style="position:absolute; left:160px; top:200px;">Markets moved</h1></section>'
       '<section id="s02" data-at="the research bot gets" data-kind="scene">'
       '<div class="scene"><svg class="fill" viewBox="0 0 1920 1080"><rect width="1920" height="1080" fill="#0c1526"/>'
       '<text id="flatart" x="600" y="500" font-size="80" fill="#f05252">FLAT DRAWING</text></svg></div></section>'
       '<section id="s03" data-at="then the index fund paid" data-kind="slide">'
       '<h1 class="h1" style="position:absolute; left:160px; top:200px;">The fund paid</h1></section>')

SPEC = {
    "kicker": "Research Bot", "title": "Its own cloud computer",
    "objects": [
        {"key": "bot", "kind": "bot", "x": 0, "z": 0.5, "lift": 0, "size": 1.4, "turn": 0, "color": "#a78bfa",
         "label": "Research Bot", "text": "", "logo": "", "shape": "circle", "at": "the research bot gets",
         "enter": "pop", "loop": "none"},
        {"key": "cloud", "kind": "cloud", "x": -3, "z": -1.5, "lift": 2, "size": 1, "turn": 0, "color": "",
         "label": "Cloud", "text": "", "logo": "", "shape": "", "at": "its own cloud computer", "enter": "drop",
         "loop": "float"},
        {"key": "web", "kind": "browser", "x": 3, "z": -1, "lift": 0.9, "size": 1, "turn": -10, "color": "",
         "label": "", "text": "search", "logo": "", "shape": "", "at": "+0.5", "enter": "pop", "loop": "none"},
        {"key": "bad", "kind": "dragon", "x": 0, "z": 0, "lift": 0, "size": 1, "turn": 0, "color": "",
         "label": "", "text": "", "logo": "", "shape": "", "at": "", "enter": "pop", "loop": "none"},
    ],
    "links": [{"from": "bot", "to": "cloud", "at": "its own cloud computer", "style": "arc"},
              {"from": "bot", "to": "nobody", "at": "", "style": "dots"}],
    "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0},
               {"at": "its own cloud computer", "focus": "cloud", "zoom": 9, "orbit": 80},
               {"at": "+3", "focus": "ghost", "zoom": 1.2, "orbit": -10}],
}


def words_and_duration():
    first = "Markets moved by more than anyone expected today across every sector we track".split()
    scene = ("the research bot gets its own cloud computer and a browser so it can search the web and read "
             "current pages for you while you sleep tonight").split()
    then = "then the index fund paid for the drop and nobody saw it coming at all".split()
    words, t = [], 0.0
    for sentence in [first, scene, scene, then]:
        for w in sentence:
            words.append({"text": w, "start": round(t, 3), "end": round(t + 0.28, 3)})
            t += 0.32
    return words, t + 2


class FakeProject:
    """The parts of explainer_video.Project the 3D scene code uses."""

    def __init__(self, raw: str):
        self.raw = raw
        self.data = {"current": 1}
        self.lock = threading.RLock()
        self.usage = []
        self.saved = 0
        self.words, self.duration = words_and_duration()

    def composition(self, n=None):
        return self.raw

    def timeline(self):
        return xv.Timeline(self.words, self.duration)

    def compile(self, n=None):
        return xv.compile_composition(self.raw, self.timeline(), duration=self.duration,
                                      plan={"slides": [], "sections": []}, logos={}, values={},
                                      logo_choices={}, host_on=False)

    def add_usage(self, usage):
        self.usage.append(usage)

    def save(self):
        self.saved += 1


def check_clean() -> None:
    spec = s3d.clean_spec(SPEC)
    assert [o["kind"] for o in spec["objects"]] == ["bot", "cloud", "browser"], "an unknown kind is dropped"
    assert [ln["to"] for ln in spec["links"]] == ["cloud"], "a link to an unknown object is dropped"
    cam = spec["camera"]
    assert cam[1]["zoom"] == 2.6 and cam[1]["orbit"] == 50, "zoom and orbit are clamped"
    assert cam[2]["focus"] == "all", "an unknown focus falls back to the whole scene"
    dup = s3d.clean_spec({"objects": [dict(SPEC["objects"][0]), dict(SPEC["objects"][0], x=99, color="red")]})
    assert [o["key"] for o in dup["objects"]] == ["bot", "botx"] and dup["objects"][1]["x"] == 5
    assert dup["objects"][1]["color"] == "", "a colour that is not #rrggbb is dropped"
    # Every kit kind is in the schema and has a maker in the engine.
    enum = s3d.SCHEMA["properties"]["scenes"]["items"]["properties"]["objects"]["items"]["properties"]["kind"]["enum"]
    assert sorted(enum) == sorted(s3d.KINDS)
    js = (ROOT / APPS[0] / "static/explainer/scene3d.js").read_text(encoding="utf-8")
    kit = js.split("var KIT = {", 1)[1].split("\n    };", 1)[0]
    made = set(re.findall(r"^        (\w+): function", kit, re.M))
    assert set(s3d.KINDS) <= made, sorted(set(s3d.KINDS) - made)


SPEC3 = {
    "kicker": "THE FUND", "title": "It paid for the drop",
    "objects": [
        {"key": "bank", "kind": "bank", "x": -2, "z": 0, "lift": 0, "size": 1.2, "turn": 0, "color": "#5dbea3",
         "label": "Index fund", "text": "", "logo": "", "shape": "", "at": "then the index fund paid",
         "enter": "rise", "loop": "none"},
        {"key": "cash", "kind": "coins", "x": 2, "z": 0.5, "lift": 0, "size": 1, "turn": 0, "color": "#f5b83d",
         "label": "The drop", "text": "", "logo": "", "shape": "", "at": "+0.4", "enter": "pop", "loop": "spin"},
    ],
    "links": [{"from": "bank", "to": "cash", "at": "+1", "style": "dots"}],
    "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0},
               {"at": "+2", "focus": "cash", "zoom": 1.6, "orbit": 15}],
}


def check_sources_and_payload() -> dict:
    p = FakeProject(RAW)
    srcs = s3d.scene_sources(p)
    # Illustrated scenes and ordinary slides can both be built in 3D.
    assert list(srcs) == ["s01", "s02", "s03"], srcs
    assert s3d.scene_kinds(p) == {"s01": "slide", "s02": "scene", "s03": "slide"}
    assert s3d.summary(p) == {"total": 3, "ready": 0, "stale": [], "missing": ["s01", "s02", "s03"],
                              "built": 0, "kept": 0, "rest": 0, "scenes": 1, "props": 0,
                              "ids": {"s01": "missing", "s02": "missing", "s03": "missing"}, "picks": {}, "undo": None,
                             "people_missing": [], "stamp": 0.0}
    # A slide with the user's own photo, article or demo clip stays a slide.
    for extra in ({"photos": {"s03:0": {"file": "x.jpg"}}}, {"articles": [{"slide": "s03", "file": "a.png"}]}):
        q = FakeProject(RAW)
        q.data.update(extra)
        assert list(s3d.scene_sources(q)) == ["s01", "s02"], extra
    q = FakeProject(RAW.replace('id="s03" data-at', 'id="s03" data-demo="the app" data-at'))
    assert list(s3d.scene_sources(q)) == ["s01", "s02"]
    # ...unless the user picked No clip on it: then it is an ordinary slide.
    q.data["youtube"] = {"videos": [], "clips": [{"id": "yc_n", "slide": "s03", "status": "none"}]}
    assert list(s3d.scene_sources(q)) == ["s01", "s02", "s03"]
    # The user's pick: Slide keeps any section flat; 3D scene builds a photo or
    # demo slide too. An article page is always a slide (no menu).
    q = FakeProject(RAW)
    q.data["photos"] = {"s03:0": {"file": "x.jpg"}}
    assert s3d.slide_status(q) == {"s01": "missing", "s02": "missing", "s03": "off"}
    s3d.set_pick(q, "s03", "scene")
    s3d.set_pick(q, "s02", "slide")
    assert s3d.picks_of(q) == {"s03": "scene", "s02": "slide"} and q.saved
    assert list(s3d.scene_sources(q)) == ["s01", "s03"]
    # s01 on Auto now has no 3D-able neighbour (s02 is a Slide): it rests, and
    # Update would not build it, so it is not "not built yet". s03 was picked: missing.
    assert s3d.slide_status(q) == {"s01": "rest", "s02": "off", "s03": "missing"}
    assert s3d.summary(q)["missing"] == ["s03"]
    assert s3d.summary(q)["picks"] == {"s03": "scene", "s02": "slide"} and s3d.summary(q)["total"] == 2
    s3d.set_pick(q, "s02", "auto")
    assert s3d.picks_of(q) == {"s03": "scene"}
    for bad in (("s03", "big"), ("s99", "scene")):
        try:
            s3d.set_pick(q, *bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    q2 = FakeProject(RAW)
    q2.data["articles"] = [{"slide": "s03", "file": "a.png"}]
    # An article slide can be picked as 3D (since 2026-12-03: any scene can), but Claude does not build it unasked.
    assert "s03" in s3d.choosable(q2) and "s03" not in s3d.scene_kinds(q2)
    # One 3D scene alone rests as a slide (they come in pairs); with its neighbour built, both show.
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(SPEC)},
                          "s01": {"src": srcs["s01"], "keep": True}}
    info = s3d.summary(p)
    assert info["ready"] == 2 and info["built"] == 0 and info["rest"] == 1 and info["missing"] == ["s03"], info
    comp = p.compile()
    assert s3d.payload(p, comp) == []
    p.data["scenes3d"]["s03"] = {"src": srcs["s03"], "spec": s3d.clean_spec(SPEC3)}
    info = s3d.summary(p)
    assert info["ready"] == 3 and info["built"] == 2 and info["kept"] == 1 and info["missing"] == [], info
    sc = s3d.payload(p, comp)
    assert [x["id"] for x in sc] == ["s02", "s03"], "a slide Claude kept is not built"
    # 3D scene on a slide Claude kept: it needs building. Slide on a built scene: flat.
    p.data["scenes3d_pick"] = {"s01": "scene"}
    assert s3d.slide_status(p)["s01"] == "missing" and "s01" in s3d.summary(p)["missing"]
    assert [x["id"] for x in s3d.payload(p, comp)] == ["s02", "s03"]
    p.data["scenes3d_pick"] = {"s02": "slide"}
    assert s3d.payload(p, comp) == [] and s3d.summary(p)["ids"]["s02"] == "off", "s03 alone rests"
    assert s3d.summary(p)["ids"]["s03"] == "rest"
    p.data["scenes3d_pick"] = {"s02": "slide", "s03": "scene"}
    assert [x["id"] for x in s3d.payload(p, comp)] == ["s03"], "the user's 3D scene shows alone"
    p.data.pop("scenes3d_pick")
    s02 = next(s for s in comp["slides"] if s["id"] == "s02")
    one = sc[0]
    assert one["t0"] == round(s02["t0"], 3) and one["t1"] == round(s02["t1"], 3)
    bot, cloud, web = one["objects"]
    tl = p.timeline()
    assert abs(bot["t"] - tl.find("the research bot gets", floor=s02["t0"] - 0.6)[0]) < 0.01
    assert abs(cloud["t"] - tl.find("its own cloud computer", floor=s02["t0"] - 0.6)[0]) < 0.01
    assert abs(web["t"] - (cloud["t"] + 0.5)) < 0.01, "+seconds follows the object before it"
    assert one["links"] == [{"a": 0, "b": 1, "style": "arc", "t": cloud["t"]}]
    cams = one["camera"]
    assert cams[0]["t"] == one["t0"] and cams[1]["focus"] == 1 and abs(cams[2]["t"] - (one["t0"] + 3)) < 0.01
    assert one["kicker"] == "Research Bot" and one["title"] == "Its own cloud computer"
    # A revised scene is stale: it draws flat until the descriptions are updated.
    p2 = FakeProject(RAW.replace("FLAT DRAWING", "FLAT ART"))
    p2.data["scenes3d"] = p.data["scenes3d"]
    assert s3d.summary(p2)["stale"] == ["s02"] and s3d.payload(p2, p2.compile()) == []
    # A scene with the presenter on it is never built in 3D.
    p3 = FakeProject(RAW.replace('data-kind="scene"', 'data-kind="scene" data-host="pip"'))
    assert "s02" not in s3d.scene_sources(p3)
    # A slide built as a scene plays right after the scene before it.
    p4 = FakeProject(RAW)
    p4.data["scenes3d"] = dict(p.data["scenes3d"], s03={"src": srcs["s03"], "spec": s3d.clean_spec(SPEC3)})
    both = s3d.payload(p4, comp)
    assert [x["id"] for x in both] == ["s02", "s03"] and abs(both[1]["t0"] - both[0]["t1"]) < 0.01, both
    # After the intro video, times move with the slide.
    shifted = json.loads(json.dumps(comp))
    for s in shifted["slides"]:
        if s["id"] == "s02":
            s["t0"] += 6.0
            s["t1"] += 6.0
    shifted["clock"] = {"intro": {"wall0": 1.0, "wall1": 7.0, "dur": 6.0}}
    moved = s3d.payload(p, shifted)[0]
    assert abs(moved["objects"][0]["t"] - (bot["t"] + 6.0)) < 0.01, (moved["objects"][0]["t"], bot["t"])
    return {"p": p, "comp": comp, "scenes": sc, "both": both}


def check_page(made: dict) -> dict:
    p, comp = made["p"], made["comp"]
    sc = [x for x in made["scenes"] if x["id"] == "s02"]     # the page shows what it is given: one scene here
    pages = {}
    for look in ("tilt", "popup"):
        html = xv.page_html(comp, mode="render", film_look=look, words=p.words, scenes3d=sc)
        cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
        assert [x["id"] for x in cfg["film"]["scenes"]] == ["s02"]
        assert "body.film-stage #slides section#s02 { opacity: 0 !important; }" in html
        assert "#s3d-cap" in html and "#s3d-labels" in html
        pages[look] = html
    # Underlines: a 3D scene hides its slide's words, so its marks are dropped; others stay.
    marks = {"marks": [{"slide": "s02", "phrase": "cloud", "t": 3.0, "t1": 5.0},
                       {"slide": "s01", "phrase": "fund", "t": 1.0, "t1": 2.0}]}
    html = xv.page_html(comp, mode="render", film_look="tilt", words=p.words, scenes3d=sc, emphasis=marks)
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert [m["slide"] for m in cfg["emphasis"]["marks"]] == ["s01"], cfg["emphasis"]
    flat_cfg = xv.page_html(comp, mode="render", film_look="whiteboard", words=p.words, scenes3d=sc, emphasis=marks)
    assert '"slide": "s02"' in flat_cfg, "a flat look keeps them"
    # Next to a 3D scene the camera flight is the transition, unless the user picked one there.
    fxc = json.loads(json.dumps(comp))
    for s in fxc["slides"]:
        if s["id"] == "s02":
            s.update(fx="glitch", fx_dur=0.7, fx_origin="auto", fx_reason="scene")
        if s["id"] == "s03":
            s.update(fx="burn", fx_dur=1.2, fx_origin="manual", fx_reason="manual")
    html = xv.page_html(fxc, mode="render", film_look="tilt", words=p.words, scenes3d=sc)
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert [f["id"] for f in cfg["fx"]] == ["s03"], cfg["fx"]
    # A chapter's effect (a new step of the video) plays there too.
    for s in fxc["slides"]:
        if s["id"] == "s02":
            s.update(fx_chapter=True, fx_reason="chapter")
    html = xv.page_html(fxc, mode="render", film_look="tilt", words=p.words, scenes3d=sc)
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert [f["id"] for f in cfg["fx"]] == ["s02", "s03"], cfg["fx"]
    js = (ROOT / APPS[0] / "static" / "explainer" / "transitions.js").read_text(encoding="utf-8")
    assert "if (near && s.el.dataset.fxWhy !== 'manual' && !chapter && !keep[s.el.id]) name = '';" in js
    # Between a 3D scene and a video that fills the frame there is no flight, so that change keeps its automatic
    # effect (user, 2026-12-04, of a chip that read AUTO Pixel: "the transition is also not working right after the
    # first video scene"; "does not appear to work right before the Intro video"). Here s02 is the 3D scene: a video
    # slide before it plays s02's effect, and a video slide after it plays its own.
    vid = json.loads(json.dumps(comp))
    for s in vid["slides"]:
        if s["id"] == "s01":
            s.update(kind="video")
        if s["id"] == "s02":
            s.update(fx="pixel", fx_dur=0.9, fx_origin="auto", fx_reason="scene")
        if s["id"] == "s03":
            s.update(kind="video", fx="glitch", fx_dur=0.7, fx_origin="auto", fx_reason="scene")
    only2 = [x for x in sc if x["id"] == "s02"]
    html = xv.page_html(vid, mode="render", film_look="model-world", words=p.words, scenes3d=only2)
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert [x["id"] for x in cfg["film"]["scenes"]] == ["s02"], "the 3D scene plays between the two videos"
    assert cfg["fx_keep"] == ["s02", "s03"] and [(f["id"], f["style"], f["manual"]) for f in cfg["fx"]] == [
        ("s02", "pixel", False), ("s03", "glitch", False)], (cfg["fx_keep"], cfg["fx"])
    # Not between two 3D scenes, and not beside an ordinary slide: there the camera's own move is the transition.
    html = xv.page_html(fxc, mode="render", film_look="tilt", words=p.words, scenes3d=sc)
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert cfg["fx_keep"] == [], cfg["fx_keep"]
    assert "((window.__EXPLAINER || {}).fx_keep || []).forEach(function (id) { keep[id] = 1; });" in js
    # A board look or waves ignores them; scenes3d_for only answers for a 3D look.
    flat = xv.page_html(comp, mode="render", film_look="whiteboard", words=p.words, scenes3d=sc)
    assert "section#s02 { opacity: 0" not in flat
    assert xv.scenes3d_for(p, comp, "waves") == [] and xv.scenes3d_for(p, comp, "chalkboard") == []
    # A scene under a presenter or clip stretch stays flat (the slide fills the frame there).
    # Back to back, with the video's own props around the board.
    props = s3d.clean_props([{"kind": "rocket", "color": "#f05252", "text": "", "logo": "", "shape": ""},
                             {"kind": "laptop", "color": "", "text": "Launch", "logo": "", "shape": ""},
                             {"kind": "person", "color": "", "text": "", "logo": "", "shape": ""},
                             {"kind": "coins", "color": "#zzz", "text": "", "logo": "", "shape": ""}])
    assert [x["kind"] for x in props] == ["rocket", "laptop", "coins"] and props[2]["color"] == "", props
    for look in ("tilt", "island", "tabletop", "popup"):
        html = xv.page_html(comp, mode="render", film_look=look, words=p.words, scenes3d=made["both"], props3d=props)
        cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
        assert [x["kind"] for x in cfg["film"]["props"]] == ["rocket", "laptop", "coins"]
        assert "section#s03 { opacity: 0 !important; }" in html
        pages["join_" + look] = html
    assert xv.props3d_for(p, "whiteboard") == [] and xv.props3d_for(p, "tilt") == []
    p.data["scenes3d_props"] = props
    assert xv.props3d_for(p, "tilt") == props and s3d.summary(p)["props"] == 3
    del p.data["scenes3d_props"]
    s02 = next(s for s in comp["slides"] if s["id"] == "s02")
    clip = [{"id": "c1", "slide": "s02", "src": "", "t0": 0, "t1": 1, "place": "full"}]
    html = xv.page_html(comp, mode="render", film_look="tilt", words=p.words, scenes3d=sc, clips=clip)
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert cfg["film"]["scenes"] == [] and [round(s02["t0"], 3), round(s02["t1"], 3)] in cfg["film"]["flat"], \
        (cfg["film"]["scenes"], cfg["film"]["flat"], [round(s02["t0"], 3), round(s02["t1"], 3)])
    return pages


def check_claude_step() -> None:
    p = FakeProject(RAW)
    calls = []

    def fake_call(client, blocks, *, max_tokens, schema=None, progress=None, cancel=None, on_start=None):
        calls.append(blocks[-1]["text"])
        assert schema in (s3d.SCHEMA, s3d.SCHEMA_WORLD)
        out = {"scenes": [dict(SPEC, id="s02", keep_slide=False), dict(SPEC, id="s99", keep_slide=False),
                          dict(SPEC, id="s01", keep_slide=True, objects=[], links=[], camera=[]),
                          dict(SPEC3, id="s03", keep_slide=False)],
               "props": [{"kind": "rocket", "color": "#f05252", "text": "", "logo": "", "shape": ""},
                         {"kind": "bot", "color": "#a78bfa", "text": "", "logo": "", "shape": "circle"}]}
        return {"text": json.dumps(out), "usage": {"output_tokens": 10}, "stop_reason": "end_turn"}

    real_call, real_ctx = xv.claude_call, xv._context_blocks
    xv.claude_call = fake_call
    xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
    try:
        logs = []
        res = s3d.make_scenes_3d(p, None, None, lambda *a, **k: None, lambda m, *a: logs.append(m))
        assert res["made"] == ["s02", "s03"] and res["kept_ids"] == ["s01"] and res["ready"] == 3, res
        assert res["built"] == 2 and res["kept"] == 1 and "2 sections are now 3D scenes, 1 stay" in res["message"], res
        assert p.data["scenes3d"]["s01"].get("keep") and [x["kind"] for x in p.data["scenes3d_props"]] == ["rocket", "bot"]
        assert p.usage == [{"output_tokens": 10}] and p.saved
        task = calls[0]
        assert '<section id="s02" kind="scene"' in task and '<section id="s01" kind="slide"' in task
        assert "FLAT DRAWING" in task and "THE KIT" in task and "SLIDES INTO SCENES" in task and "PROPS" in task
        assert "bot: a friendly robot" in task and "never draw a logo yourself" in task
        assert "at least two out of three slides" in task
        stored = p.data["scenes3d"]["s02"]
        assert stored["src"] == s3d.scene_sources(p)["s02"] and len(stored["spec"]["objects"]) == 3
        # Up to date: no second call.
        again = s3d.make_scenes_3d(p, None, None, lambda *a, **k: None, lambda m, *a: None)
        assert len(calls) == 1 and "up to date" in again["message"]
        # A changed slide is asked again; the props are kept (not asked for twice).
        p.raw = p.raw.replace("The fund paid", "The fund paid out")
        s3d.make_scenes_3d(p, None, None, lambda *a, **k: None, lambda m, *a: None)
        assert len(calls) == 2 and '<section id="s03"' in calls[1] and '<section id="s02"' not in calls[1]
        assert "Return an empty props list." in calls[1]
        assert "THE USER'S PICKS" not in calls[1]
        # 3D scene picked on the slide Claude kept: asked again, marked, and
        # never stored as kept (it stays not built when Claude sends no objects).
        p.data["scenes3d_pick"] = {"s01": "scene"}
        res = s3d.make_scenes_3d(p, None, None, lambda *a, **k: None, lambda m, *a: None)
        assert len(calls) == 3 and '<section id="s01" kind="slide"' in calls[2] and 'user="3d">' in calls[2]
        assert "THE USER'S PICKS" in calls[2] and '<section id="s03"' not in calls[2]
        assert s3d.slide_status(p)["s01"] == "missing" and res["kept_ids"] == [], res
    finally:
        xv.claude_call, xv._context_blocks = real_call, real_ctx


def check_revise_3d() -> None:
    """Revise with Claude on a 3D scene edits its 3D description (objects, camera) from the notes."""
    p = FakeProject(RAW)
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(SPEC), "made": 100.0},
                          "s03": {"src": srcs["s03"], "spec": s3d.clean_spec(SPEC3), "made": 100.0},
                          "s01": {"src": srcs["s01"], "keep": True, "made": 100.0}}
    assert s3d.editable(p, ["s01", "s02", "s03"]) == ["s02", "s03"]
    assert s3d.summary(p)["stamp"] == 100.0
    calls = []

    def fake_call(client, blocks, *, max_tokens, schema=None, progress=None, cancel=None, on_start=None):
        calls.append(blocks)
        out = dict(SPEC, id="s02", keep_slide=False, camera=[{"at": "start", "focus": "all", "zoom": 1, "orbit": 0}])
        out["objects"] = [dict(o, x=0.5) if o["key"] == "cloud" else o for o in SPEC["objects"]]
        return {"text": json.dumps({"scenes": [out], "props": []}), "usage": {"output_tokens": 3}, "stop_reason": "end_turn"}

    real_call, real_ctx = xv.claude_call, xv._context_blocks
    xv.claude_call = fake_call
    xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
    try:
        res = s3d.revise_scenes_3d(p, None, None, lambda *a, **k: None, lambda m, *a: None, ids=["s01", "s02"],
                                   feedback="Zoom out so the cloud shows whole", stills={"s02": b"png", "s01": b"x"})
        try:
            s3d.revise_scenes_3d(p, None, None, lambda *a, **k: None, lambda m, *a: None, ids=["s01"], feedback="x")
            raise AssertionError("a slide that is not a 3D scene")
        except RuntimeError as e:
            assert "3D scene" in str(e)
    finally:
        xv.claude_call, xv._context_blocks = real_call, real_ctx
    assert res["changed"] == ["s02"] and "s02" in res["message"], res
    rec = p.data["scenes3d"]["s02"]
    assert rec["src"] == srcs["s02"] and rec["edited"].startswith("Zoom out") and rec["made"] > 100.0
    assert rec["spec"]["camera"] == [{"at": "start", "focus": "all", "zoom": 1.0, "orbit": 0.0, "shot": "wide"}], rec["spec"]["camera"]
    assert next(o for o in rec["spec"]["objects"] if o["key"] == "cloud")["x"] == 0.5
    assert s3d.summary(p)["stamp"] > 100.0 and s3d.slide_status(p)["s02"] == "built"
    content = calls[0]
    task = content[-1]["text"]
    assert "TASK: EDIT 3D SCENES" in task and "Zoom out so the cloud shows whole" in task and "CURRENT DESCRIPTION" in task
    assert '<scene id="s02"' in task and '<scene id="s01"' not in task and "THE KIT" in task
    assert sum(1 for b in content if b.get("type") == "image") == 1, "only the 3D scene's still"


def check_prompts_and_app() -> None:
    # Bots only for agents and bots; the thing itself otherwise, from a bigger kit (user 2026-11-30:
    # "using grok bot icons too much ... only use them when referring to an agent or bot ... be more creative").
    ref = s3d._reference()
    assert "A bot stands only for an AI agent or a bot" in ref and "Never use a bot for AI in general" in ref
    assert "do not give two scenes in a row the same hero kind" in ref
    for kind in ("network", "podium", "scoreboard", "gauge", "scale", "target", "ladder", "mountain", "medal"):
        assert kind in s3d.KINDS and kind in s3d.PROP_KINDS, kind
    assert s3d.KINDS["bot"].startswith("a friendly robot: ONLY for an AI agent or a bot")
    assert "this video's bot" not in s3d._task([], props=True) and "a bot only when the video is about an agent" in s3d._task([], props=True)
    assert len(s3d.clean_spec({"objects": [{"key": "lb", "kind": "scoreboard", "text": "Claude 72, GPT-5 61, Gemini 68, Grok 4 70"}]})["objects"][0]["text"]) > 40
    src = (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    assert "A bot character stands ONLY for an AI agent or a bot" in src and "never use bots for AI in general" in src
    assert "illustrated vector scenes for about half of the runtime" in src
    assert "scene (illustrated; about half of the runtime" in src
    assert "about a third of the runtime" not in src
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert '@app.route("/api/explainer/<pid>/scenes3d", methods=["POST"])' in gui
    assert 'out["scenes3d"] = _s3d.summary(p)' in gui and "scenes3d=_xv.scenes3d_for(p, comp, film_look, n)" in gui
    assert "props3d=_xv.props3d_for(p, film_look)" in gui and "props3d=props3d_for(project, look)" in src
    assert 'build3d = bool(data.get("build3d"))' in gui
    assert 'if data.get("action") == "pick":' in gui and "_s3d.set_pick(p, " in gui
    # Picking 3D scene marks the slide (▶ Go builds every marked one together); "build" builds it at once.
    # Revise with Claude edits a 3D scene's description.
    assert 'if pick == "scene" and data.get("build") and _s3d.slide_status(p).get(sid) in ("missing", "stale"):' in gui
    assert "_s3d.make_scenes_3d(proj, client, cancel, status, _xv_log, ids=[sid])" in gui
    assert "ids3d = _s3d.editable(p, ids)" in gui and "_s3d.revise_scenes_3d(" in gui
    ui = (ROOT / APPS[0] / "templates/index.html").read_text(encoding="utf-8")
    for needle in ('id="xv3dRow"', "async function xvBuild3d()", "function _xvSync3d(", "body.build3d = confirm(",
                   "s.scenes3d && [s.scenes3d.ready, s.scenes3d.stale, s.scenes3d.picks, s.scenes3d.stamp]",
                   "function _xv3dPickCell(m, running)", "action: 'pick', slide: slide, pick: pick",
                   "_xv3dPickCell(m, running), _xvProductCell(m, running), _xvGrainCell(m, running)", "_xvClipSelect(m.id, running)", "use each scene’s 🎬 Scene type menu"):
        assert needle in ui, needle
    for name in ("explainer_scenes3d.py", "explainer_styles.py", "explainer_video.py", "web_gui.py",
                 "templates/index.html", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name


def check_render(made: dict, pages: dict) -> None:
    if not xv.find_chrome():
        print("skip  3D scene render: Chrome is not installed")
        return
    from PIL import Image
    folder = Path(tempfile.mkdtemp(prefix="xv-s3d-"))
    sc = made["scenes"][0]
    t_mid = sc["objects"][1]["t"] + 0.05      # the camera still shows the whole scene
    t_before = max(0.5, sc["t0"] - 2.0)
    probe = """JSON.stringify((() => {
        const sec = document.getElementById('s02');
        const pills = Array.from(document.querySelectorAll('#s3d-labels .s3d-pill')).map(p => {
            const r = p.getBoundingClientRect();
            return {text: p.textContent, a: +p.style.opacity, x: r.left + r.width / 2, y: r.top + r.height / 2};
        });
        const cap = document.getElementById('s3d-cap');
        return {r: window.__review || null, err: window.__err || '', sec: sec ? getComputedStyle(sec).opacity : null,
                pills: pills, cap: cap ? +cap.style.opacity : null, capText: cap ? cap.textContent : ''};
    })())"""

    async def shoot(path, times):
        exe, headless_new = xv.find_chrome()
        out = []
        async with xv._Chrome(exe, headless_new) as ch:
            await ch.open(path, 1.0)
            for t in times:
                png = await ch.frame(t)
                info = json.loads(await ch.evaluate(probe))
                out.append((Image.open(io.BytesIO(png)).convert("RGB"), info))
        return out

    for look, html in pages.items():
        if look.startswith("join_"):
            continue
        page = folder / f"{look}.html"
        page.write_text(html, encoding="utf-8")
        (im0, before), (im, mid) = asyncio.run(shoot(page, [t_before, t_mid]))
        im.save(folder / f"{look}_scene.png")
        assert not mid["err"], mid["err"]
        assert before["r"]["scene"] == "" and before["r"]["sw"] == 0, before["r"]
        assert mid["r"]["scene"] == "s02" and mid["r"]["sw"] == 1, mid["r"]
        assert mid["sec"] == "0", "the flat drawing stays hidden while the diorama plays"
        bot_pill = next(x for x in mid["pills"] if x["text"] == "Research Bot")
        assert bot_pill["a"] > 0.9 and 0 < bot_pill["x"] < 1920 and 0 < bot_pill["y"] < 1080, bot_pill
        assert mid["cap"] > 0.95 and "Its own cloud computer" in mid["capText"], mid
        # The purple bot is drawn in 3D: plenty of its colour in the frame.
        def purple(img):
            return sum(1 for r, g, b in img.resize((480, 270)).getdata()
                       if 120 < r < 225 and 90 < g < 200 and b > 195 and b - g > 35 and b - r > 15)
        assert purple(im) > 300, f"{look}: {purple(im)} purple pixels"
        assert purple(im0) < purple(im) / 4, "no bot before the scene"
    # Back to back: the camera stays down across the boundary and the props stand in the world.
    a, b = made["both"]
    cut = (a["t1"] + b["t0"]) / 2
    for look in ("tilt", "island", "tabletop", "popup"):
        page = folder / f"join_{look}.html"
        page.write_text(pages["join_" + look], encoding="utf-8")
        shots = asyncio.run(shoot(page, [cut - 0.3, cut + 0.1, cut + 0.9, max(0.5, a["t0"] - 2.0)]))
        (im_a, ia), (_, ib), (im_b, ic), (_, after) = shots
        im_a.save(folder / f"join_{look}_a.png")
        im_b.save(folder / f"join_{look}_b.png")
        for info in (ia, ib, ic, after):
            assert not info["err"], info["err"]
        assert ia["r"]["scene"] == "s02" and ia["r"]["sw"] == 1, ia["r"]
        assert ib["r"]["scene"] == "s03" and ib["r"]["sw"] == 1, "the camera stays down across back-to-back scenes"
        assert "s02" in ib["r"]["shown"], "the scene before shrinks away while the next comes in"
        assert ic["r"]["scene"] == "s03" and ic["r"]["shown"] == ["s03"], ic["r"]
        assert ic["sec"] is not None
        assert ia["r"]["props"] == 3, f"{look}: the video's props stand in the world"
        assert after["r"]["scene"] == "" and after["r"]["sw"] == 0, after["r"]
    print(f"ok    3D scenes render as dioramas with labels and a caption; back to back; props ({folder})")


def check_pairs() -> None:
    """On Auto, 3D scenes come two in a row with slides around them (user,
    2026-11-28): never three in a row, no lone one; the user's pick wins."""
    P = s3d.pair_pattern
    o = [f"s{i:02d}" for i in range(1, 13)]
    built = set(o)
    shown = P(o, built, set())
    assert [k in shown for k in o] == [True, True, False] * 4, sorted(shown)     # 3D, 3D, slide, ...
    assert P(o, built, set(), gap=2) == {"s01", "s02", "s05", "s06", "s09", "s10"}
    lone = {"s01", "s03", "s04", "s05", "s06", "s07", "s09"}
    shown = P(o, lone, set())
    assert shown == {"s03", "s04", "s06", "s07"}, sorted(shown)                  # s01, s09 alone: slides
    runs, cur = [], 0
    for k in o:
        cur = cur + 1 if k in shown else 0
        runs.append(cur)
    assert max(runs) == 2
    # A slide the user set to 3D scene shows, and no pair runs into it.
    shown = P(o, built - {"s04"}, {"s04"})
    assert "s04" in shown and not ({"s02", "s03"} <= shown and "s04" in shown and "s05" in shown), sorted(shown)
    assert not {"s05", "s06"} <= shown or "s07" not in shown
    # Status: built scenes that do not fit rest as slides; the page gets only the shown ones.
    import inspect
    src = inspect.getsource(s3d.slide_status)
    assert '"rest" if (v == "built" and k not in shown) or k in lone' in src
    # An unbuilt slide on Auto with no 3D-able neighbour rests too: Update would
    # skip it, so it must not show as "not built yet" (user, 2026-11-29).
    order = ["s01", "s02", "s03", "s04", "xv-intro", "s05"]
    able = {"s02", "s04"}
    assert s3d.lone_slides(order, ["s04"], able, {}) == {"s04"}
    assert s3d.lone_slides(order, ["s04"], able, {"s04": "scene"}) == set(), "a 3D scene pick always builds"
    assert s3d.lone_slides(order, ["s04"], able | {"s05", "xv-intro"}, {}) == set()
    assert s3d.lone_slides(["s01", "s02"], ["s01"], {"s01", "s02"}, {}) == set()
    # A presenter's window that grazes a 3D scene's edge (its fade runs a few
    # hundredths of a second into the slide before) trims the scene; it used to
    # drop it, so a slide set to 3D scene played flat (user, 2026-11-29).
    sc = [{"id": "s02", "t0": 8.27, "t1": 24.03}, {"id": "s07", "t0": 53.49, "t1": 63.01},
          {"id": "s09", "t0": 70.0, "t1": 80.0}, {"id": "s10", "t0": 90.0, "t1": 92.5}]
    kept = xv.stage_scenes(sc, [[23.98, 37.11], [46.12, 53.94], [74.0, 76.0], [91.0, 92.4]])
    assert [(x["id"], x["t0"], x["t1"]) for x in kept] == [("s02", 8.27, 23.98), ("s07", 53.94, 63.01)], kept
    assert xv.stage_scenes(sc[:1], []) == sc[:1] and xv.stage_scenes(sc[:1], [])[0] is sc[0]
    # Since 2026-12-03 only a full-frame video keeps a scene flat (a presenter or a clip sits beside it).
    assert "built3d = stage_scenes(scenes3d or [], stage_flat({\"slides\": []}, None, None, more + spans))" in inspect.getsource(xv.page_html)
    mk = inspect.getsource(s3d.make_scenes_3d)
    assert "now = slide_status(project)" in mk and "now = _raw_status(project)" in mk
    assert "or sid not in shown" in inspect.getsource(s3d.payload)
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "rest: 'slide: 3D scenes go in pairs'" in html
    print("ok    3D scenes come two in a row with slides around them; a lone one or a third in a row stays a slide")


def main() -> None:
    check_pairs()
    check_clean()
    made = check_sources_and_payload()
    pages = check_page(made)
    check_claude_step()
    check_revise_3d()
    check_prompts_and_app()
    check_render(made, pages)
    print("PASS  3D scenes: scenes and most slides act out in the 3D looks, back to back, with the video's props; "
          "flat until built or after a change")


if __name__ == "__main__":
    main()
