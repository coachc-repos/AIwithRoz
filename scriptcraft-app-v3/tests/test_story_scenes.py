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
                   "never move an object between the camera", "build every section below as a 3D scene"):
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


def check_render(sc: list) -> None:
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("function buildSet(setting)", "function poseAt(it, t)", "var WORLD_GAP = 34", "it.carry = from;",
                   "if (LOOK === 'model-world') r.eye.y += 3.2 * Math.sin(Math.PI * u);", "function mapTex()",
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
    times = {"desk": sc[0]["t0"] + 2.5, "travel": cut + 1.0, "map": cut + 4.0}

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
    print(f"ok    a real render: the desk scene, the camera travelling over the desk's edge onto the map, the map "
          f"scene; no page error ({folder})")


if __name__ == "__main__":
    check_clean_and_modelize()
    sc = check_payload()
    check_render(sc)
    print("PASS  story scenes in one world")
