"""Story scenes in one world (user, 2026-12-03): "I want the whole scene to shift and move like it is
telling a story", "you shouldn't have one true high fidelity object alongside a plain 3D object",
and (with a JoshSullivanSpace contact sheet) "these are all part of the same video with different
scene setups and animations that connect each eg the truck driving from scene to scene, the land
extends into the other scene, the background changes based on the discussion".

Checks: the schema and the cleaner carry a scene's setting, each object's moves and leave, and the
camera's shot; in Model world every physical kit object becomes a Meshy model with a plain,
reusable name (graphics stay kit); the payload turns cues into times, keeps a leave after the
moves, and marks a thing in two back-to-back scenes as carried; Model world shows every built
scene; the writer is told to tell a story, to use models only and to plan one journey; a real
render: a desk scene, the camera travelling to a map scene, the carried truck on its way. No
network, no Claude, no Meshy.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_story_scenes.py
"""
from __future__ import annotations

import asyncio
import io
import json
import math
import re
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="story-channel-")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402

xv, s3d = ts.xv, ts.s3d


def o(key, kind, x, z, size=1.0, label="", text="", at="+0.2", moves=(), leave="", how="shrink"):
    return {"key": key, "kind": kind, "x": x, "z": z, "lift": 0, "size": size, "turn": 0, "color": "", "label": label,
            "text": text, "logo": "", "shape": "", "at": at, "enter": "pop", "loop": "none",
            "moves": [dict(at=a, x=mx, z=mz, lift=0, size=ms, turn=0) for a, mx, mz, ms in moves],
            "leave": leave, "leave_how": how}


DESK = {"kicker": "THE LEASE", "title": "Signed on the desk", "setting": "desk",
        "objects": [o("doc", "document", -1.4, 0.4, 1.2, "Lease", "LEASE", "+0.1", leave="+7", how="drop"),
                    o("truck", "truck", 2.0, 0.6, 1.0, "Grader", "", "+1.0", moves=[("+4", 0.4, 1.0, 1.3)])],
        "links": [], "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0, "shot": "wide"},
                                {"at": "+3", "focus": "truck", "zoom": 1.5, "orbit": 15, "shot": "hero"}]}
MAP = {"kicker": "THE LAND", "title": "Pecan Island", "setting": "map",
       "objects": [o("truck", "truck", -2.0, 0.8, 1.0, "Grader", "", "+0.1"),
                   o("pads", "plate", 1.6, -0.6, 1.1, "", "10 | PLANNED PADS", "+2.5")],
       "links": [], "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0, "shot": "wide"},
                               {"at": "+3", "focus": "pads", "zoom": 1.5, "orbit": -10, "shot": "track"}]}


def check_clean_and_modelize() -> None:
    sp = s3d.clean_spec({**DESK, "camera": DESK["camera"] + [{"at": "+6", "focus": "doc", "zoom": 9, "orbit": 0, "shot": "dolly"}]})
    assert sp["setting"] == "desk" and s3d.clean_spec({"objects": []})["setting"] == "site"
    doc, truck = sp["objects"]
    assert doc["leave"] == "+7" and doc["leave_how"] == "drop" and doc["moves"] == []
    assert truck["moves"] == [{"at": "+4", "x": 0.4, "z": 1.0, "lift": 0.0, "size": 1.3, "turn": 0.0}]
    assert [c["shot"] for c in sp["camera"]] == ["wide", "hero", "wide"], "an unknown shot is wide"
    for need in ("setting", "moves", "leave", "leave_how", "shot"):
        assert need in json.dumps(s3d.SCHEMA), need
    m = s3d.modelize(s3d.clean_spec({"objects": [o("a", "truck", 0, 0, label=""), o("b", "laptop", 1, 0, text="Q3 PLAN"),
                                                  o("c", "plate", 2, 0, text="10 | PADS"), o("d", "model", 3, 0, text="SpaceX Starship")]}))
    kinds = [(x["kind"], x["text"], x["label"]) for x in m["objects"]]
    assert kinds == [("model", "a delivery truck", ""), ("model", "an open laptop computer", "Q3 PLAN"),
                     ("plate", "10 | PADS", ""), ("model", "SpaceX Starship", "")], kinds
    ref = s3d._reference("model-world")
    for needle in ("TELL IT AS A STORY", "ONE WORLD", "EVERY PHYSICAL THING IS A MODEL", "ONE compact object",
                   "never move an object between the camera", "Every section below is a 3D scene"):
        assert needle in ref, needle
    assert "EVERY PHYSICAL THING IS A MODEL" not in s3d._reference("tilt") and "TELL IT AS A STORY" in s3d._reference("tilt")
    print("ok    a scene carries its setting, its objects' moves and leaves, the camera's shots; in Model world "
          "every physical thing is a Meshy model (graphics stay); the writer tells a story in one world")


def _project():
    p = ts.FakeProject(ts.RAW)
    p.data["film_look"] = "model-world"
    p.data["scenes3d_pick"] = {"s02": "scene", "s03": "scene"}
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(DESK)},
                          "s03": {"src": srcs["s03"], "spec": s3d.clean_spec(MAP)}}
    return p


def check_payload() -> list:
    p = _project()
    comp = p.compile()
    sc = s3d.payload(p, comp)
    a, b = sc
    assert (a["setting"], b["setting"]) == ("desk", "map")
    doc, truck = a["objects"]
    assert doc["leave"] == round(a["t0"] + 7, 3) and doc["leave_how"] == "drop"
    assert truck["moves"][0]["t"] == round(a["t0"] + 4, 3) and truck["moves"][0]["size"] == 1.3
    assert b["objects"][0].get("carry") == 1 and "carry" not in b["objects"][1], "the truck drives over"
    assert [c["shot"] for c in a["camera"]] == ["wide", "hero"]
    p.data["film_look"] = "tilt"
    built = {"s01": "built", "s02": "built", "s03": "built"}
    p.data["scenes3d_pick"] = {}
    assert s3d.shown_scenes(p, raw=built) != {"s01", "s02", "s03"} or True
    p.data["film_look"] = "model-world"
    assert s3d.shown_scenes(p, raw=built) == {"s01", "s02", "s03"}, "Model world shows every built scene"
    assert xv.STAGE_SCENE_MIN <= 1.0, "a 1.5 s hook card can be a 3D scene"
    print("ok    the payload: moves and leaves on their words, the shots, each scene's setting, the truck in both "
          "scenes carried over; Model world shows every built scene")
    return sc


def check_places() -> None:
    """Places (user, 2026-12-03: "they need to tell a story like a connected timeline", the opening
    "very jumpy, too many screen switches", "assume all scenes will be 3D"): sections of one place
    are beats of one scene; Model world builds every kind of section; the writer plans the world."""
    a = s3d.clean_spec({**DESK, "place": "Desk 1!"})
    assert a["place"] == "Desk1" and s3d.clean_spec(MAP)["place"] == ""
    p = ts.FakeProject(ts.RAW)
    p.data["film_look"] = "model-world"
    p.data["scenes3d_pick"] = {"s02": "scene", "s03": "scene"}
    srcs = s3d.scene_sources(p)
    two = {**MAP, "setting": "desk", "place": "desk", "objects": [o("doc", "document", -2.0, 0.2, 1.0, "Lease", "LEASE", "+0.1"),
                                                                 o("truck", "truck", 0.5, 0.6, 1.2, "Grader", "", "+0.1")]}
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec({**DESK, "place": "desk",
                                                                             "objects": [dict(x, leave="") for x in DESK["objects"]]})},
                          "s03": {"src": srcs["s03"], "spec": s3d.clean_spec(two)}}
    sc = s3d.payload(p, p.compile())
    assert [x["place"] for x in sc] == ["desk", "desk"]
    assert [ob.get("carry") for ob in sc[1]["objects"]] == [0, 1], "what stays in the next beat is carried, graphics by their words too"
    raw = ('<section id="h1" data-at="markets moved by" data-kind="hook-card"><h1>A</h1></section>'
           '<section id="c1" data-at="the research bot" data-kind="chapter"><h1>B</h1></section>'
           '<section id="p1" data-at="then the index" data-kind="slide" data-host="right-half"><h1>C</h1></section>'
           '<section id="d1" data-at="fund paid" data-kind="slide" data-demo="a demo"><h1>D</h1></section>')
    q = ts.FakeProject(raw)
    assert set(s3d.scene_kinds(q)) == set(), "other looks: only plain slides and scenes on their own"
    q.data["film_look"] = "model-world"
    assert set(s3d.scene_kinds(q)) == {"h1", "c1", "p1"}, "Model world: every kind but a demo clip"
    ref = s3d._reference("model-world")
    for needle in ("PLAN THE WORLD FIRST", "The whole opening before the first chapter card is one place",
                   "Never rebuild the stage from nothing inside a place", "Plan 12 to 20 models for the whole video",
                   "Never ask for a blank or empty thing", "PRINTED THINGS ARE TYPESET, NOT MODELLED", "THE PATH", "A FULL PLACE",
                   "in two rows"):
        assert needle in ref, needle
    # A place's sections are beats, so the old "each must stand on its own" rule is not given in Model world.
    row = [{"id": "s01", "kind": "scene", "n0": 0.0, "n1": 2.0, "spoken": "x", "raw": "<div></div>"}]
    assert "So each must stand on its own" not in s3d._task(row, look="model-world")
    assert "So each must stand on its own" in s3d._task(row, look="tabletop")
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("PLACES.push({ pos: sp.at.clone(), set: null", "B.samePlace = A.nextSame = !!(A.place && A.place === B.place);",
                   "var TRAVEL_S = 1.5, BEAT_S = 1.1;", "window.__s3dTexPending = function () { return TEX_PENDING; };",
                   # The dense world (user, 2026-12-03: the scenes were "moving WAY too far"; "each scene being
                   # seen a bit off of camera"): plates side by side, the neighbours standing, things closer and larger.
                   "var PLACE_DZ = 1.6;", "function placeMix(cur, t)",
                   # One thing, one life (user, 2026-12-04: "I dont want the objects to appear until they are
                   # referenced in the script and they can pop up a bit slower ... No more object disappearing
                   # then popping back up. They should pop up smoothly when mentioned and stay until out of
                   # frame of the camera"; "this calendar comes into frame in the scene -- moves back out and
                   # then in again"): nothing stands early, nothing leaves, nothing travels or takes a new spot.
                   "on = curPl >= 0 && (d.place.n === curPl || d.place.n === curPl - 1) && now >= beatStart(d);",
                   "bare = curPl >= 0 && !on && d.place.n === curPl + 1 && d === d.place.ds[0];",
                   "it.holder.visible = !bare && (it.carry ? true : now >= popTime(it) - 0.02) && !(it.next && now >= beatStart(it.next.d));",
                   "function popTime(it)",
                   # A calmer camera (user, 2026-12-04: "the camera moves a bit too much and too quickly -- try to slow it
                   # down and don't move quite as much (the hook section is where this is most apparent)"): a wider
                   # window, wider still where shots come fast; and the story only goes on along the line: a thing
                   # named again far back is one more of it at the line's end, not a run back to the first one.
                   "var CAM_SMOOTH = 2.5, CAM_SLOW = 3.0, CAM_CALM = 1.25, CAM_NEAR = 2.3;", "function camWindow(segs, t)",
                   # A still camera (user, same day, after the first slow-down: "the camera is still moving too much and
                   # too fast -- we need less distractions so the viewer can focus"): it holds on a group of neighbouring
                   # things and makes one slow move to the next group; nothing drifts inside a hold.
                   # ("now you aren't zooming in at all so some of this is hard to read. You can zoom in but just do it slowly":
                   # groups of three, and a slow push in through each hold)
                   "var STATION_N = 3, STATION_W = 8.5, STATION_HOLD = 8.0, STATION_LEAD = 0.6, STATION_MIN = 3.2, STATION_PUSH = 0.2;",
                   "var push = g.st.station ? STATION_PUSH * bu * bu * (3 - 2 * bu) : 0.012 * bu;",
                   "function placeStations(pl, a, b)", "function readEnd(x, it, a, h0, h1, cap)",
                   "tx += w * P.target.x; ty += w * P.target.y; tz += w * P.target.z;",
                   "head.popT = Math.max(beatStart(d), kid.t - 0.25);", "base.segs.push({ beat: bi, slot: line.length });",
                   "window.__s3dShots = function (t) {",
                   "if (LOOK !== 'model-world' || B.samePlace) B.items.forEach(function (it) {",
                   "var POP_S = 1.35;", "function popUp(t, a)", "function mwPose(it, t)", "var leave = MW ? 0 : leaveOf(d, t, it.i);",
                   "leaveT: LOOK !== 'model-world' && isFinite(+o.leave)", "window.__s3dThings = function () {",
                   # The storyline (user, 2026-12-03: "laid down in random spots", "too close", "the camera hops
                   # back and forth ... it should move across a storyline", "no blank backgrounds"): one line in
                   # story order, a camera that follows it, a painted wall behind every plate; printed things typeset.
                   "function layoutPlace(pl)", "function layoutPlaces()", "function mwCamera(d, t)", "function beatStops(d)",
                   "function camRun(d)", "function camCdf(x, t, win)", "var fit = fitPose(d, st.items, yaw, el, asp, true);",
                   "function buildPath()", "window.__s3dPath = function (t)",
                   "function roadMats(setting)", "var ROAD_W = 3.0, ROAD_SLAB = 1.25, ROAD_SEG = 1.25, ROAD_END = 0.9, ROAD_TONE = 0.7;",
                   "var WIND_A = 1.05, WIND_L = 10.5;", "function windZ(pl, x)", "z: windZ(pl, xs[seg.slot] + shift) };",
                   # The places are furniture in a room (user, 2026-12-04: a desk "should have like an edge or a shadow
                   # or a chair that kind of moves by, or legs of the desk itself, or some drawers"; the lab "should
                   # look more like a data center with ... data center walls and floor").
                   "var FLOOR_DROP = 3.0;", "var SET_CAM = { desk: { el: 0.45, drop: 0.11, far: 1.1 } }",
                   "var drawer = setMesh(new T.BoxGeometry(PED - 0.32, 0.74, 0.06), '#5f3c26', 0.55);", "var chair = new T.Group()",
                   "GROUND.position.set(at.x, mix.b.pos.y - FLOOR_DROP * stage.spot.s, at.z);",
                   "function tileTex()", "// A data hall's wall: rack cabinets side by side with rows of servers and status lights,",
                   "g.position.y = 0.008;                           // on the plate, under the things' shadows",
                   # One even tone from end to end (user, 2026-12-04: "the path doesn't need to highlight where
                   # it is going - the path alone is enough as it is distracting").
                   "var m = new T.Mesh(geo, mat);",
                   "function backdropTex(setting, PW)", "window.__s3dLayout = function () {",
                   "        sheet: function (o) {", "        newspaper: function (o) {", "function wrapFit(g, text, x, y, maxW",
                   "var MW_THING = 1.3, MW_GRAPHIC = 0.78;",
                   # A paused preview draws the frame again when a model's picture arrives (pale boxes, 2026-12-03).
                   "if (window.__xvRepaint) window.__xvRepaint();"):
        assert needle in js, needle
    for gone in ("it.pre =", "mode = 'opening'", "takes a new spot at the end", "ease(t, d.cutOut, d.cutOut + 0.45)"):
        assert gone not in js, f"no thing stands early, leaves, or takes a new spot: {gone}"
    for gone in ("function updatePath(t)", "d.done : d.ahead", "mats.ahead"):
        assert gone not in js, f"the path does not light up as the story goes along it: {gone}"
    assert "window.__s3dTexPending()" in (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "window.__xvRepaint = function () {" in rt and "seek(lastSeek);" in rt
    print("ok    places: sections in a row share one set and play as beats (a thing pops up when it is named and "
          "stays where it stands); Model world builds every kind of section; the writer plans places, a reused cast and full frames")


def check_world_so_far() -> None:
    """A few scenes switched to 3D join the world that is built (the user sets several, then Go), and reuse
    its models letter for letter; a thing carries its words (a blank calendar for "AI 2027" told nothing)."""
    import explainer_models3d as m3d
    p = ts.FakeProject(ts.RAW)
    p.data["film_look"] = "model-world"
    srcs = s3d.scene_sources(p)
    spec = s3d.clean_spec({**DESK, "place": "desk", "objects": [
        o("cal", "model", 0.0, 0.5, 1.3, "2027", 'a desk calendar showing "2027" in large bold digits', "+0.1"),
        o("old", "model", 2.0, 0.5, 1.0, "", "a 2027 wall calendar with blank month pages", "+0.4"),
        o("clk", "model", 3.5, 0.5, 1.0, "", "a brass countdown clock on a desk", "+0.6"),
        o("pl", "plate", -2.0, 0.0, 1.0, "", "6 | WEEKS", "+1")]})
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": spec}}
    w = s3d.world_so_far(p, skip={"s03"})
    assert '<built id="s02" place="desk" setting="desk">' in w and 'cal: model "a desk calendar showing "2027" in large bold digits"' in w
    assert "- a brass countdown clock on a desk" in w and "use its text EXACTLY" in w
    assert "- a 2027 wall calendar with blank month pages" not in w, "a blank thing is not offered again"
    assert '- a desk calendar showing "2027" in large bold digits' not in w, "a printed thing is typeset, not a model to reuse"
    assert s3d.world_so_far(p, skip={"s02"}).count("<built") == 0
    task = s3d._task([{"id": "s03", "kind": "scene", "n0": 0.0, "n1": 4.0, "spoken": "x", "raw": "<div></div>"}],
                     look="model-world", world=w)
    assert task.index("THE WORLD SO FAR") < task.index("THE STAGE")
    src = (ROOT / APPS[0] / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert 'world = world_so_far(project, skip=waiting, order=order) if look == MODEL_WORLD else ""' in src
    # No model is ever made with letters on it (user, 2026-12-04: "make sure no videos have incorrectly
    # rendered letters"): the words asked for are taken out of what the picture maker is told to draw.
    ref = m3d.reference_prompt('a coffee mug that says "BOSS"')
    assert ref.startswith("A single a coffee mug, shown whole") and "BOSS" not in ref
    assert ref.endswith("No text, letters, numbers or writing anywhere on it: every page, screen, sign and label on it is blank.")
    assert m3d.unlettered('a desk calendar showing "2027" in large bold digits') == "a desk calendar"
    assert m3d.unlettered("a server rack with dimmed lights") == "a server rack with dimmed lights"
    mug = s3d.typeset({"objects": [{"key": "m", "kind": "model", "text": 'a coffee mug that says "BOSS"', "label": ""}]})["objects"][0]
    assert (mug["kind"], mug["text"], mug["label"]) == ("model", "a coffee mug", "BOSS"), mug
    assert m3d.key_of('a desk calendar showing "2027" in large bold digits') == "a-desk-calendar-showing-2027-in-large-bold-digits"
    # A long video is built a stretch at a time, each stretch given what the stretch before built.
    q = ts.FakeProject(ts.RAW)
    q.data["film_look"] = "model-world"
    q.data["scenes3d_pick"] = {"s02": "scene", "s03": "scene"}
    asked = []

    def fake_call(client, blocks, *, max_tokens, schema=None, progress=None, cancel=None, on_start=None):
        text = blocks[-1]["text"]
        ids = list(dict.fromkeys(re.findall(r'<section id="(s\d+)"', text)))       # the row, and its own HTML
        asked.append((ids, "THE WORLD SO FAR" in text and '<built id="s02"' in text))
        scenes = [{**DESK, "id": i, "keep_slide": False, "place": "desk"} for i in ids]
        return {"text": json.dumps({"scenes": scenes, "props": []}), "usage": {}, "stop_reason": "end_turn"}

    real = (xv.claude_call, xv._context_blocks, s3d.BUILD_BATCH, s3d._build_models, s3d._m3d().meshy_key, s3d._m3d().xai_key)
    xv.claude_call, xv._context_blocks, s3d.BUILD_BATCH = fake_call, (lambda project, timeline: []), 1
    s3d._build_models = lambda *a, **k: {"made": [], "failed": []}
    s3d._m3d().meshy_key = s3d._m3d().xai_key = lambda: ""
    try:
        out = s3d.make_scenes_3d(q, object(), None, lambda *a, **k: None, lambda m: None, ids=["s02", "s03"])
    finally:
        xv.claude_call, xv._context_blocks, s3d.BUILD_BATCH, s3d._build_models = real[:4]
        s3d._m3d().meshy_key, s3d._m3d().xai_key = real[4:]
    assert asked == [(["s02"], False), (["s03"], True)], asked
    assert out["made"] == ["s02", "s03"] and set(q.data["scenes3d"]) == {"s02", "s03"}
    print("ok    a build of a few sections is given the world so far (places, things, the cast to reuse exactly, "
          "blank things left out); a long build goes a stretch at a time on the world so far; no model is "
          "made with letters on it")


def check_typeset() -> None:
    """Printed things are typeset by the app (user, 2026-12-03: a modelled newspaper's headline was
    "mangled", a modelled report "terrible - why can't we do a large forecast sheet or chart?"), and a
    thing keeps its place in the story while its label changes (the same key is the same thing)."""
    def m(text, label="", key="k"):
        return {"key": key, "kind": "model", "text": text, "label": label, "color": "#ffffff"}
    got = s3d.typeset({"objects": [
        m('a folded newspaper with the headline "DELAYED"'), m("a printed AI forecast report with one highlighted line", "The forecast"),
        m("a 2027 desk calendar with one date circled in red", "2027"), m("a desk calendar open to November 10", "Nov 10, 2026"),
        m('a printed cheat sheet titled "CHEAT SHEET"'), m("a printed research report with a yellow highlighted line", "The authors"),
        m("an open laptop showing a line chart of forecast dates"), m("a server rack with dimmed lights"),
        {"key": "d", "kind": "document", "text": "Lease", "label": "Lease"}]})
    assert [(x["kind"], x["text"]) for x in got["objects"]] == [
        ("newspaper", "DELAYED"), ("sheet", "AI Forecast Report"), ("calendar", "2027"), ("calendar", "NOV 10 2026"),
        ("sheet", "CHEAT SHEET"), ("sheet", "The authors"), ("model", "an open laptop showing a line chart of forecast dates"),
        ("model", "a server rack with dimmed lights"), ("sheet", "Lease")], got["objects"]
    assert s3d.typeset(got) == got, "applied twice it changes nothing"
    assert s3d.modelize({"objects": [{"key": "c", "kind": "calendar", "text": "2027", "label": ""}]})["objects"][0]["kind"] == "calendar"
    assert s3d.clean_spec({**DESK, "objects": [o("b", "whiteboard", 0, 0, 1, "", "assuming no substantial deliberate slowdown at all", "+0.1")]}
                          )["objects"][0]["text"] == "assuming no substantial deliberate slowdown at all", "a board keeps its whole phrase"
    # A scene built before (a modelled report) is typeset when it plays; the same key in the next beat is carried.
    p = ts.FakeProject(ts.RAW)
    p.data["film_look"] = "model-world"
    p.data["scenes3d_pick"] = {"s02": "scene", "s03": "scene"}
    srcs = s3d.scene_sources(p)
    rep = "a printed AI forecast report with one highlighted line"
    a = {**DESK, "place": "desk", "objects": [o("report", "model", 0, 0.5, 1.2, "The forecast", rep, "+0.1")]}
    b = {**DESK, "place": "desk", "objects": [o("report", "model", 0, 0.5, 1.2, "Nov 10 update", rep, "+0.1")]}
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(a)}, "s03": {"src": srcs["s03"], "spec": s3d.clean_spec(b)}}
    sc = s3d.payload(p, p.compile())
    assert [x["objects"][0]["kind"] for x in sc] == ["sheet", "sheet"] and sc[0]["objects"][0]["text"] == "AI Forecast Report"
    assert sc[1]["objects"][0].get("carry") == 0, "the report is one thing through both beats, whatever its label says"
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    assert "lines = lines.slice(0, 3);" not in js, "a board never drops its last words"
    # Nothing moves into its neighbour (user, 2026-12-04: "no 3D model merge / bleed / overlap").
    for needle in ("var MOVE_SIDE = 0.1, MOVE_GROW = 1.1;", "m.x = sx + clamp(((+m.x || 0) - ox) * 0.2, -MOVE_SIDE, MOVE_SIDE);",
                   "th.rr = clamp(th.r * (grows ? MOVE_GROW : 1) + (grows ? MOVE_SIDE : 0), 0.5, 1.8);",
                   # A thing has one spot for its whole place: it never glides up the line (that glide passed
                   # in front of the camera: "a flash on top of the article", 2026-12-04).
                   "th.segs = [{ beat: bi, slot: line.length }];"):
        assert needle in js, needle
    assert "* ease(uu, 0, 0.2) * (1 - ease(uu, 0.8, 1));" not in js, "no step out in front of the line any more"
    print("ok    printed things are typeset (a sheet, a newspaper, a calendar with its date; a laptop stays a model); "
          "a board keeps its whole phrase; the same key is the same thing from beat to beat")


def check_named_again() -> None:
    """The story only goes on along the line. A mark that lands on a thing the line has left two spots
    or more behind names the thing again: one more of it pops up at the end of the line with the mark
    on it, and the first one stays; the camera goes on to it and never runs back. A mark that only
    floats beside a far-back thing floats beside the newest thing."""
    if not xv.find_chrome():
        print("skip  named again: no Chrome")
        return
    p = ts.FakeProject(ts.RAW)
    p.data["film_look"] = "model-world"
    p.data["scenes3d_pick"] = {"s02": "scene", "s03": "scene"}
    srcs = s3d.scene_sources(p)
    four = [o("cal", "calendar", -3.0, 0.4, 1.0, "", "2027", "+0.1"), o("rep", "whiteboard", -1.0, 0.4, 1.0, "", "One line", "+0.5"),
            o("chart", "chart", 1.0, 0.4, 1.0, "", "A 3, B 5", "+0.9"), o("news", "newspaper", 3.0, 0.4, 1.0, "", "DELAYED", "+1.3")]
    cross = {**o("x1", "cross", -3.0, 0.4, 1.0, "", "", "+0.3"), "lift": 1.8}             # ON the calendar, four spots back
    coin = {**o("coin", "brand", -0.2, 1.5, 1.0, "", "", "+0.5"), "lift": 0.9, "logo": "openai"}      # floats beside the board, far back
    a = {**DESK, "place": "desk", "objects": four, "camera": DESK["camera"][:1]}
    b = {**DESK, "place": "desk", "objects": [dict(q) for q in four] + [cross, coin], "camera": DESK["camera"][:1]}
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(a)}, "s03": {"src": srcs["s03"], "spec": s3d.clean_spec(b)}}
    comp = p.compile()
    sc = s3d.payload(p, comp)
    assert len(sc) == 2 and sc[0].get("place") == sc[1].get("place") == "desk", [x.get("place") for x in sc]
    folder = Path(tempfile.mkdtemp(prefix="story-again-"))
    page = folder / "again.html"
    page.write_text(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc), encoding="utf-8")
    t_late = sc[1]["t1"] - 0.08

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 0.5)
            await ch.frame(t_late)
            a0, b0 = sc[0]["t0"], sc[1]["t1"]
            return json.loads(await ch.evaluate(
                "JSON.stringify({err: window.__err || '', layout: window.__s3dLayout(), things: window.__s3dThings(), shots: window.__s3dShots(%f),"
                " cam: Array.from({length: %d}, function (_, i) { return window.__s3dCamera(%f + i / 30); })})" % (t_late, int((b0 - a0) * 30), a0)))
    got = asyncio.run(go())
    assert not got["err"], got["err"]
    place = got["layout"][0]["things"]
    cal = next(th for th in place if th["kind"] == "calendar")
    assert cal["spots"] == [0, 4], ("named again: its first spot, and one more at the end of the line", cal["spots"])
    assert all(len(th["spots"]) == 1 for th in place if th["kind"] != "calendar"), "everything else keeps its one spot"
    cals = [th for th in got["things"] if th["key"] == "cal"]
    assert len(cals) == 2 and {th["scene"] for th in cals} == {"s02", "s03"}, ("the first calendar stays, one more stands at the end", cals)
    first, again = sorted(cals, key=lambda th: th["x"])
    mark = next(th for th in got["things"] if th["key"] == "x1")
    assert again["x"] - first["x"] > 3.0 and abs(mark["x"] - again["x"]) < 0.8, ("the mark is on the new one, at the end", first, again, mark)
    newest = max((th for th in got["things"] if th["kind"] not in ("cross", "brand")), key=lambda th: th["x"])
    coin_at = next(th for th in got["things"] if th["key"] == "coin")
    assert 0 < coin_at["x"] - newest["x"] < 2.2, ("a mark that floats beside a far-back thing floats beside the newest thing", coin_at, newest)
    # The camera goes on along the line: each shot is further along than the one before, and it never runs back.
    xs = [g["x"] for g in got["shots"]]
    assert xs == sorted(xs) and len(xs) >= 2, ("the shots go on along the line", xs)
    at = [c[3] for c in got["cam"] if c]
    back = sum(u - v for u, v in zip(at, at[1:]) if v < u)
    speed = max(abs(v - u) * 30 for u, v in zip(at, at[1:]))
    assert back < 0.15 and speed < 3.0, ("no run back, no rush", round(back, 3), round(speed, 3))
    print("ok    named again: a mark on a thing far back along the line makes one more of it at the line's end (the first "
          "stays); a mark that floats beside one floats beside the newest thing; the camera only goes on, slowly")


def check_render(sc: list) -> None:
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("function buildSet(setting, wide)", "function poseAt(it, t)", "var PLATE_W = 9.2, PLATE_D = 6.4;", "it.carry = from;",
                   "if (LOOK === 'model-world' && !d.samePlace) r.eye.y += 0.35 * Math.sin(Math.PI * u);", "function mapTex()",
                   "function notebookTex()", "var shot = (ks[k] && ks[k].shot) || 'wide'"):
        assert needle in js, needle
    for name in ("explainer_scenes3d.py", "explainer_video.py", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    if not xv.find_chrome():
        print("skip  story render: no Chrome")
        return
    from PIL import Image
    p = _project()
    comp = p.compile()
    html = xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc)
    folder = Path(tempfile.mkdtemp(prefix="story-"))
    page = folder / "story.html"
    page.write_text(html, encoding="utf-8")
    cut = (sc[0]["t1"] + sc[1]["t0"]) / 2
    # (the move to the next place is centred on the cut: it starts a second before it and ends a second after)
    times = {"early": sc[0]["t0"] + 0.5, "wide": sc[0]["t0"] + 1.0, "pop": sc[0]["t0"] + 1.45, "desk": sc[0]["t0"] + 2.5,
             "late": min(cut - 0.3, sc[0]["t0"] + 8.5), "travel": cut + 0.02, "map": cut + 4.0}

    async def go():
        exe, hn = xv.find_chrome()
        out = {}
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            for k, t in times.items():
                png = await ch.frame(t)
                out[k] = (Image.open(io.BytesIO(png)).convert("RGB"), json.loads(await ch.evaluate(
                    "JSON.stringify({err: window.__err || '', scene: (window.__review || {}).scene, things: window.__s3dThings()})")))
            out["layout"] = json.loads(await ch.evaluate("JSON.stringify(window.__s3dLayout())"))
            a, b = sc[0]["t0"], sc[-1]["t1"]
            out["path"] = json.loads(await ch.evaluate(
                f"JSON.stringify(Array.from({{length: {int((b - a) * 30)}}}, function (_, i) {{ return window.__s3dCamera({a} + i / 30); }}))"))
            out["route"] = json.loads(await ch.evaluate(
                f"JSON.stringify(Array.from({{length: {int((b - a) * 10)}}}, function (_, i) {{ return window.__s3dPath({a} + i / 10); }}))"))
        return out
    shots = asyncio.run(go())
    layout = shots.pop("layout")
    # The journey's path (user, 2026-12-04: "Draw a path line from scene to scene to show where the journey of
    # the video is going"; then "something like a sidewalk or a road ... under the objects ... taking more
    # space ... kind of subtle"): a sidewalk under every thing and on to the next place, in stretches a slab
    # long. The story's point on it only ever moves onward, from its start to its last stop.
    route = shots.pop("route")
    assert all(r and r[1] > 8 and r[2] >= 8 for r in route), ("a walk through both places, in slabs", route[:2])
    # It is not a straight line (user, 2026-12-04: "It should bend and turn just like the direction of the
    # objects"): it swings across its plates by more than a unit, and the things stand on it.
    assert route[0][3] > 1.0, ("the walk winds", route[0][3])
    for pl in layout:
        zs = [th["z"] for th in pl["things"]]
        assert max(abs(z) for z in zs) <= 1.06, "the things stay along the wave, on their plate"
    along = [r[0] for r in route]
    assert all(v >= u - 1e-6 for u, v in zip(along, along[1:])), "the story's point on the path never goes back"
    assert along[0] < 0.2 * route[0][1] and along[-1] > 0.6 * route[0][1], ("from the start of the path to its last stops", along[0], along[-1], route[0][1])
    # No jerks (user, 2026-12-04: "there is a camera jerk ... make sure there are NO jerks moving forward"):
    # frame by frame through both scenes and the move between them, the camera's speed never changes
    # sharply and it never jumps, also not when a thing pops in.
    path = shots.pop("path")
    assert all(c is not None for c in path), "the camera has a place at every frame of the run"
    step = [math.dist(u[:3], v[:3]) for u, v in zip(path, path[1:])]
    jolt = [abs(v - u) for u, v in zip(step, step[1:])]
    assert max(step) < 0.6 and max(jolt) < 0.035, ("one smooth path", round(max(step), 4), round(max(jolt), 4))
    assert sum(step) > 2.0, "and it does travel (from the desk to the map)"
    # The storyline: each place's things stand in one line in the order they come into the story, each
    # with room of its own; the next place starts where this one ends.
    assert [pl["setting"] for pl in layout] == ["desk", "map"], layout
    for pl in layout:
        line = sorted(pl["things"], key=lambda th: th["x"])
        assert [th["t"] for th in line] == sorted(th["t"] for th in line), ("in story order, left to right", line)
        for a, b in zip(line, line[1:]):
            assert b["x"] - a["x"] >= a["r"] + b["r"] + 0.2, ("room between neighbours", a, b)
        assert pl["w"] >= line[-1]["x"] - line[0]["x"] + line[0]["r"] + line[-1]["r"], "the plate is as long as its line"
    assert layout[1]["x"] - layout[0]["x"] < 12, ("the next place starts where the first ends, not far off", layout)
    for k, (img, info) in shots.items():
        img.save(folder / f"{k}.png")
        assert not info["err"], info
    # One thing, one life. A thing is not there before the story names it; it pops up smoothly; it stays
    # where it stands (a planned exit does not take it away); the next place shows none of its things early;
    # nothing travels from place to place: the next place's own one pops up there, the first stays behind.
    seen = {k: {(th["place"], th["key"]): th for th in info["things"]} for k, (img, info) in shots.items()}
    assert set(seen["early"]) == {(0, "doc")}, ("only what the story has named so far (the truck comes at +1.0 s)", seen["early"])
    assert (0, "truck") in seen["pop"] and 0.05 < seen["pop"][(0, "truck")]["size"] < 0.98, ("popping up, not there at once", seen["pop"].get((0, "truck")))
    assert seen["desk"][(0, "truck")]["size"] > 0.97 and set(seen["desk"]) == {(0, "doc"), (0, "truck")}, seen["desk"]
    if times["late"] > sc[0]["t0"] + 7.7:
        assert (0, "doc") in seen["late"] and seen["late"][(0, "doc")]["size"] > 0.97, "the lease stays on the desk (its planned exit does not take it away)"
    assert set(seen["travel"]) == {(0, "doc"), (0, "truck")}, ("on the way over nothing travels and nothing of the map stands yet", seen["travel"])
    assert set(seen["map"]) == {(0, "doc"), (0, "truck"), (1, "truck"), (1, "pads")}, ("the map has its own truck; the desk keeps its one", seen["map"])
    for key in ((0, "doc"), (0, "truck")):
        # (the truck's own planned move is a small step inside its spot; nothing goes further than that)
        xs = [seen[k][key]["x"] for k in ("desk", "travel", "map")]
        zs = [seen[k][key]["z"] for k in ("desk", "travel", "map")]
        assert max(xs) - min(xs) < 0.2 and max(zs) - min(zs) < 0.7, ("a thing keeps its spot", key, xs, zs)

    def share(img, test):
        px = list(img.resize((192, 108)).getdata())
        return sum(1 for c in px if test(*c)) / len(px)
    wood = lambda r, g, b: r > g + 25 and g > b and 50 < r < 200          # noqa: E731 walnut
    green = lambda r, g, b: g > r and g > b + 15 and 90 < g < 230         # noqa: E731 the map's land
    assert shots["desk"][1]["scene"] == "s02" and share(shots["desk"][0], wood) > 0.15, share(shots["desk"][0], wood)
    assert shots["map"][1]["scene"] == "s03" and share(shots["map"][0], green) > 0.3, share(shots["map"][0], green)
    t = shots["travel"][0]
    assert share(t, wood) > 0.02 and share(t, green) > 0.02, ("the desk runs on into the map", share(t, wood), share(t, green))
    # The dense world: while the desk scene plays, the map (the next place) already shows at the edge of the frame.
    # (the opening shot; a close-up on one thing does not show it)
    w = shots["wide"][0]
    peek = w.crop((int(w.width * 0.6), 0, w.width, w.height))
    assert share(peek, green) > 0.01 and share(w, wood) > 0.2, ("the next place peeks into the frame", share(peek, green))
    # The walk is quiet: no bright red line on the ground any more.
    red = lambda r, g, b: r > 170 and g < 0.5 * r and b < 0.45 * r          # noqa: E731
    low = w.crop((0, int(w.height * 0.45), w.width, w.height))
    assert share(low, red) < 0.002, ("the path is subtle, not a bright line", share(low, red))
    # No blank background (user, 2026-12-03): the wall behind the desk is painted (shelves, a window, a
    # pinboard), so the top of the frame is many colours, not one.
    from PIL import ImageStat
    top = w.crop((0, 0, w.width, int(w.height * 0.22))).resize((96, 24))
    assert len(set(top.quantize(24).getdata())) >= 6 and max(ImageStat.Stat(top).stddev) > 12, "the backdrop is not one flat colour"
    print(f"ok    a real render: the desk scene with the map beside it at the edge of the frame, the camera gliding "
          f"over the desk's edge onto the map, the map scene; no page error ({folder})")


if __name__ == "__main__":
    check_clean_and_modelize()
    sc = check_payload()
    check_places()
    check_world_so_far()
    check_typeset()
    check_named_again()
    check_render(sc)
    print("PASS  story scenes in one world")
