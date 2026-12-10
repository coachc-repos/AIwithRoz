"""A country's map has a colour, never white (user, 2026-12-10: "make all of the country shapes colored
instead of white. for bad countries like China make it red for european countries use green or blue").
The app colours the map model itself (scene3d.js mapTint), so models already made change with no rebuild.

    python scriptcraft-app-v3/tests/test_country_map_colours.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="xv-channel-")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
MAP = "a thick flat cut-out map in the true outline shape of {}, one plain colour, standing upright facing forward, no text, no flag"


def tints(js: str, objs: list) -> list:
    a, b = js.index("    var MAP_RED = "), js.index("    window.__s3dMapTint = mapTint;")
    code = js[a:b] + "\nconsole.log(JSON.stringify(" + json.dumps(objs) + ".map(mapTint)));"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def check_reworded_map() -> None:
    """A map described in other words (a Revise note made it "solid red") is the map already made for that
    country, not a stand-in box (user, 2026-12-10: "there is a pink box in the viewer ... it should be red
    country shape not box"). No new model is asked for."""
    sys.path.insert(0, str(ROOT / APPS[0]))
    import explainer_models3d as m3d
    first = MAP.format("China")
    assert m3d.map_country(first) == "China" and m3d.map_country("a server rack") == ""
    assert m3d.map_country("a thick flat cut-out map in the true outline shape of the United States, blue") == "United States"
    assert m3d.load(first) is None
    lib = m3d.library_dir()
    lib.mkdir(parents=True, exist_ok=True)
    key = m3d.key_of(first)
    m3d._mesh_path(key).write_text("{}", encoding="utf-8")
    (lib / f"{key}.json").write_text(json.dumps({"name": "China", "asked": first, "mesh": key, "made": 5}), encoding="utf-8")
    again = "a thick flat cut-out map in the true outline shape of China, solid red, standing upright facing forward"
    assert m3d.key_of(again) != key
    got = m3d.load(again)
    assert got and got["mesh"] == key, got
    objs = [{"kind": "model", "text": again}]
    assert m3d.models_for(objs)[m3d.key_of(again)]["mesh"] == key
    assert m3d.load(MAP.format("France")) is None and m3d.load("a red box") is None       # another country, another thing
    assert m3d.load("a thick flat cut-out map in the true outline shape of Chinatown, red") is None
    for app in APPS:
        py = (ROOT / app / "explainer_models3d.py").read_text(encoding="utf-8")
        assert "def _map_sibling(name: str)" in py and "return _map_sibling(name)" in py, app
    print("ok    a country map described in other words uses the map already made for that country")


def main() -> None:
    check_reworded_map()
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        assert "var tint = mapTint(o);" in js and "color: tint ? srgb(tint) : tex ? 0xffffff" in js, app
        py = (ROOT / app / "explainer_scenes3d.py").read_text(encoding="utf-8")
        assert "The app colours the map, never white (user, 2026-12-10)" in py, app
    if not shutil.which("node"):
        print("ok    country map colours (wiring only: node not found)")
        return
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    m = lambda name, color="": {"kind": "model", "text": MAP.format(name), "color": color}   # noqa: E731
    got = tints(js, [m("China"), m("Russia"), m("France"), m("Germany"), m("the United States"), m("Japan"),
                     m("China", "#ffffff"), m("France", "#cfcfcf"), m("Japan", "#14b8a6"), m("China", "#f05252"),
                     {"kind": "model", "text": "a server rack", "color": "#ff0000"},
                     {"kind": "sign", "text": MAP.format("China")}, m("France")])
    red, green, blue = "#e5484d", "#3cc878", "#4c8dff"
    assert got[0] == red and got[1] == red, got                       # the story's rival states
    assert got[2] in (green, blue) and got[3] in (green, blue), got   # Europe: green or blue
    assert got[4] == blue and got[5] not in ("", red, green, blue), got
    assert got[6] == red and got[7] == got[2], got                    # white or grey asked for: still coloured
    assert got[8] == "#14b8a6" and got[9] == "#f05252", got           # a real colour asked for is kept
    assert got[10] == "" and got[11] == "", got                       # not a country's map: untouched
    assert got[12] == got[2], got                                     # the same country, the same colour
    print("ok    country maps are coloured: red for rival states, green or blue for Europe, never white; a picked colour is kept")


if __name__ == "__main__":
    main()
