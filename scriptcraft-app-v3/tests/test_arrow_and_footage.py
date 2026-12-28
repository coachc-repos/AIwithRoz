"""➡️ An arrow is drawn after the thing it points at is there; 🎞 a board's footage leaves with its frame.
(user, 2026-12-27: "make sure on any scene with a drawn arrow that the arrow comes after the picture/video/graphic
(whatever it is pointing to) ... the item needs to be added THEN the arrow gets drawn" and "the video in the cutout will
disappear right before the frame moves out of scene so you can see the video player placeholder at the end -- make sure
the video plays and then either keep playing while the frame move off scene or its still stay while the frame goes off
screen"). Offline: the real page in Chrome when there is one."""
import asyncio, json, os, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv, explainer_edit as ed

p = xv.ensure_sample_project(tmp, "Arrows")
SEC = 3                                                             # s04, a plain slide
BODY = (
    # A comes in last, but its arrow note, its ring are said first
    '<div class="cut note" id="A" style="left:100px; top:200px; width:400px; height:300px" data-anim="slap" data-at="+2.0"><div class="h3">Late</div></div>'
    '<div class="chalk" id="nA" style="left:620px; top:120px" data-point="500 350" data-anim="chalk" data-at="+0.4">early note</div>'
    '<div class="chalk-ring" id="rA" style="left:60px; top:160px; width:480px; height:380px" data-anim="chalk" data-at="+0.6"></div>'
    # B is there first: its note keeps its time
    '<div class="cut note" id="B" style="left:100px; top:660px; width:400px; height:240px" data-anim="slap" data-at="+0.2"><div class="h3">Early</div></div>'
    '<div class="chalk" id="nB" style="left:620px; top:940px" data-point="500 800" data-anim="chalk" data-at="+2.4">late note</div>'
    # an arrow drawn in the slide, with a head of its own, from B to C, which comes in late
    '<svg id="line" style="position:absolute; left:0; top:0" width="1920" height="1080" viewBox="0 0 1920 1080" data-anim="draw" data-at="+0.5">'
    '<path d="M520 860 L900 860" fill="none" stroke="#fff" stroke-width="6"/><polygon points="900,845 925,860 900,875" fill="#fff"/></svg>'
    '<div class="card" id="C" style="position:absolute; left:930px; top:800px; width:300px; height:140px" data-anim="pop" data-at="+1.8">Late too</div>'
    # footage, and a note that lies partly over it
    '<div class="cut footage" data-broll="Rows of servers, slow push in" style="left:1000px; top:150px; width:800px; height:450px; transform:rotate(1deg)"></div>'
    '<div class="chalk" id="nF" style="left:800px; top:420px" data-point="1000 400" data-anim="chalk" data-at="+0.9">full control</div>')
raw = p.read(p.version_name(1))
m = list(re.finditer(r'<section id="([^"]+)"([^>]*)>', raw))[SEC]
end = raw.index("</section>", m.end())
p.write(p.version_name(1), raw[:m.start()] + re.sub(r'\sdata-(?:style|set|host)="[^"]*"', "", m.group(0))[:-1] + ' data-style="board">' + BODY + raw[end:])
p._compiled = None
c = p.compile()
meta = c["slides"][SEC]
key = c["edit_tiles"][0]["key"]
span = meta["t1"] - meta["t0"]
assert span > 4.0, span

# ---- 1. the footage: it starts when the board stands still, and has no fade and no way out of its own
folder = p.dir / "working" / "cutouts"; folder.mkdir(parents=True, exist_ok=True)
film = folder / "tile_test.mp4"
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=red:s=800x450:r=30:d={span / 2}", "-f", "lavfi", "-i",
                f"color=c=blue:s=800x450:r=30:d={span / 2 + 0.3}", "-filter_complex", "[0][1]concat=n=2:v=1", "-pix_fmt", "yuv420p", str(film)], check=True)
p.data["edit_tiles"] = {key: {"file": str(film.relative_to(p.dir)), "seconds": span + 0.3, "w": 800, "h": 450}}
p.save(); p._compiled = None
c = p.compile()
meta = c["slides"][SEC]
assert ed.head_of({"t0": 0, "t1": 10, "fx": "titlepush", "fx_dur": 0.7}) == 0.7 and ed.head_of({"t0": 0, "t1": 10}) == 0.0
assert ed.head_of({"t0": 0, "t1": 1, "fx": "titlepush", "fx_dur": 0.7}) == 0.4, "a short board still shows its footage"
still = ed.still_parts(p, c)[key]
assert still["first"].startswith("data:image/jpeg") and still["last"].startswith("data:image/jpeg") and still["first"] != still["last"]
head = ed.head_of(meta)
assert abs(still["t0"] - (meta["t0"] + head)) < 0.002 and abs(still["t1"] - meta["t1"]) < 0.002
pre = next(x for x in xv.preview_clip_payloads(p, c, lambda rel: "/f/" + rel) if x["place"] == "tile")
assert abs(pre["t0"] - (meta["t0"] + head)) < 0.002 and pre["bg"] == "transparent" and not pre.get("end_fade"), pre
row = next(x for x in xv.clip_render_plan(p, 0.0, c["slides"][-1]["t1"]) if x["path"].endswith("tile_test.mp4"))
assert row["enter_at"] is None, row
assert xv.clip_end_fade({"seconds": 3}, {"t0": 0, "t1": 8}, "tile") == 0.0
print("PASS  a board's footage starts when its frame stands still; its first and last pictures are in the page")

# ---- 2. the page
parts = xv.cutout_parts(p, c)
assert key in parts["@edit"]["stills"]
gui = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert "cutout_parts(" in gui, "the preview page is given the stills too"
page = xv.write_page(p, c, "render", "render_arrows.html")
chrome = xv.find_chrome()
if not chrome:
    print("SKIP  no Chrome here: the page itself was not checked")
    raise SystemExit(0)
sid, t0, t1 = meta["id"], meta["t0"], meta["t1"]
STATE = """JSON.stringify((function () {
    var vis = function (e) { return getComputedStyle(e).visibility === 'visible'; }, im = document.querySelectorAll('.tile-still');
    var bar = document.querySelector('.cut.footage'), n = document.querySelector('[id$="nF"]').getBoundingClientRect(), f = bar.getBoundingClientRect();
    return { first: vis(im[0]), last: vis(im[1]), has: bar.classList.contains('has-still'), ink: Array.prototype.filter.call(document.querySelectorAll('svg.chalk-ink path'), vis).length,
             gap: f.left - n.right, tri: getComputedStyle(bar, '::before').display };
})())"""


async def look():
    out = {}
    async with xv._Chrome(*chrome) as ch:
        await ch.open(page, 0.5)
        await ch.frame(t0 + 0.05)
        out["arrows"] = await ch.evaluate(f"window.__xvArrows({json.dumps(sid)})")
        for name, t in (("start", t0 + 0.1), ("end", t1 - 0.05)):
            await ch.frame(t)
            out[name] = json.loads(await ch.evaluate(STATE))
        # a 3D scene that follows hides every slide under it: nothing of the board may stay
        await ch.evaluate("document.getElementById('slides').style.visibility = 'hidden'")
        out["hidden"] = json.loads(await ch.evaluate(STATE))
    return out


got = asyncio.run(look())
by = {(a["text"], a["kind"]): a for a in got["arrows"]}
early, late, foot = by[("early note", "chalk")], by[("late note", "chalk")], by[("full control", "chalk")]
ring, line = by[("", "chalk")], by[("", "draw")]
at = lambda s: t0 + s
assert early["t"] < at(1.2) and early["arrow"] >= at(2.0), ("the lettering is on its words; its arrow waits for the cut-out", early)
assert ring["t"] >= at(2.0), ("the ring waits for what it circles", ring)
assert line["t"] >= at(1.8), ("a drawn arrow waits for the card at its head", line)
assert late["arrow"] == late["t"], ("an arrow that comes later anyway keeps its time", late)
assert abs(foot["arrow"] - foot["t"]) < 0.01 or foot["arrow"] > foot["t"], foot
assert all(a["arrow"] < t1 - 0.2 for a in got["arrows"]), "every arrow has time to be drawn"
print("PASS  every arrow is drawn after the thing it points at; the lettering keeps its words")
assert got["start"]["first"] and not got["start"]["last"] and got["start"]["has"] and got["start"]["tri"] == "none", got["start"]
assert got["end"]["last"] and not got["end"]["first"], got["end"]
assert got["end"]["gap"] >= 14, ("a note stands clear of the footage", got["end"])
assert got["end"]["ink"] > 0 and got["hidden"]["ink"] == 0 and not got["hidden"]["last"], ("the picture and the arrows go with their board", got["hidden"])
print("PASS  the frame comes in with the first picture, leaves with the last one, and takes both with it")
