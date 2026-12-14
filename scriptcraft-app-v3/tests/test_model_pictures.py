"""🖼 2D scenes show things as pictures of the library's 3D models (user, 2026-12-14: "the 2D chairs
don't look like chairs -- the 2D scenes must have much more fidelity"); a thing with no model shows
an outline and is listed to be made; one 3D thing can be changed by hand with no Claude call."""
import base64, io, json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
import explainer_video as xv, explainer_sprites as sp, explainer_scenes3d as s3

from PIL import Image
png = tmp / "cam.png"
Image.new("RGBA", (40, 80), (200, 30, 30, 255)).save(png)
sp.picture = lambda name: png if name.startswith("a video camera") else None

p = xv.ensure_sample_project(tmp, "Model pictures test")
raw = p.read("versions/v001.html")
import re
first = re.search(r'<section id="([^"]+)"[^>]*>', raw)
sid = first.group(1)
scene = ('<div class="scene"><svg class="fill" viewBox="0 0 1920 1080">'
         '<image data-model="a video camera on a tripod" x="100" y="300" width="200" height="400"/>'
         '<image data-model="an empty leather armchair" x="600" y="500" width="300" height="340"/>'
         '<image href="https://example.com/x.png" x="0" y="0" width="10" height="10"/></svg></div>'
         '<img data-model="a video camera on a tripod" style="position:absolute; left:900px; top:300px; height:300px">')
raw = raw.replace(first.group(0), first.group(0) + scene, 1)
p.write("versions/v001.html", raw)
p._compiled = None
c = p.compile()
html = c["html"]
uri = "data:image/png;base64," + base64.b64encode(png.read_bytes()).decode()
assert html.count(uri) == 2, "the model's picture is put in (svg image and img)"
assert 'preserveAspectRatio="xMidYMax meet"' in html and "sc-model" in html
assert "example.com" not in html, "a picture with no data-model or data-logo is still removed"
assert 'data-model-missing="1"' in html and "data:image/svg+xml;base64," in html, "no model: an outline"
models = c["models"]
assert {m["name"]: m["has"] for m in models.values()} == {"a video camera on a tripod": True, "an empty leather armchair": False}, models
assert all(m["slides"] == [sid] for m in models.values())
assert s3.things_missing(p) == ["an empty leather armchair"]

# The writer is told: rules and the list of pictures.
assert "THINGS IN A SCENE ARE REAL MODEL PICTURES" in xv.__dict__.get("SYSTEM", "") + Path(xv.__file__).read_text()
assert "MODEL PICTURES THE APP HAS" in Path(xv.__file__).read_text()

# One 3D thing changed by hand, one undo step.
p.data["scenes3d"] = {sid: {"src": "x", "made": 1, "spec": s3.clean_spec({
    "kicker": "K", "title": "T", "setting": "lab", "place": "a", "objects": [
        {"key": "clip", "kind": "model", "x": 0, "z": 0, "label": "Pass or fail?", "text": "a clipboard"},
        {"key": "drive", "kind": "model", "x": 2, "z": 0, "label": "Model weights", "text": "a black external hard drive"}],
    "camera": [{"at": "start", "focus": "all", "shot": "wide"}]})}}
p.save()
out = s3.set_thing(p, sid, "drive", {"kind": "weights", "text": ""})
objs = {o["key"]: o for o in p.data["scenes3d"][sid]["spec"]["objects"]}
assert objs["drive"]["kind"] == "weights" and objs["drive"]["label"] == "Model weights", objs["drive"]
s3.set_thing(p, sid, "clip", {"kind": "check", "text": ""}, [{"kind": "cross", "label": ""}])
kinds = sorted(o["kind"] for o in p.data["scenes3d"][sid]["spec"]["objects"])
assert kinds == ["check", "cross", "weights"], kinds
assert s3.undo_info(p)["ids"] == [sid]
s3.undo_edit(p)
assert sorted(o["kind"] for o in p.data["scenes3d"][sid]["spec"]["objects"]) == ["model", "weights"]
try:
    s3.set_thing(p, sid, "nope", {"kind": "check"}); raise SystemExit("FAIL: unknown thing accepted")
except ValueError:
    pass

# The 3D page: the new kit things, the quick hook, the studio sweep, the row of marks.
js = (ROOT / "static/explainer/scene3d.js").read_text()
for needle in ("weights: function", "pending: function", "return KIT.pending(o, seed)", "quickPop(", "SWEEP_R"):
    assert needle in js, needle
assert "weights" in s3.KINDS and "AN OUTCOME IS A MARK" in Path(s3.__file__).read_text()
for f in ("explainer_sprites.py", "explainer_scenes3d.py", "explainer_video.py", "static/explainer/scene3d.js",
          "static/explainer/runtime.js", "templates/index.html", "web_gui.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  model pictures in 2D scenes, missing list, a 3D thing changed by hand")
