"""A product the script does not name gets a logo from the user (user, 2026-12-08: "when mentioning code
assistant in the explainer it should allow me to upload a logo for that code assistant e.g. claude code").
The Needs you tab lists the kind ("AI coding assistant") with a name box and an upload; the logo then rides on
a coin over that thing in its 3D scenes, added when the page is made (the stored scene is not changed).

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_product_logos.py
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="product-logos-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", str(_TMP / "channel"))
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_brands as xb  # noqa: E402
import explainer_video as xv  # noqa: E402

TITLE = "Product logo test"
SAID = "An AI coding assistant writes code from a request. Then a person reads the code."
RAW = ('<section id="s01" data-at="An AI coding" data-kind="slide"><h1 class="h1">It writes</h1></section>\n'
       '<section id="s02" data-at="Then a person" data-kind="slide"><h1 class="h1">A person reads</h1></section>')


def check_rules() -> None:
    slides = [{"id": "s01", "spoken": "An AI coding assistant writes code."}, {"id": "s02", "spoken": "A person reads it."},
              {"id": "s03", "spoken": "The tool is fast."}, {"id": "s04", "spoken": "Coding agents send patches."}]
    specs = {"s03": {"spec": {"objects": [{"key": "lap", "kind": "model", "label": "Code assistant", "text": "a laptop"}]}}}
    got = xb.product_kinds_in(slides, specs)
    assert [(g["key"], g["slides"]) for g in got] == [("code-assistant", ["s01", "s03", "s04"])], got
    assert "Claude Code" in got[0]["examples"]
    assert xb.product_kinds_in([{"id": "s01", "spoken": "The decoding tool and the barcode agents."}]) == []
    # A named product is a brand of its own, before the shorter name inside it.
    assert [b["key"] for b in xb.brands_in_text("Claude Code and Claude and GitHub Copilot")] == ["claude-code", "claude", "github-copilot"]
    spec = {"title": "t", "objects": [
        {"key": "wb", "kind": "whiteboard", "x": -2, "z": -1, "size": 1, "label": "", "text": "Writes code"},
        {"key": "laptop", "kind": "model", "x": 0.5, "z": 1.0, "lift": 0, "size": 1.4, "label": "AI coding assistant", "text": "a friendly desk robot"},
        {"key": "pile", "kind": "model", "x": 3, "z": 0, "size": 1, "label": "Code", "text": "a stack of paper"}]}
    logos = {"code-assistant": {"name": "Claude Code", "file": "code-assistant.png"}}
    assert xb.with_product_logos(spec, {}) is spec and xb.with_product_logos(spec, {"code-assistant": {"name": "x"}}) is spec
    out = xb.with_product_logos(spec, logos)
    assert [o["key"] for o in out["objects"]] == ["wb", "laptop", "pl_code-assistant", "pile"] and len(spec["objects"]) == 3
    coin = out["objects"][2]
    assert coin["kind"] == "brand" and coin["logo"] == "code-assistant" and coin["label"] == "Claude Code", coin
    assert (coin["x"], coin["z"]) == (0.5, 1.0) and coin["lift"] > 1.4 and coin["at"] == "+0.3", coin
    assert xb.with_product_logos(out, logos) is out, "one coin, never two"
    # On a device the logo goes on the device's own screen, not on a coin over it.
    import explainer_scenes3d as s3d
    lap = {"key": "lap", "kind": "model", "x": 0, "z": 0, "size": 1, "label": "AI coding assistant", "text": "an open silver laptop"}
    assert xb.with_product_logos({"objects": [lap]}, logos)["objects"] == [lap]
    assert s3d.face_of(lap, logos) == ("logo: code-assistant", False) and s3d.face_of(lap, {}) == ("</>", False)
    # Spoken but not drawn: the coin comes in on the words. Neither: nothing.
    bare = {"objects": [{"key": "pile", "kind": "model", "label": "Code", "text": "paper"}]}
    said = xb.with_product_logos(bare, logos, "Then the coding assistant sends it.")
    assert said["objects"][-1]["at"] == "coding assistant" and said["objects"][-1]["logo"] == "code-assistant"
    assert xb.with_product_logos(bare, logos, "A person reads it.") is bare
    print("ok    the kind is found in the narration and in what a 3D scene shows; its logo rides on one coin over the thing")


def check_project(web_gui) -> None:
    root = _TMP / "gui"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    folder = root / "run" / "explainer" / pid
    folder.mkdir(parents=True)
    words, t = [], 0.0
    for w in SAID.split():
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title=TITLE, audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    c = web_gui.app.test_client()
    st = c.get(f"/api/explainer/{pid}?title={TITLE}").get_json()
    assert [(r["key"], r["kind"], r["slides"], r.get("path")) for r in st["products"]] == [("code-assistant", "AI coding assistant", ["s01"], None)], st.get("products")
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGBA", (120, 120), (217, 119, 87, 255)).save(buf, "PNG")
    buf.seek(0)
    r = c.post(f"/api/explainer/{pid}/logo", data={"title": TITLE, "key": "code-assistant", "name": "Claude Code", "recolor": "original",
                                                   "file": (buf, "claude-code.png")}, content_type="multipart/form-data").get_json()
    assert r["success"], r
    row = r["products"][0]
    assert row["name"] == "Claude Code" and row["path"].startswith("logos/") and (folder / row["path"]).is_file(), row
    r = c.post(f"/api/explainer/{pid}/logo", data={"title": TITLE, "key": "code-assistant", "remove": "1"}).get_json()
    assert r["success"] and not r["products"][0].get("path"), r["products"]
    print("ok    the video lists the unnamed product; the upload names it and keeps its logo; Remove takes it off")


def check_code() -> None:
    for app in APPS:
        base = ROOT / app
        page = (base / "templates" / "index.html").read_text(encoding="utf-8")
        assert "Products the script does not name" in page and "function xvProductLogo(input)" in page, app
        js = (base / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        assert "o.logo_src" in js and "LOGO_SRC[key]" in js, app
        s3 = (base / "explainer_scenes3d.py").read_text(encoding="utf-8")
        assert "with_product_logos(spec" in s3 and 'objs[-1]["logo_src"]' in s3, app
    for name in ("explainer_brands.py", "explainer_scenes3d.py", "static/explainer/scene3d.js", "templates/index.html", "web_gui.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the page has the upload, the 3D page reads the coin's own picture; the container has the same code")


if __name__ == "__main__":
    import web_gui
    check_rules()
    check_project(web_gui)
    check_code()
    print("PASS  a product the script does not name: named and given a logo by the user, shown in its 3D scenes")
