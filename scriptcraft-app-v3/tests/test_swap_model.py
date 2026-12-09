"""🧊 Another model for a thing in the built 3D scenes (user, 2026-12-08: "change the 3D graphic for Patch in the
latest video -- it should look like a bandaid or clothing patch not a red suitcase"). The thing keeps its place,
size, label and words; only what it is changes, in the scenes named. Nothing is made by the swap itself.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_swap_model.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="swap-model-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", str(_TMP / "channel"))
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_scenes3d as s3d  # noqa: E402
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

TITLE = "Swap model test"
OLD, NEW = "a sealed red delivery parcel", "a tan adhesive bandage with a white gauze pad"


def thing(key: str, text: str, label: str = "", kind: str = "model") -> dict:
    return {"key": key, "kind": kind, "x": 1.0, "z": 0.5, "size": 1.2, "label": label, "text": text}


if __name__ == "__main__":
    import web_gui
    root = _TMP / "gui"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, TITLE)
    p.data["scenes3d"] = {
        "s01": {"spec": {"objects": [thing("parcel", OLD, "Patch"), thing("bug", "a small red beetle", "Problem"),
                                     thing("wb", "Patch: a small update", kind="whiteboard")]}},
        "s02": {"spec": {"objects": [thing("parcel", "A  sealed red delivery parcel", "Bad update")]}}}
    p.save()
    c = web_gui.app.test_client()
    url = f"/api/explainer/{pid}/scenes3d"
    r = c.post(url, json={"title": TITLE, "action": "swap_model", "from": OLD, "to": NEW + "  ", "slides": ["s01"]})
    assert r.status_code == 200 and r.get_json()["changed"] == [["s01", "parcel"]], r.get_json()
    objs = p.data["scenes3d"]["s01"]["spec"]["objects"]
    assert objs[0] == {**thing("parcel", NEW, "Patch")} and objs[1]["text"] == "a small red beetle" and objs[2]["text"].startswith("Patch:")
    assert p.data["scenes3d"]["s02"]["spec"]["objects"][0]["text"].endswith("parcel"), "a scene not named keeps its model"
    for body in ({"from": OLD, "to": NEW, "slides": ["s01"]}, {"from": "", "to": NEW}, {"from": NEW, "to": NEW}, {"from": OLD, "to": ""}):
        assert c.post(url, json={"title": TITLE, "action": "swap_model", **body}).status_code == 400, body
    # Every scene when none is named.
    r = c.post(url, json={"title": TITLE, "action": "swap_model", "from": OLD, "to": NEW}).get_json()
    assert r["changed"] == [["s02", "parcel"]], r["changed"]
    assert p.data["scenes3d"]["s02"]["spec"]["objects"][0]["text"] == NEW
    for name in ("explainer_scenes3d.py", "web_gui.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    a thing's model changes in the scenes named and nowhere else; place, size, label and words stay")
    print("PASS  🧊 swap a 3D model")
