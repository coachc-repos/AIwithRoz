"""A country's map has a colour, never white (user, 2026-12-10: "make all of the country shapes colored
instead of white. for bad countries like China make it red for european countries use green or blue").
The app colours the map model itself (scene3d.js mapTint), so models already made change with no rebuild.

    python scriptcraft-app-v3/tests/test_country_map_colours.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
MAP = "a thick flat cut-out map in the true outline shape of {}, one plain colour, standing upright facing forward, no text, no flag"


def tints(js: str, objs: list) -> list:
    a, b = js.index("    var MAP_RED = "), js.index("    window.__s3dMapTint = mapTint;")
    code = js[a:b] + "\nconsole.log(JSON.stringify(" + json.dumps(objs) + ".map(mapTint)));"
    return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)


def main() -> None:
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
