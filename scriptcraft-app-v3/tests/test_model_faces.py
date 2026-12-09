"""What a 3D thing shows on its own face, and marks that keep clear of tall things (user, 2026-12-08: "when you use
a laptop make sure to put the symbol, icon, logo, or text on the screen to represent that thing ... a dialog box on
the screen of the laptop with check boxes or numbered steps"; "for code shows the code icon </> on the paper or on
screen not blank paper or blank screen"; "for cities or countries render those geographically ... a map object in
shape of the country and you can use a star where the city is"; "check 3D icons so they are not overlapping other
icons or merging into other objects").

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_model_faces.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_scenes3d as s3d  # noqa: E402


def thing(text: str, label: str = "", screen: str = "", kind: str = "model") -> dict:
    return {"key": "k", "kind": kind, "text": text, "label": label, "screen": screen}


def check_faces() -> None:
    f = s3d.face_of
    # The writer's own words win; a device never shows nothing when it has a label.
    assert f(thing("an open silver laptop", "Your step", "steps: Pick one app | Bookmark its status page | Check it weekly")) == \
        ("steps: Pick one app | Bookmark its status page | Check it weekly", False)
    assert f(thing("an open silver laptop", "AI patching tool")) == ("AI patching tool", False)
    assert f(thing("a desktop computer monitor", "Code review")) == ("</>", False)
    assert f(thing("an open silver laptop")) == ("", False)
    # The user's logo for the product wins over the writer's code symbol (2026-12-09); written steps stay.
    lg = {"code-assistant": {"file": "logos/code-assistant.png", "name": "Claude Code"}}
    assert f(thing("an open silver laptop", "AI coding assistant", "</>"), lg) == ("logo: code-assistant", False)
    assert f(thing("an open silver laptop", "AI coding assistant"), lg) == ("logo: code-assistant", False)
    assert f(thing("an open silver laptop", "AI coding assistant", "</>")) == ("</>", False)
    assert f(thing("an open silver laptop", "AI coding assistant", "steps: Ask | Read | Run"), lg)[0].startswith("steps:")
    # Code on paper: the symbol on the top sheet. Other paper, other things and people: nothing drawn.
    assert f(thing("a tall stack of printed code pages", "AI-written code")) == ("</>", True)
    assert f(thing("a tall stack of paper", "New code")) == ("</>", True)
    assert f(thing("a tall stack of paper", "Invoices")) == ("", False)
    assert f(thing("a server rack with blinking blue lights", "Code")) == ("", False)
    assert f(thing("a woman holding a laptop", "Engineer")) == ("", False)
    assert f(thing("</>", "", "", kind="sheet")) == ("", False)
    print("ok    a device shows what the writer gave it, else its product logo, the code symbol or its name; printed code shows </>")


def check_writer_and_kit() -> None:
    assert "star" in s3d.KINDS and "star" not in s3d.PROP_KINDS
    props = s3d.SCHEMA["properties"]["scenes"]["items"]["properties"]["objects"]["items"]
    assert "screen" in props["properties"] and "screen" in props["required"]
    ref = s3d._reference(s3d.MODEL_WORLD)
    for needle in ("A SCREEN SHOWS THE THING", "steps: First thing | Second thing | Third thing", "CODE SHOWS THE CODE SYMBOL",
                   "COUNTRIES AND CITIES ARE MAPS", "true outline shape of <Country>", "kind star"):
        assert needle in ref, needle
    # A kit laptop written by an older prompt keeps its words for the screen when it becomes a model.
    made = s3d.modelize({"objects": [{"key": "l", "kind": "laptop", "text": "Status page", "label": ""}]})["objects"][0]
    assert made["kind"] == "model" and made["screen"] == "Status page" and "laptop" in made["text"], made
    print("ok    the writer is told: screens show the thing, code shows </>, a country is its map with a star for a city")


def check_runtime() -> None:
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        # The whole side is measured (2026-12-09: a screen picture sat in one corner of a phone and of a laptop).
        assert "bin.pts" not in js and "function eachTri(fn)" in js and "FACE_FILL = 0.94" in js, app
        for needle in ("function modelFace(body, key, paper)", "function screenTex(spec, paper, aspect)", "if (o && o.screen && !made.spin) addFace(made, body, m.mesh, o);",
                       "star: function () { return disc('star'", "star: 1.2",
                       "Math.max(Math.min(2.7, a.p0.lift), baseItem.top + 0.4) + Math.max(0, stack - 1) * 1.0"):
            assert needle in js, (app, needle)
        assert "Math.min(2.7, Math.max(a.p0.lift, baseItem.top + 0.4))" not in js, "a mark over a tall thing is no longer held under 2.7"
    for name in ("explainer_scenes3d.py", "explainer_brands.py", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the page draws the face on the model's own flat side, has the star, and lifts a mark clear of a tall thing")


if __name__ == "__main__":
    check_faces()
    check_writer_and_kit()
    check_runtime()
    print("PASS  3D things show what they are; marks keep clear")
