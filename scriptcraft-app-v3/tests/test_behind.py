"""🪄 Words behind the presenter (user, 2026-12-16: "put text that goes behind Roz's head and body ... as an
option I can set"): the option per slide, the render's third layer (her cut-out over the caption's box only),
the preview's see-through clip, and the dialog."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
import explainer_video as xv, explainer_behind as bh


def run(*cmd):
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *cmd], check=True)


# ---- the option, and which slides can have it
p = xv.ensure_sample_project(tmp, "Words behind test")
assert bh.on_ids(p.data) == []
assert bh.set_on(p, "s05", True) and not bh.set_on(p, "s05", True) and bh.on_ids(p.data) == ["s05"]
assert bh.set_on(p, "s05", False) and bh.on_ids(p.data) == []
comp = {"html": '<section class="slide" id="a" data-host="full"><div class="host-say" data-first="0.2"><span class="hw">Hi</span></div></section>'
                '<section class="slide" id="b" data-host="full"><div class="card">x</div></section>'
                '<section class="slide" id="c"><div class="host-say">x</div></section>',
        "slides": [{"id": "a", "host": "full", "t0": 1.0, "t1": 3.0}, {"id": "b", "host": "full", "t0": 3.0, "t1": 5.0},
                   {"id": "c", "host": "", "t0": 5.0, "t1": 7.0}],
        "host_windows": [{"t0": 1.0, "t1": 5.0, "layout": "full"}]}
assert bh.candidates(comp) == ["a"], "she fills the frame AND a painted caption is on the slide"
assert bh._windows(comp, "a") == [(1.0, 3.4, 0.0)]

# ---- the render: her footage, the page over it, then her cut-out over the caption's box only
foot, matte = tmp / "foot.mp4", tmp / "matte.mp4"
run("-f", "lavfi", "-i", "color=c=0x00c000:s=320x180:r=30:d=4", "-pix_fmt", "yuv420p", str(foot))               # her footage: green
run("-f", "lavfi", "-i", "color=c=black:s=64x36:r=30:d=4,drawbox=x=32:y=0:w=32:h=36:color=white:t=fill",        # she is the right half
    "-pix_fmt", "yuv420p", str(matte))
plan = {"k": 320 / 1920, "W": 320, "H": 180,        # (a render at one sixth size) "focus": 0.5, "punch": [], "under": [],
        "segments": [{"file": str(foot), "src": 0.0, "t0": 0.0, "t1": 4.0, "w": 320, "h": 180}],
        "windows": [{"t0": 0.0, "t1": 4.0, "layout": "full"}]}
plain_in, plain = xv._host_filter(plan, 0.0, 2.0)
assert "alphamerge" not in plain and plain.endswith("format=yuv420p[v]") and len(plain_in) == 6
with_plan = {**plan, "behind": [{"slide": "a", "t0": 0.5, "t1": 1.5, "box": [720, 240, 480, 360]}], "mattes": {str(foot): str(matte)}}
inputs, graph = xv._host_filter(with_plan, 0.0, 2.0)
assert graph.count("alphamerge") == 1 and "crop=80:60:120:40" in graph and graph.endswith("format=yuv420p[v]")
assert inputs.count(str(foot)) == 2 and inputs.count(str(matte)) == 1, "the piece is decoded again, with its matte"
out = tmp / "out.mp4"
run("-f", "lavfi", "-i", "color=c=red:s=320x180:r=30:d=2,format=rgba", *inputs, "-filter_complex", graph, "-map", "[v]",   # the page: red all over
    "-t", "2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out))


def px(t, x, y):
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1",
                          "-vf", f"crop=2:2:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return raw[0], raw[1], raw[2]


red = lambda c: c[0] > 150 and c[1] < 90          # noqa: E731
green = lambda c: c[1] > 120 and c[0] < 90        # noqa: E731
assert red(px(1.0, 20, 20)) and red(px(1.0, 300, 160)), "outside the caption's box the page is on top"
assert green(px(1.0, 185, 70)), "in the box, where she is, she is in front of the page"
assert red(px(1.0, 130, 70)), "in the box, where she is not, the page (the words) shows"
assert red(px(0.2, 185, 70)) and red(px(1.8, 185, 70)), "only while the slide plays"
assert xv._host_filter({**with_plan, "mattes": {}}, 0.0, 2.0)[1] == plain, "no matte: the words stay in front"

# ---- the plan for a render and the page's payload read the same store
src = Path(xv.__file__).read_text()
assert "_bh.render_plan(self, compiled, _bh.measure(page, ids))" in src and '"behind": host.get("behind") or {}' in src
assert bh.render_plan(p, comp, {"a": [100, 100, 500, 200]})["behind"] == [], "off: nothing is laid"
assert bh.MATTE_LUT == xv.MATTE_LUT

# ---- the page, the route, the dialog
rt = (ROOT / "static/explainer/runtime.js").read_text()
assert "function placeBehind(t, playing)" in rt and "placeBehind(lastT, !!d.playing);" in rt and "cap.classList.add('behind')" in rt
gui = (ROOT / "web_gui.py").read_text()
assert '"/api/explainer/<pid>/say-behind"' in gui and '"say_behind": _xv_behind_state(p)' in gui and '_xv.start_job(p, "behind", job, _xv_log)' in gui
tpl = (ROOT / "templates/index.html").read_text()
assert "function _xvBehindCell(m, running)" in tpl and "xvSayBehind(this.dataset.id, this.checked)" in tpl and "s.say_behind, s.app_demos" in tpl
assert "say_behind" in xv.UNDO_NAMES and "behind" in xv.UNDO_JOBS

# ---- the quote cut-out comes up eased at both ends
assert "u * u * u * (u * (u * 6 - 15) + 10)" in rt and "var CUT_RISE = 0.5;" in rt

# ---- the avatar's share (PR #38) limits what the app plans, never what the user placed or has footage for
wins = [{"t0": 5.0, "t1": 15.0, "layout": "full"}, {"t0": 100.0, "t1": 140.0, "layout": "left"},
        {"t0": 300.0, "t1": 340.0, "layout": "right"}, {"t0": 400.0, "t1": 430.0, "layout": "full"}]
c = {"host_windows": [dict(w) for w in wins], "host_sections": [{"t0": 5.0, "t1": 15.0, "layout": "full"}], "slides": [], "html": ""}
xv.enforce_avatar_budget(c, "default", 600.0)                         # as the pull request wrote it: all of it is capped
assert sum(w["t1"] - w["t0"] for w in c["host_windows"]) <= 30.1 and all(w["t0"] >= 20 for w in c["host_windows"])
c = {"host_windows": [dict(w) for w in wins], "host_sections": [{"t0": 5.0, "t1": 15.0, "layout": "full"}], "slides": [], "html": ""}
xv.enforce_avatar_budget(c, "default", 600.0, keep=lambda w: w["t0"] in (5.0, 100.0))
assert c["host_windows"][:2] == wins[:2], "a stretch the user placed (in the first 20 s too) and one with footage stay whole"
assert len(c["host_windows"]) == 2, "their time fills the share: nothing more is planned on top"
assert c["host_sections"] == [{"t0": 5.0, "t1": 15.0, "layout": "full"}], "the user's own sections are never capped"
c = {"host_windows": [dict(w) for w in wins], "slides": [], "html": ""}
xv.enforce_avatar_budget(c, "20", 600.0, keep=lambda w: w["t0"] == 100.0)
assert c["host_windows"] == wins[1:], "with room in the share the app\'s own stretches stay too, but not in the first 20 seconds"
c = {"host_windows": [dict(w) for w in wins], "slides": [], "html": ""}
xv.enforce_avatar_budget(c, "10", 600.0, keep=lambda w: w["t0"] == 100.0)
assert wins[1] in c["host_windows"] and abs(sum(w["t1"] - w["t0"] for w in c["host_windows"]) - 60.0) < 0.2, c["host_windows"]
assert [w["t1"] for w in c["host_windows"]] == sorted(w["t1"] for w in c["host_windows"]), "in their own order"
assert "cap_avatar_windows(\n                windows, float(compiled.get(\"duration\")" not in Path(xv.__file__).read_text(), \
    "the share is applied once, at compile: a second cap at render time cut her out under an open frame"

for f in ("explainer_behind.py", "explainer_video.py", "explainer_cutout.py", "explainer_appdemo.py", "static/explainer/runtime.js",
          "templates/index.html", "web_gui.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  words behind the presenter: the option, the render's cut-out layer, the preview clip, the dialog")
