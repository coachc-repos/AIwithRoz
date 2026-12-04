"""Custom 3D models of the script's own things (user, 2026-12-02: "I want more customized 3D
objects being rendered through each scene").

Checks: a model is clamped to what the engine builds (known shapes, sizes, at most 600 pieces
after repeats); the shared library (one file per thing, by name); the scene writer is told to
use kind model for named things; after the 3D scenes are written each new thing is designed
once by Claude (stubbed), never twice, and a failure leaves a plain stand-in; the page gets each
model with its object; a real render builds the parts (and a missing model is a crate).

Meshy (user picked it, 2026-12-02): a GLB becomes the page's compact mesh (the scene graph's
transforms baked in, strided data read, the texture a JPEG data URI); one Meshy task per thing
against a fake Meshy (the request, the polling, the download, the errors in plain words, the key
never saved in the library); with a key Meshy makes each thing once and Claude's parts stand in
when it fails; a real render of a textured Meshy model. No network, no paid model, no credits.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_models3d.py
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import math
import os
import struct
import sys
import tempfile
from pathlib import Path

_CH = tempfile.mkdtemp(prefix="m3d-channel-")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = _CH
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="m3d-settings-")) / "settings.json")
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402

xv, s3d = ts.xv, ts.s3d
import explainer_models3d as m3d  # noqa: E402

m3d.meshy_key = lambda: ""              # no Meshy unless a check fakes it
m3d.xai_key = lambda: ""                # and no Grok reference pictures (text to 3D)


def part(shape, size, pos, color="#d23c2c", finish="matte", points=(), count=1, step=(0, 0, 0), turn=0, text=""):
    return {"what": shape, "shape": shape, "size": list(size), "points": [list(p) for p in points], "pos": list(pos),
            "rot": [0, 0, 0], "color": color, "finish": finish, "repeat": {"count": count, "step": list(step), "turn": turn},
            "text": text}


RED_THING = {"name": "Big red test crate", "looks_like": "a red block with a blue tank", "span": 2.0, "motion": "none",
             "parts": [part("box", (2, 1.2, 1), (0, 0.6, 0), "#e01b1b", "satin", text="TEST"),
                       part("cylinder", (0.3, 0.3, 1.4), (0, 1.9, 0), "#1b4fe0", "steel"),
                       part("lathe", (0, 0, 0), (1.4, 0, 0), "#1be05a", points=[(0, 0), (0.3, 0), (0.2, 1), (0, 1.2)]),
                       part("cone", (0.25, 0.6, 0), (-0.7, 0, 0.6), "#333333", count=4, turn=90)]}


def check_clean() -> None:
    bad = {"name": "x", "span": 99, "motion": "dance", "parts": [
        part("box", (1, 1, 1), (0, 0, 0), color="red"),                  # bad colour: a grey
        part("dodecahedron", (1, 1, 1), (0, 0, 0)),                      # unknown shape: dropped
        part("lathe", (0, 0, 0), (0, 0, 0), points=[(0, 0)]),             # too few points: dropped
        part("extrude", (0, 0, 0.2), (0, 0, 0), points=[(0, 0), (1, 0), (1, 1)]),
        part("box", (0, 1, 1), (0, 0, 0)),                                # zero size: dropped
        part("box", (1, 1, 1), (999, 0, 0), count=500)]}                  # clamped: 64 copies, pos 100
    m = m3d.clean_model(bad, "x")
    assert [p["shape"] for p in m["parts"]] == ["box", "extrude", "box"], m["parts"]
    assert m["parts"][0]["color"] == "#cfcfcf" and m["span"] == 4.0 and m["motion"] == "none"
    assert m["parts"][2]["repeat"]["count"] == 64 and m["parts"][2]["pos"][0] == 100 and m["meshes"] == 66
    many = {"parts": [part("box", (1, 1, 1), (0, 0, 0), count=64) for _ in range(20)]}
    assert m3d.clean_model(many)["meshes"] <= m3d.MAX_MESHES
    assert m3d.key_of("SpaceX Starship (on its mount)!") == "spacex-starship-on-its-mount"
    print("ok    a model is clamped: known shapes, real sizes, a hex colour, at most 64 copies a part and 600 pieces")


def check_sizes() -> None:
    """Real sizes (2026-12-03: a brake pedal stood as tall as a building): one Claude call; each model
    gets a stage span from its real size (small things stay readable), asked once."""
    m3d.save("Test pedal", dict(m3d.clean_model(RED_THING, "Test pedal")))
    m3d.save("Test tower", dict(m3d.clean_model(RED_THING, "Test tower")))
    asked = []
    keep = xv.claude_call
    xv.claude_call = lambda client, blocks, **k: asked.append(blocks[0]["text"]) or {
        "text": json.dumps({"things": [{"name": "Test pedal", "meters": 0.25}, {"name": "Test tower", "meters": 120}]}),
        "usage": {"output_tokens": 20}, "stop_reason": "end_turn"}
    try:
        got = m3d.size_models(object(), ["Test pedal", "Test tower"])
    finally:
        xv.claude_call = keep
    assert len(asked) == 1 and got["Test pedal"] == 0.25 and got["Test tower"] == 120
    assert m3d.load("Test pedal")["span"] == 1.0 and m3d.load("Test tower")["span"] == m3d.stage_span(120) > 2.0
    assert m3d.stage_span(1.75) < m3d.stage_span(4.5) < m3d.stage_span(50) <= 2.6 and m3d.stage_span(0.01) == 1.0
    assert m3d._record("Test pedal")["sized"] is True
    for nm in ("Test pedal", "Test tower"):
        m3d._path(nm).unlink()
    print("ok    real sizes: one Claude call, a pedal stays readable, a rocket stands tall, each model asked once")


def check_library_and_design() -> None:
    calls = []

    def fake_stream(client, kwargs, progress, cancel, on_start):
        user = kwargs["messages"][0]["content"]
        calls.append(user)
        assert kwargs["output_config"]["format"]["schema"] == m3d.SCHEMA and "3D modeler" in kwargs["system"]
        if "Broken" in user:
            return {"text": json.dumps({"name": "b", "looks_like": "", "span": 1, "motion": "none", "parts": []}),
                    "usage": {}, "stop_reason": "end_turn"}
        return {"text": json.dumps(dict(RED_THING, name=user.split("\n")[0][20:])), "usage": {"output_tokens": 900},
                "stop_reason": "end_turn"}
    keep = xv._claude_stream
    xv._claude_stream = fake_stream
    keep_size = m3d.size_models
    m3d.size_models = lambda client, names, cancel=None: {}     # its own check (check_sizes)
    logs = []
    try:
        specs = [{"kicker": "Starbase", "title": "The tower", "objects": [
                     {"kind": "model", "text": "Big red test crate"}, {"kind": "rocket", "text": ""},
                     {"kind": "model", "text": "big red TEST crate"}, {"kind": "model", "text": "Broken thing"}]}]
        assert set(m3d.wanted(specs)) == {"big-red-test-crate", "broken-thing"}
        res = m3d.ensure_models(object(), specs, log=lambda msg, *a: logs.append(msg))
        assert res["made"] == ["Big red test crate"] and "Broken thing" in res["failed"], res
        assert any("Starbase The tower" in c for c in calls), "the scene's caption goes along as context"
        again = m3d.ensure_models(object(), specs, log=lambda msg, *a: logs.append(msg))
        assert again["made"] == [] and len(calls) == 3, "a model is designed once"
        m3d.ensure_models(object(), specs, redo={"big-red-test-crate"})
        assert len(calls) == 5, "redo makes it again (the broken one is retried too)"
    finally:
        xv._claude_stream = keep
        m3d.size_models = keep_size
    lib = m3d.library()
    assert [x["key"] for x in lib] == ["big-red-test-crate"] and lib[0]["parts"] == 4
    assert (Path(_CH) / "models3d" / "big-red-test-crate.json").is_file()
    assert any("3D model made: Big red test crate" in x for x in logs) and any("not made" in x for x in logs)
    print("ok    the library: one file per thing in the channel folder; each new thing designed once by Claude "
          "(the scene's caption as context), never twice; a failure is logged and the scene keeps a stand-in")


def check_scene_writer() -> None:
    assert "model" in s3d.KINDS and "'SpaceX Starship on its launch mount'" in s3d.KINDS["model"]
    ref = s3d._reference()
    assert "THE SCRIPT'S OWN THINGS" in ref and "not rocket for Starship" in ref and "EVERY 3D scene has one model as its hero" in ref and "Never a kit kind as the hero" in ref
    spec = s3d.clean_spec({"objects": [{"key": "s", "kind": "model", "text": "SpaceX Starship on its launch mount at Starbase, Texas"}]})
    assert spec["objects"][0]["text"] == "SpaceX Starship on its launch mount at Starbase, Texas"
    # The scene build designs the models its scenes use (never failing the build).
    got = {}

    class P:
        def add_usage(self, u):
            got.setdefault("usage", []).append(u)
    keep = m3d.ensure_models
    m3d.ensure_models = lambda client, specs, status, log, cancel: {"made": ["X"], "failed": {}, "usage": [{"output_tokens": 5}]}
    try:
        assert s3d._build_models(P(), object(), [spec], lambda *a, **k: None, lambda *a, **k: None, None)["made"] == ["X"]
        m3d.ensure_models = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down"))
        assert s3d._build_models(P(), object(), [spec], lambda *a, **k: None, lambda *a, **k: None, None)["made"] == []
    finally:
        m3d.ensure_models = keep
    assert got["usage"] == [{"output_tokens": 5}]
    src = (ROOT / APPS[0] / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert src.count("_build_models(project, client, [store") == 2, "after a build and after a revise"
    print("ok    the scene writer uses kind model for the script's named things (one name per thing); the build "
          "designs the new models and adds their cost; a failure never stops the 3D build")


def check_page() -> None:
    p = ts.FakeProject(ts.RAW)
    srcs = s3d.scene_sources(p)
    spec = s3d.clean_spec({"kicker": "K", "title": "T", "objects": [
        {"key": "a", "kind": "model", "x": 0, "z": 0.5, "size": 1.6, "text": "Big red test crate", "at": "+0.1", "label": "Crate"},
        {"key": "b", "kind": "model", "x": 2.5, "z": 0, "size": 1, "text": "Never designed thing", "at": "+0.2"}],
        "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0}]})
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": spec}}
    p.data["scenes3d_pick"] = {"s02": "scene"}
    comp = p.compile()
    sc = s3d.payload(p, comp)
    a, b = sc[0]["objects"]
    assert a["model"]["name"] and len(a["model"]["parts"]) == 4 and a["model"]["span"] == 2.0
    assert b["model"] is None, "not in the library: the page shows a plain crate"
    if not xv.find_chrome():
        print("skip  model render: no Chrome")
        return
    from PIL import Image
    folder = Path(tempfile.mkdtemp(prefix="m3d-"))
    out = {}
    for look in ("model-world", "tilt"):
        page = folder / f"{look}.html"
        page.write_text(xv.page_html(comp, mode="render", film_look=look, words=p.words, scenes3d=sc), encoding="utf-8")

        async def shoot(page=page):
            exe, hn = xv.find_chrome()
            async with xv._Chrome(exe, hn) as ch:
                await ch.open(page, 1.0)
                png = await ch.frame(sc[0]["t0"] + 1.6)
                return png, await ch.evaluate("JSON.stringify({err: window.__err || '', scene: (window.__review || {}).scene})")
        png, info = asyncio.run(shoot())
        info = json.loads(info)
        img = Image.open(io.BytesIO(png)).convert("RGB")
        img.save(folder / f"{look}.png")
        small = img.resize((480, 270)).getdata()
        red = sum(1 for r, g, bl in small if r > 150 and g < 90 and bl < 90)
        blue = sum(1 for r, g, bl in small if bl > 140 and r < 110 and g < 150 and bl - r > 60)
        out[look] = (info, red, blue)
        assert not info["err"] and info["scene"] == "s02", info
        assert red > 150, f"{look}: the red block of the model ({red} px)"
        assert blue > 15, f"{look}: its blue steel tank ({blue} px)"
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    assert "function buildModel(m)" in js and "model: function (o, seed)" in js and "LatheGeometry" in js and "ExtrudeGeometry" in js
    for name in ("explainer_models3d.py", "explainer_scenes3d.py", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print(f"ok    the page gets each model with its object and builds its parts in any 3D look (a missing one is a "
          f"crate); no page error ({folder})")


def check_key() -> None:
    """The Meshy key goes in 🔑 API Keys like the others: saved, never shown (a masked hint), cleared."""
    import web_gui
    settings = Path(tempfile.mkdtemp(prefix="m3d-keys-")) / "settings.json"
    keep_path, keep_env = web_gui.SCRIPTCRAFT_SETTINGS_PATH, os.environ.pop("MESHY_API_KEY", None)
    web_gui.SCRIPTCRAFT_SETTINGS_PATH = settings
    try:
        c = web_gui.app.test_client()
        r = c.post("/api/keys", json={"meshy_api_key": "msy_test_key_123456789"})
        assert r.status_code == 200 and r.get_json()["success"], r.get_json()
        assert json.loads(settings.read_text())["meshy_api_key"] == "msy_test_key_123456789"
        assert web_gui._meshy_key() == "msy_test_key_123456789"
        g = c.get("/api/keys").get_json()
        assert g["keys"]["meshy_api_key"].endswith("6789") and "msy_test" not in json.dumps(g), g["keys"]
        assert g["present"]["meshy_api_key"] and g["sources"]["meshy_api_key"] == "saved"
        c.post("/api/keys", json={"clear": ["meshy_api_key"]})
        assert not web_gui._meshy_key() and not c.get("/api/keys").get_json()["present"]["meshy_api_key"]
    finally:
        web_gui.SCRIPTCRAFT_SETTINGS_PATH = keep_path
        os.environ.pop("MESHY_API_KEY", None)
        if keep_env is not None:
            os.environ["MESHY_API_KEY"] = keep_env
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert 'id="modalMeshyApiKey"' in ui and ui.count("['modalMeshyApiKey','meshy_api_key']") == 2
    assert "clearSavedKey('meshy_api_key')" in ui and "setSrc('src_meshy', srcMap.meshy_api_key);" in ui
    print("ok    the Meshy key goes in 🔑 API Keys: saved, never shown back (a masked hint), cleared like the others")


# --- Meshy -----------------------------------------------------------------------------------

def texture_png(w=64, h=64) -> bytes:
    """Left half magenta, right half green: easy to find in a render."""
    from PIL import Image
    im = Image.new("RGB", (w, h), (0, 200, 0))
    im.paste((230, 0, 230), (0, 0, w // 2, h))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def cube_glb(png: bytes, extra_required=()) -> bytes:
    """A unit cube, 24 vertices (a face each), positions and normals interleaved (stride 24),
    UVs apart, 16-bit indices, a PNG base colour texture; its node turned 90° about y and moved
    (1, 2, 3) under a parent scaled 2."""
    verts, uvs, idx = [], [], []
    for n in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
        u = (0, 1, 0) if n[1] == 0 else (0, 0, 1)
        v = _cross(n, u)
        base = len(verts)
        for su, sv, uv in ((-1, -1, (0, 1)), (1, -1, (1, 1)), (1, 1, (1, 0)), (-1, 1, (0, 0))):
            verts.append(tuple(0.5 * n[k] + 0.5 * su * u[k] + 0.5 * sv * v[k] for k in range(3)) + n)
            uvs.append(uv)
        idx += [base, base + 1, base + 2, base, base + 2, base + 3]
    inter = b"".join(struct.pack("<6f", *vt) for vt in verts)
    uvb = b"".join(struct.pack("<2f", *uv) for uv in uvs)
    ib = struct.pack(f"<{len(idx)}H", *idx)
    ib += b"\0" * ((4 - len(ib) % 4) % 4)
    binb = inter + uvb + ib + png
    binb += b"\0" * ((4 - len(binb) % 4) % 4)
    o_uv, o_i, o_png = len(inter), len(inter) + len(uvb), len(inter) + len(uvb) + len(ib)
    c45 = math.cos(math.pi / 4)
    js = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
          "nodes": [{"scale": [2, 2, 2], "children": [1]},
                    {"rotation": [0, c45, 0, c45], "translation": [1, 2, 3], "mesh": 0}],
          "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                                      "indices": 3, "material": 0}]}],
          "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0},
                                                  "metallicFactor": 1, "roughnessFactor": 0.2}}],
          "textures": [{"source": 0}], "images": [{"bufferView": 3, "mimeType": "image/png"}],
          "buffers": [{"byteLength": len(binb)}],
          "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": len(inter), "byteStride": 24},
                          {"buffer": 0, "byteOffset": o_uv, "byteLength": len(uvb)},
                          {"buffer": 0, "byteOffset": o_i, "byteLength": len(idx) * 2},
                          {"buffer": 0, "byteOffset": o_png, "byteLength": len(png)}],
          "accessors": [{"bufferView": 0, "componentType": 5126, "count": 24, "type": "VEC3"},
                        {"bufferView": 0, "byteOffset": 12, "componentType": 5126, "count": 24, "type": "VEC3"},
                        {"bufferView": 1, "componentType": 5126, "count": 24, "type": "VEC2"},
                        {"bufferView": 2, "componentType": 5123, "count": len(idx), "type": "SCALAR"}]}
    if extra_required:
        js["extensionsRequired"] = list(extra_required)
    jb = json.dumps(js).encode()
    jb += b" " * ((4 - len(jb) % 4) % 4)
    total = 12 + 8 + len(jb) + 8 + len(binb)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(jb), b"JSON") + jb
            + struct.pack("<I4s", len(binb), b"BIN\0") + binb)


def unpack(mesh: dict, prim: dict):
    """The mesh's positions, normals and UVs as the page reads them."""
    import array
    lo, hi = mesh["box"][:3], mesh["box"][3:]
    q = array.array("h", base64.b64decode(prim["pos"]))
    pos = [lo[k % 3] + (q[k] + 32767) / 65534 * (hi[k % 3] - lo[k % 3]) for k in range(len(q))]
    nq = array.array("b", base64.b64decode(prim["nrm"]))
    nrm = [v / 127 for v in nq]
    uq = array.array("H", base64.b64decode(prim["uv"]))
    ub = prim["uvbox"]
    uv = [(ub[1] + uq[k] / 65535 * (ub[3] - ub[1])) if k % 2 else (ub[0] + uq[k] / 65535 * (ub[2] - ub[0]))
          for k in range(len(uq))]
    idx = array.array("H", base64.b64decode(prim["idx"]))
    return pos, nrm, uv, list(idx)


def check_glb() -> None:
    glb = cube_glb(texture_png())
    mesh = m3d.glb_to_mesh(glb)
    assert mesh["v"] == 1 and mesh["verts"] == 24 and mesh["tris"] == 12 and len(mesh["prims"]) == 1
    prim = mesh["prims"][0]
    pos, nrm, uv, idx = unpack(mesh, prim)
    # World = scale 2 * (turn 90° about y, then move (1, 2, 3)): x' = 2 * (z + 1), z' = 2 * (-x + 3).
    assert [round(v, 3) for v in mesh["box"]] == [1.0, 3.0, 5.0, 3.0, 5.0, 7.0], mesh["box"]
    x, y, z = 0.5, -0.5, -0.5                                    # vertex 0 of the +x face
    want = (2 * (z + 1), 2 * (y + 2), 2 * (-x + 3))
    assert all(abs(pos[k] - want[k]) < 1e-3 for k in range(3)), (pos[:3], want)
    assert [round(v, 2) for v in nrm[:3]] == [0.0, 0.0, -1.0], "the +x normal turns to -z"
    assert [round(v, 3) for v in uv[:2]] == [0.0, 1.0] and idx[:6] == [0, 1, 2, 0, 2, 3] and not prim["i32"]
    assert prim["tex"].startswith("data:image/jpeg;base64,") and prim["metal"] == 0.3 and prim["rough"] == 0.45
    from PIL import Image
    im = Image.open(io.BytesIO(base64.b64decode(prim["tex"].split(",", 1)[1])))
    assert im.size == (64, 64) and im.getpixel((5, 30))[0] > 180 and im.getpixel((60, 30))[1] > 150
    big = Image.new("RGB", (3000, 1500), (10, 20, 30))
    buf = io.BytesIO()
    big.save(buf, "PNG")
    big_tex = m3d.glb_to_mesh(cube_glb(buf.getvalue()))["prims"][0]["tex"]
    assert Image.open(io.BytesIO(base64.b64decode(big_tex.split(",", 1)[1]))).size == (2048, 1024)
    assert m3d.mesh_span(mesh) == 1.6 and m3d.mesh_span({"box": [0, 0, 0, 1, 5, 1]}) == 2.6 \
        and m3d.mesh_span({"box": [0, 0, 0, 4, 1, 1]}) == 2.0
    for bad, why in ((b"not a glb at all, sorry", "Not a"), (cube_glb(texture_png(), ["KHR_draco_mesh_compression"]), "compressed"),
                     (glb[:400], "")):
        try:
            m3d.glb_to_mesh(bad)
            raise AssertionError("a bad GLB must fail")
        except AssertionError:
            raise
        except Exception as e:  # noqa: BLE001
            assert why in str(e), e
    print("ok    a GLB becomes the page's mesh: transforms baked in, strided data read, 16-bit positions, 8-bit "
          "normals, the texture a JPEG (at most 2048 px); a bad or compressed file fails in plain words")


class Resp:
    def __init__(self, code=200, body=None, content=b"", headers=None):
        self.status_code, self._body, self.content, self.headers = code, body, content, headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


class FakeMeshy:
    """Meshy's API as the app uses it: start a task, poll it, download the GLB."""
    def __init__(self, glb: bytes, start=None, polls=None, glb_url="https://assets.meshy.ai/t/model.glb"):
        self.glb, self.calls = glb, []
        self.start = start or Resp(202, {"id": "task-1", "status": "PENDING"}, headers={"Retry-After": "3"})
        self.polls = list(polls or [Resp(200, {"id": "task-1", "status": "IN_PROGRESS", "progress": 40}, headers={"Retry-After": "1"}),
                                    Resp(200, {"id": "task-1", "status": "SUCCEEDED", "progress": 100, "consumed_credits": 30,
                                               "output": {"model_urls": {"glb": glb_url}}})])

    def post(self, url, json=None, timeout=None, headers=None):
        self.calls.append(("POST", url, json, headers))
        return self.start

    def get(self, url, timeout=None, headers=None):
        self.calls.append(("GET", url, None, headers))
        if "/tasks/" in url:
            return self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]
        if "/balance" in url:
            return Resp(200, {"balance": 3070})
        return Resp(200, content=self.glb)


KEY = "msy_fake_key_for_tests_0001"


def check_meshy_make() -> None:
    glb = cube_glb(texture_png())
    fake, sleeps, pct = FakeMeshy(glb), [], []
    rec = m3d.meshy_make("Test cube rover", "Mars", KEY, None, pct.append, http=fake, sleep=sleeps.append)
    verb, url, body, headers = fake.calls[0]
    assert verb == "POST" and url == "https://api.meshy.ai/openapi/v2/text-to-3d"
    assert headers == {"Authorization": f"Bearer {KEY}"}
    assert body["prompt"].startswith("Test cube rover. An accurate, realistic 3D model") and len(body["prompt"]) <= 800
    assert "No ground, base, stand, background, people, text or logos." in body["prompt"]
    assert body["should_texture"] is True and body["texture_model"] == "meshy-7" and body["ai_model"] == "latest"
    assert body["should_remesh"] is True and body["topology"] == "triangle" and body["target_formats"] == ["glb"]
    assert 100 <= body["target_polycount"] <= 300000 and "mode" not in body
    assert fake.calls[1][1] == "https://api.meshy.ai/openapi/v2/tasks/task-1" and pct == [40] and sleeps == [2.0]
    assert fake.calls[-1][1] == "https://assets.meshy.ai/t/model.glb" and fake.calls[-1][3] is None, \
        "the key never goes to the download host"
    lib = Path(_CH) / "models3d"
    assert (lib / "test-cube-rover.glb").read_bytes() == glb and (lib / "test-cube-rover.mesh.json").is_file()
    assert rec["mesh"] == "test-cube-rover" and rec["meshy"]["credits"] == 30 and rec["meshy"]["tris"] == 12
    assert rec["span"] == rec["mesh_span"] == 1.6 and m3d.load("Test cube rover")
    for f in lib.iterdir():
        assert KEY.encode() not in f.read_bytes(), f"the key is never saved ({f.name})"
    assert [x["key"] for x in m3d.library() if x["mesh"]] == ["test-cube-rover"], "a .mesh.json is not a model"

    def fails(fake, want, cancel=None):
        try:
            m3d.meshy_make("Other thing", "", KEY, cancel, http=fake, sleep=lambda s: None)
        except m3d.MeshyError as e:
            assert want in str(e), (want, str(e))
            assert KEY not in str(e)
            return
        raise AssertionError(f"expected: {want}")
    fails(FakeMeshy(glb, start=Resp(401, {"message": "Invalid API key"})), "Meshy refused the key (401)")
    fails(FakeMeshy(glb, start=Resp(402, {"message": "no credits"})), "out of credits (402)")
    fails(FakeMeshy(glb, start=Resp(403, {})), "moderation blocked")
    fails(FakeMeshy(glb, polls=[Resp(200, {"status": "FAILED", "task_error": {"message": "prompt too vague"}})]),
          "Meshy could not make it: prompt too vague")
    fails(FakeMeshy(glb, polls=[Resp(200, {"status": "SUCCEEDED", "output": {"model_urls": {"glb": "http://x/y.glb"}}})]),
          "has no GLB file")
    import threading
    ev = threading.Event()
    ev.set()
    fails(FakeMeshy(glb), "Stopped.", ev)
    try:
        m3d.meshy_make("No key thing", "", "", http=FakeMeshy(glb))
        raise AssertionError("no key must fail")
    except m3d.MeshyError as e:
        assert "No Meshy key" in str(e)
    assert not (lib / "other-thing.mesh.json").exists()
    print("ok    one Meshy task per thing (mesh + texture, remeshed, GLB only), polled to the end, downloaded "
          "without the key; the key, credits, moderation and a failed task are explained in plain words; "
          "the key is never saved")


def check_meshy_routing() -> None:
    glb = cube_glb(texture_png())
    real_make, real_bal, real_key, real_stream = m3d.meshy_make, m3d.meshy_balance, m3d.meshy_key, xv._claude_stream
    made, claude, logs = [], [], []

    def fake_make(nm, ctx, key, cancel, prog):
        made.append(nm)
        assert key == KEY
        if "Broken" in nm:
            raise m3d.MeshyError("Meshy could not make it: nope")
        if "Broke" in nm:
            raise m3d.MeshyError("Meshy is out of credits (402). Top up at meshy.ai.")
        prog(50)
        return real_make(nm, ctx, key, cancel, prog, http=FakeMeshy(glb), sleep=lambda s: None)

    def fake_stream(client, kwargs, progress, cancel, on_start):
        claude.append(kwargs["messages"][0]["content"].split("\n")[0])
        return {"text": json.dumps(RED_THING), "usage": {"output_tokens": 9}, "stop_reason": "end_turn"}
    m3d.meshy_make, m3d.meshy_balance, xv._claude_stream = fake_make, (lambda key="": 3040), fake_stream
    m3d.meshy_key = lambda: KEY
    try:
        specs = [{"kicker": "", "title": "", "objects": [{"kind": "model", "text": "Meshy rocket"},
                                                         {"kind": "model", "text": "Broken gadget"},
                                                         {"kind": "model", "text": "Broke budget item"}]}]
        res = m3d.ensure_models(object(), specs, log=lambda msg, *a: logs.append(msg))
        assert sorted(made) == ["Broke budget item", "Broken gadget", "Meshy rocket"] and res["meshy"] == ["Meshy rocket"]
        assert sorted(c[20:] for c in claude) == ["Broke budget item", "Broken gadget"], "Claude's parts stand in"
        assert m3d.load("Meshy rocket")["mesh"] == "meshy-rocket" and not m3d.load("Meshy rocket").get("parts")
        assert m3d.load("Broken gadget")["parts"] and m3d.load("Broken gadget")["meshy_error"]
        assert not (m3d._record("Broke budget item") or {}).get("meshy_error"), "credits/key trouble: not the thing's fault"
        assert any("Meshy model made: Meshy rocket (12 triangles, 30 credits)" in x for x in logs)
        assert any("Meshy did not make Broken gadget" in x for x in logs) and any("credits left: 3,040" in x for x in logs)
        made.clear(), claude.clear()
        m3d.ensure_models(object(), specs)
        assert made == ["Broke budget item"] and claude == [], "made once; a failed thing waits a day; credits retry"
        made.clear()
        m3d.ensure_models(object(), specs, redo={"meshy-rocket"})
        assert sorted(made) == ["Broke budget item", "Meshy rocket"] and claude == [], "redo remakes it with Meshy"
        made.clear()
        m3d.ensure_models(None, [{"objects": [{"kind": "model", "text": "Offline only"}]}])
        assert made == [], "no Claude client (an offline check): never Meshy"
        keep = m3d.MESHY_MAX_PER_BUILD
        m3d.MESHY_MAX_PER_BUILD = 1
        try:
            logs.clear()
            m3d.ensure_models(object(), [{"objects": [{"kind": "model", "text": "Cap one"}, {"kind": "model", "text": "Cap two"}]}],
                              log=lambda msg, *a: logs.append(msg))
        finally:
            m3d.MESHY_MAX_PER_BUILD = keep
        assert "Cap one" in made and "Cap two" not in made and any("next build makes: Cap two" in x for x in logs)
        assert m3d.load("Cap two")["parts"], "over the cap: Claude's parts for now"
        # Without a key: Claude's parts only.
        m3d.meshy_key = lambda: ""
        made.clear(), claude.clear()
        m3d.ensure_models(object(), [{"objects": [{"kind": "model", "text": "Keyless thing"}]}])
        assert made == [] and [c[20:] for c in claude] == ["Keyless thing"]
        # A part model redone later keeps its Meshy mesh (and the other way round).
        m3d.save("Meshy rocket", dict(m3d.clean_model(RED_THING, "Meshy rocket")))
        both = m3d.load("Meshy rocket")
        assert both["mesh"] == "meshy-rocket" and len(both["parts"]) == 4
    finally:
        m3d.meshy_make, m3d.meshy_balance, m3d.meshy_key, xv._claude_stream = real_make, real_bal, real_key, real_stream
    print("ok    with a Meshy key each thing is made by Meshy once (redo remakes it); Claude's parts stand in when "
          "Meshy fails (a failed thing waits a day, key or credit trouble does not); at most 40 a build; never "
          "from an offline check; without a key, Claude's parts")


def check_meshy_page() -> None:
    p = ts.FakeProject(ts.RAW)
    srcs = s3d.scene_sources(p)
    spec = s3d.clean_spec({"kicker": "K", "title": "T", "objects": [
        {"key": "a", "kind": "model", "x": -1.2, "z": 0.5, "size": 1.5, "text": "Test cube rover", "at": "+0.1", "label": "Rover"},
        {"key": "b", "kind": "model", "x": 1.6, "z": 0, "size": 1.2, "text": "test CUBE rover", "at": "+0.2"},
        {"key": "c", "kind": "model", "x": 3.2, "z": 0, "size": 1, "text": "Big red test crate", "at": "+0.3"}],
        "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0}]})
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": spec}}
    p.data["scenes3d_pick"] = {"s02": "scene"}
    comp = p.compile()
    sc = s3d.payload(p, comp)
    a, b, c = sc[0]["objects"]
    assert a["model"]["mesh"] == b["model"]["mesh"] == "test-cube-rover" and a["model"]["span"] == 1.6
    assert c["model"]["mesh"] == "" and len(c["model"]["parts"]) == 4, "a part model stays a part model"
    assert list(m3d.page_meshes(sc)) == ["test-cube-rover"]
    html = xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc)
    assert html.count('"test-cube-rover": {"v": 1') == 1, "the mesh is carried once, however many stand"
    assert html.count("data:image/jpeg;base64,") == 1
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    assert "function buildMesh(m)" in js and "var MESHES = film.meshes || {}" in js and "tex.flipY = false;" in js
    for name in ("explainer_models3d.py", "explainer_scenes3d.py", "explainer_video.py", "web_gui.py",
                 "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert "_m3d.meshy_key = lambda: _meshy_key()" in gui
    if not xv.find_chrome():
        print("skip  Meshy model render: no Chrome")
        return
    from PIL import Image
    folder = Path(tempfile.mkdtemp(prefix="m3d-mesh-"))
    page = folder / "mesh.html"
    page.write_text(html, encoding="utf-8")

    async def shoot():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            png = await ch.frame(sc[0]["t0"] + 2.0)
            return png, await ch.evaluate("JSON.stringify({err: window.__err || '', scene: (window.__review || {}).scene})")
    png, info = asyncio.run(shoot())
    info = json.loads(info)
    img = Image.open(io.BytesIO(png)).convert("RGB")
    img.save(folder / "mesh.png")
    small = list(img.resize((480, 270)).getdata())
    magenta = sum(1 for r, g, bl in small if r > 120 and bl > 120 and g < 90)
    # Clearly green (the studio reflections lighten it a little).
    green = sum(1 for r, g, bl in small if g > 150 and g - r > 50 and g - bl > 70)
    red = sum(1 for r, g, bl in small if r > 150 and g < 90 and bl < 90)
    assert not info["err"] and info["scene"] == "s02", info
    assert magenta > 120 and green > 120, f"the textured cubes: magenta {magenta} px, green {green} px"
    assert red > 60, f"the part model beside them ({red} px)"
    print(f"ok    the page carries each Meshy mesh once and draws it textured (two cubes), beside a part model; "
          f"no page error ({folder})")


if __name__ == "__main__":
    check_key()
    m3d.meshy_key = lambda: ""          # web_gui pointed it at the (test) saved key
    m3d.xai_key = lambda: ""            # ... and the xAI key at the real one: no Grok calls in tests
    check_clean()
    check_sizes()
    check_library_and_design()
    check_scene_writer()
    check_page()
    check_glb()
    check_meshy_make()
    check_meshy_routing()
    check_meshy_page()
    print("PASS  custom 3D models of the script's own things (Claude's parts and Meshy's meshes)")
