"""🌍 The world acts (user, 2026-12-20: "The background or the actual environment that hosts the 3D objects needs to
be a little bit more relevant animated. Because all it is a bunch of objects on the path that get highlighted as the
talking happens."). In Model world a section's `world` list makes the PLACE do something on the spoken words (lights
switch on across it, buildings rise, a storm rolls in, a thing launches), and every set has life of its own.

Checks: the kinds are in the schema, the cleaner and the prompts (with the weekly report's no-verdict rule); the page
has a builder for each kind and a life for the sets; the payload times each action on its words; a real render of a
data hall: lights come on across the floor on "came online", buildings rise on "built", no page error. No network
and no Claude.

    python3 scriptcraft-app-v3/tests/test_world_acts.py
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="world-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402

xv, s3d = ts.xv, ts.s3d
JS = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")

LINES = [("s01", "xAI built the Colossus cluster in Memphis in one hundred twenty two days flat"),
         ("s02", "then the whole cluster came online at once and every rack lit up")]
RAW = "".join(f'<section id="{sid}" data-at="{" ".join(t.split()[:4])}" data-kind="scene"><div class="scene"><svg class="fill" '
              f'viewBox="0 0 1920 1080"><rect width="1920" height="1080" fill="#0c1526"/></svg></div></section>' for sid, t in LINES)


def ob(key, kind, at, label="", size=1.0):
    return {"key": key, "kind": kind, "x": 0, "z": 0, "lift": 0, "size": size, "turn": 0, "color": "", "label": label,
            "text": "", "logo": "", "shape": "", "at": at, "enter": "pop", "loop": "none"}


def spec(world, objects):
    return {"kicker": "", "title": "", "place": "memphis", "setting": "lab", "closeup": 1, "look_at": "",
            "objects": objects, "links": [], "camera": [], "overlays": [], "world": world}


SPECS = {"s01": spec([{"fx": "build_up", "at": "built the Colossus cluster", "on": "dc", "until": "", "color": ""}],
                     [ob("dc", "datacenter", "the Colossus cluster", "Colossus", 1.3)]),
         "s02": spec([{"fx": "power_on", "at": "came online at once", "on": "dc", "until": "", "color": "#4c8dff"}],
                     [ob("dc", "datacenter", "the Colossus cluster", "Colossus", 1.3)])}


class P(ts.FakeProject):
    def __init__(self):
        super().__init__(RAW)
        words, t = [], 0.4
        for _, line in LINES:
            for w in line.split():
                words.append({"text": w, "start": round(t, 3), "end": round(t + 0.3, 3)})
                t += 0.36
            t += 0.25
        self.words, self.duration = words, t + 1.5


def check_spec_and_prompts() -> None:
    scene = s3d.SCHEMA_WORLD["properties"]["scenes"]["items"]
    assert "world" in scene["required"] and s3d.schema_for(s3d.MODEL_WORLD) is s3d.SCHEMA_WORLD
    # The API refuses a schema whose grammar is too large (user, 2026-12-20: every Model world 3D build failed with
    # "The compiled grammar is too large" once the world list was in the one schema). Model world has its own,
    # lighter schema; the other looks keep theirs, with no world list. Both sizes were accepted by the API on
    # 2026-12-20 and must not grow: take a field out before adding one.
    base = s3d.SCHEMA["properties"]["scenes"]["items"]
    assert "world" not in base["properties"] and s3d.schema_for("tilt") is s3d.SCHEMA
    assert s3d.schema_fields(s3d.SCHEMA) <= 61 and s3d.schema_fields(s3d.SCHEMA_WORLD) <= 59, s3d.SCHEMA_FIELDS
    assert s3d.SCHEMA_WORLD["properties"]["props"]["items"] == {"type": "string"}
    assert "leave_how" not in scene["properties"]["objects"]["items"]["properties"]
    assert [p["kind"] + ":" + p["text"] for p in s3d.clean_props(["laptop: Grok", "Rocket", "person", "nope"])] == ["laptop:Grok", "rocket:"]
    item = scene["properties"]["world"]["items"]
    assert item["properties"]["fx"]["enum"] == list(s3d.WORLD_FX) and set(item["required"]) == set(item["properties"])
    got = s3d.clean_world([{"fx": "power_on", "at": "came online", "on": "d c!", "until": "", "color": "#4c8dff"},
                           {"fx": "power_on", "at": "again"}, {"fx": "dragons"},
                           {"fx": "quake", "at": "x", "until": "later", "color": "red"}, {"fx": "storm"}])
    assert got == [{"fx": "power_on", "at": "came online", "on": "dc", "until": "", "color": "#4c8dff"},
                   {"fx": "quake", "at": "x", "on": "", "until": "", "color": ""}], got
    assert s3d.clean_spec({"objects": []})["world"] == [] and s3d._full({})["world"] == []
    ref = s3d._reference(s3d.MODEL_WORLD)
    for need in ("THE WORLD ACTS", "power_on:", "ACT OUT THE LINE, LITERALLY", "NEVER A VERDICT", "weekly Elon update",
                 "pulse on its sheet"):
        assert need in ref, need
    assert "{world_kinds}" not in ref and "ACT OUT THE LINE" not in s3d._reference("tilt")
    print("ok    world actions are in the schema, the cleaner (one of a kind, two a section, quick ones never last) and "
          "the Model world prompt, with the weekly report's no-verdict rule")


def check_page() -> None:
    acts = set(re.findall(r"^    ACT\.(\w+) = function", JS, re.M))
    assert acts == set(s3d.WORLD_FX), sorted(set(s3d.WORLD_FX) ^ acts)
    lives = set(re.findall(r"^    LIFE\.(\w+) = ", JS, re.M))
    assert lives == set(s3d.SETTINGS), sorted(set(s3d.SETTINGS) ^ lives)
    assert "buildWorldActs();" in JS and "if (LOOK === 'model-world') animateWorld(t, cur);" in JS
    for name in ("explainer_scenes3d.py", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the page builds every world action and gives each set its life; the container has the same files")


def check_payload_and_render() -> None:
    p = P()
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {sid: {"src": srcs[sid], "spec": s3d.clean_spec(SPECS[sid])} for sid, _ in LINES}
    p.data["scenes3d_pick"] = {sid: "scene" for sid, _ in LINES}
    comp = p.compile()
    sc = {x["id"]: x for x in s3d.payload(p, comp)}
    said = next(w["start"] for i, w in enumerate(p.words) if [x["text"] for x in p.words[i:i + 3]] == ["came", "online", "at"])
    act = sc["s02"]["world"][0]
    assert act["fx"] == "power_on" and act["on"] == "dc" and act["until"] is None and abs(act["t"] - said) < 0.05, act
    if not xv.find_chrome():
        print("skip  world actions render: no Chrome")
        return
    from PIL import Image
    page = Path(tempfile.mkdtemp(prefix="world-")) / "w.html"
    page.write_text(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=list(sc.values())),
                    encoding="utf-8")
    b0 = sc["s01"]["world"][0]["t"]
    times = [b0 - 0.1, b0 + 2.5, act["t"] - 0.1, act["t"] + 2.0]

    async def shoot():
        exe, hn = xv.find_chrome()
        out = []
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            for t in times:
                png = await ch.frame(t)
                info = json.loads(await ch.evaluate("JSON.stringify({err: window.__err || '', look: (window.__review || {}).look})"))
                out.append((Image.open(io.BytesIO(png)).convert("RGB").resize((480, 270)), info))
        return out
    shots = asyncio.run(shoot())
    for _, info in shots:
        assert not info["err"] and info["look"] == "model-world", info

    def count(img, test):
        return sum(1 for px in img.getdata() if test(*px))

    def blue(r, g, b):          # the lights that came on (#4c8dff)
        return b > 200 and b - r > 90 and g > 110
    def white(r, g, b):         # the white model buildings that rose
        return r > 225 and g > 220 and b > 210
    before, after = count(shots[2][0], blue), count(shots[3][0], blue)
    assert after > before + 150, ("lights come on across the floor", before, after)
    assert count(shots[1][0], white) > count(shots[0][0], white) + 800, "buildings rise out of the plate"
    print(f"ok    a real render: buildings rise on \"built\" and lights come on across the floor on \"came online\" "
          f"({before} -> {after} lit pixels); no page error")


if __name__ == "__main__":
    check_spec_and_prompts()
    check_page()
    check_payload_and_render()
