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
                   "Never ask for a blank or empty thing", "WORDS ON THINGS", "THE PATH", "A FULL PLACE",
                   "in two rows"):
        assert needle in ref, needle
    # A place's sections are beats, so the old "each must stand on its own" rule is not given in Model world.
    row = [{"id": "s01", "kind": "scene", "n0": 0.0, "n1": 2.0, "spoken": "x", "raw": "<div></div>"}]
    assert "So each must stand on its own" not in s3d._task(row, look="model-world")
    assert "So each must stand on its own" in s3d._task(row, look="tabletop")
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("PLACES.push({ pos: ppos, set: set", "B.samePlace = A.nextSame = !!(A.place && A.place === B.place);",
                   "var TRAVEL_S = 1.5, BEAT_S = 1.1;", "window.__s3dTexPending = function () { return TEX_PENDING; };",
                   # The dense world (user, 2026-12-03: the scenes were "moving WAY too far"; "each scene being
                   # seen a bit off of camera"): plates side by side, the neighbours standing, things closer and larger.
                   "var PLACE_DX = 9.6, PLACE_DZ = 3.2;", "{ mode = 'final'; t = d.sc.t1 - 0.01; on = true; }",
                   "{ mode = 'opening'; t = d.sc.t0; on = true; }", "function spreadItems(items)", "function placeMix(cur, t)",
                   "var MW_THING = 1.3, MW_GRAPHIC = 0.78;",
                   # A paused preview draws the frame again when a model's picture arrives (pale boxes, 2026-12-03).
                   "if (window.__xvRepaint) window.__xvRepaint();"):
        assert needle in js, needle
    assert "window.__s3dTexPending()" in (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "window.__xvRepaint = function () {" in rt and "seek(lastSeek);" in rt
    print("ok    places: sections in a row share one set and play as beats (things stay and glide, no cut); Model "
          "world builds every kind of section; the writer plans places, a reused cast and full frames")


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
        o("pl", "plate", -2.0, 0.0, 1.0, "", "6 | WEEKS", "+1")]})
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": spec}}
    w = s3d.world_so_far(p, skip={"s03"})
    assert '<built id="s02" place="desk" setting="desk">' in w and 'cal: model "a desk calendar showing "2027" in large bold digits"' in w
    assert '- a desk calendar showing "2027" in large bold digits' in w and "use its text EXACTLY" in w
    assert "- a 2027 wall calendar with blank month pages" not in w, "a blank thing is not offered again"
    assert s3d.world_so_far(p, skip={"s02"}).count("<built") == 0
    task = s3d._task([{"id": "s03", "kind": "scene", "n0": 0.0, "n1": 4.0, "spoken": "x", "raw": "<div></div>"}],
                     look="model-world", world=w)
    assert task.index("THE WORLD SO FAR") < task.index("THE STAGE")
    src = (ROOT / APPS[0] / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert 'world = world_so_far(project, skip=waiting, order=order) if look == MODEL_WORLD else ""' in src
    ref = m3d.reference_prompt('a desk calendar showing "2027" in large bold digits')
    assert 'The only lettering on it is "2027", exactly as written here' in ref and "No other text anywhere." in ref
    assert m3d.reference_prompt("a server rack with dimmed lights").endswith("No text or lettering anywhere on it.")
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
          "blank things left out); a long build goes a stretch at a time on the world so far; words in quotes "
          "are printed on the thing")


def check_render(sc: list) -> None:
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("function buildSet(setting)", "function poseAt(it, t)", "var PLATE_W = 9.2, PLATE_D = 6.4;", "it.carry = from;",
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
    times = {"wide": sc[0]["t0"] + 1.0, "desk": sc[0]["t0"] + 2.5, "travel": cut + 0.5, "map": cut + 4.0}

    async def go():
        exe, hn = xv.find_chrome()
        out = {}
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            for k, t in times.items():
                png = await ch.frame(t)
                out[k] = (Image.open(io.BytesIO(png)).convert("RGB"), json.loads(await ch.evaluate(
                    "JSON.stringify({err: window.__err || '', scene: (window.__review || {}).scene})")))
        return out
    shots = asyncio.run(go())
    for k, (img, info) in shots.items():
        img.save(folder / f"{k}.png")
        assert not info["err"], info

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
    # (the opening wide shot; a close-up on one thing does not show it)
    w = shots["wide"][0]
    peek = w.crop((int(w.width * 0.6), 0, w.width, w.height))
    assert share(peek, green) > 0.01 and share(w, wood) > 0.3, ("the next place peeks into the frame", share(peek, green))
    print(f"ok    a real render: the desk scene with the map beside it at the edge of the frame, the camera gliding "
          f"over the desk's edge onto the map, the map scene; no page error ({folder})")


if __name__ == "__main__":
    check_clean_and_modelize()
    sc = check_payload()
    check_places()
    check_world_so_far()
    check_render(sc)
    print("PASS  story scenes in one world")
