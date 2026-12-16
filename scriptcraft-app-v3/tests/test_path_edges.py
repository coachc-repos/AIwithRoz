"""The story path between two places (user, 2026-12-15, of a fan of crossed lines where the walk bent from a
floor onto a notebook: "is there anything we can do to make these path breaks smoother e.g. like one scene type
path ends on the edge and then the path for the new scene type starts from the other edge?").

  - each place's walk runs from its own plate's edge to its other edge; nothing is drawn over the gap or on
    the next plate (that bend lay at the wrong height, in the wrong ground's tone, and its sides crossed);
  - the two walks ease toward the point both plates share, only as far as stays a turn wider than the walk;
  - a side never runs backwards: on the inside of a tight turn it waits at the corner.

The eased walk is checked here with the page's own numbers: it meets both edges, is never tighter than half
its width, and comes closer to the next plate's walk than the plain waves do.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_path_edges.py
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
    a, b = js.index("    function buildPath() {"), js.index("    // How far along the whole path the story is at time t")
    body = js[a:b]
    for needle in ("var xs = -W / 2 + 0.04, xe = W / 2 - 0.04;", "function pathCross(a, b) {",
                   "if (zIn != null) zIn = reach(zIn, true);", "if (zOut != null) zOut = reach(zOut, false);",
                   "need = ROAD_W / 2 + 0.25", "side[j] = side[j - 1];", "window.__s3dPathPlaces = function ()"):
        assert needle in js, needle
    assert "PLACE_GAP + ROAD_END" not in body and "From this place's wave to the next one's" not in body, "no bend over the gap"
    node = shutil.which("node")
    if node:
        # The page's own easing, on three plates in a row with the page's wave.
        ease = body[body.index("            var easeIn = clamp("):body.index("            var pts = [], nMain")]
        prog = """
var WIND_A = 1.05, WIND_L = 10.5, PLACE_DZ = 1.6, PLATE_D = 6.4, ROAD_W = 3.0;
function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
function windZ(pl, x) { return WIND_A * Math.sin(2 * Math.PI * x / WIND_L + pl.n * 2.1); }
""" + js[js.index("    function pathCross(a, b) {"):a] + """
var out = [];
for (var seed = 0; seed < 40; seed++) {
    var places = [0, 1, 2].map(function (k) { return { n: seed * 3 + k, w: 9.2 + ((seed * 7 + k * 5) % 11) }; });
    var ends = [];
    places.forEach(function (pl, n) {
        var W = pl.w, prev = places[n - 1], next = places[n + 1];
        var xs = -W / 2 + 0.04, xe = W / 2 - 0.04;
        var zOut = next ? pathCross(pl, next) : null, zIn = prev ? pathCross(prev, pl) + PLACE_DZ : null;
""" + ease + """
        var r = 1e9, h = 0.05;
        for (var px = xs + h; px <= xe - h; px += 0.05) {
            var za = wayZ(px - h), zb = wayZ(px), zc = wayZ(px + h), d1 = (zc - za) / (2 * h), d2 = (zc - 2 * zb + za) / (h * h);
            if (Math.abs(d2) > 1e-6) r = Math.min(r, Math.pow(1 + d1 * d1, 1.5) / Math.abs(d2));
        }
        ends.push({ a: wayZ(xs), b: wayZ(xe), wa: windZ(pl, xs), wb: windZ(pl, xe), r: r });
    });
    for (var k = 0; k < 2; k++) out.push({ r: Math.min(ends[k].r, ends[k + 1].r), apart: Math.abs(ends[k].b - (ends[k + 1].a - PLACE_DZ)),
                                           plain: Math.abs(ends[k].wb - (ends[k + 1].wa - PLACE_DZ)), za: ends[k].b, zb: ends[k + 1].a });
}
console.log(JSON.stringify(out));
"""
        res = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=60)
        assert res.returncode == 0, res.stderr[:400]
        rows = json.loads(res.stdout)
        assert len(rows) == 80
        assert min(r["r"] for r in rows) >= 1.5 + 0.2, min(r["r"] for r in rows)        # never tighter than half the walk
        assert all(r["apart"] <= r["plain"] + 1e-6 for r in rows), "never further apart than the plain waves"
        closer = sum(1 for r in rows if r["apart"] < r["plain"] - 0.2)
        mean = sum(r["apart"] for r in rows) / len(rows), sum(r["plain"] for r in rows) / len(rows)
        assert closer >= 50 and mean[0] < mean[1] * 0.6, (closer, mean)
        lim = 6.4 / 2 - 1.5
        assert all(abs(r["za"]) <= lim + 1.2 and abs(r["zb"]) <= lim + 1.2 for r in rows), "the walk's ends stay on their plates"
        note = f"80 joins: ends {mean[0]:.2f} apart on average ({mean[1]:.2f} for the plain waves), tightest turn {min(r['r'] for r in rows):.2f}"
    else:
        note = "node not installed: the easing was not run"
    assert (ROOT / APPS[0] / "static/explainer/scene3d.js").read_bytes() == (ROOT / APPS[1] / "static/explainer/scene3d.js").read_bytes()
    print(f"ok    each place's walk ends on its plate's edge and the next starts on its own edge, eased toward each other without a tight turn ({note})")
    print("PASS  path edges")


if __name__ == "__main__":
    main()
