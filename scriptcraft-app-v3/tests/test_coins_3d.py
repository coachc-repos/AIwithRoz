"""Coins in 3D look like real money (user, 2026-12-15: "make the coins have more fidelity in 3D -- look like
real money"; the library's "a stack of gold coins" was a pale, smooth pile).

The app builds coin stacks itself (static/explainer/scene3d.js goldCoins): struck metal that mirrors the room,
a reeded edge, a raised rim, beads and a stamped mark on each face, stacked a little unevenly with loose coins.
  - every model whose name is coins is drawn that way, also when the library has a mesh for it, and the old
    kit stack too; a person holding coins, a piggy bank or a jar keeps its own model;
  - silver and copper coins get their metal;
  - no random number or clock: a seed places every coin, so each render worker builds the same stack.

No network and no model.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_coins_3d.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")


def main() -> None:
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    a, b = js.index("    var COIN_RX = "), js.index("    // A height picture (white is raised)")
    for needle in ("if (isCoins(o, o.model)) return goldCoins(o.model, o);",
                   "return goldCoins(null, { text: (o && o.text && COIN_RX.test(o.text)) ? o.text : 'a stack of gold coins' });",
                   "metalness: 1, roughness: 0.27", "new T.CylinderGeometry(R, R, TH, 72, 1)", "[side, face, face]",
                   "var edgeN = heightToNormal(ec, 2.4);", "g.fillText('$', R, R * 1.04);", "rnd = seeded(4242)"):
        assert needle in js, needle
    body = js[js.index("    function goldCoins(m, o) {"):js.index("    var KIT = {")] + js[a:js.index("    function goldCoins(m, o) {")]
    for banned in ("Math.random", "Date.now", "new Date", "performance.now"):
        assert banned not in body, f"the coins must be the same in every render worker: {banned}"
    node = shutil.which("node")
    if node:
        names = ["a stack of gold coins", "gold coin", "a pile of silver coins", "three copper pennies and a coin",
                 "a man holding coins", "a piggy bank with coins", "a jar of coins", "a stack of dollar bills", "a calculator"]
        prog = js[a:b] + "\nconsole.log(JSON.stringify(" + json.dumps(names) + ".map(function (n) { return [isCoins({ text: n }), isCoins({}, { name: n }), coinMetal(n).color]; })));"
        out = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr[:300]
        got = json.loads(out.stdout)
        assert [g[0] for g in got] == [True, True, True, True, False, False, False, False, False], got
        assert [g[1] for g in got] == [g[0] for g in got], "the library's name for the model counts too"
        assert got[0][2] == 0xf7b733 and got[2][2] == 0xd9dde3 and got[3][2] == 0xd98a5c, "gold, silver, copper"
    for name in ("static/explainer/scene3d.js",):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    coin stacks are built by the app as struck metal (reeded edge, rim, beads, a stamped mark), by a seed; people and jars keep their models")
    print("PASS  coins in 3D")


if __name__ == "__main__":
    main()
