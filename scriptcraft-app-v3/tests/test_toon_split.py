"""✂️ One scene a shot (user, 2026-12-27: "break up the cartoon scene into smaller scenes ... some parts of the
animations are fine and I don't want to re-render those spots"; "also break up the cartoon scenes on the existing
script"). A drawn cartoon scene with several shots becomes several scenes; every shot keeps its drawing and its
clip; a split that would lose one changes nothing. Offline: no paid call."""
import copy, json, os, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv, explainer_toondraw as td, explainer_toonsplit as ts
from PIL import Image


def put(html: str, n: int, body: str) -> str:
    ms = list(re.finditer(r'<section id="([^"]+)"([^>]*)>', html))
    m = ms[n]
    tag = m.group(0)
    tag = (re.sub(r'data-kind="[^"]*"', 'data-kind="scene"', tag) if "data-kind" in tag else tag[:-1] + ' data-kind="scene">')
    tag = re.sub(r'\sdata-(?:style|set|host)="[^"]*"', "", tag)[:-1] + ' data-style="cartoon">'
    end = html.index("</section>", m.end())
    return html[:m.start()] + tag + body + html[end:]


def shot(kind: str, at: str, draw: str, inner: str = "") -> str:
    return (f'<div class="toon-shot" data-shot="{kind}" data-at="{at}" data-who="" data-place="the kitchen" '
            f'data-draw="{draw}" data-act="Something moves.">{inner}</div>')


# ---- pure parts: the shots of a section, and how they group
inner = "\n  " + shot("wide", "start", "A kitchen.", '<div class="toon-cap">Hi <b>there</b></div>') + "\n  " \
    + '<div class="toon-shot" data-shot="card" data-at="+1.0">Well</div>' + "\n  " + shot("close", "+2.0", "Mom frowns.") + "\n"
found = ts.shots_in(inner)
assert [s["card"] for s in found] == [False, True, False] and inner[found[0]["a"]:found[0]["b"]].endswith("</div></div>")
assert ts.groups_of(found) == [[0, 1], [2]], "a card stays with the shot before it"
assert ts.groups_of([{"card": True}, {"card": False}, {"card": False}]) == [[0, 1], [2]], "cards in front stay with the first drawn shot"
assert ts.shots_in(inner + '<p>a note</p>') is None and ts.shots_in('<svg></svg>' + inner) is None, "more than its shots: left alone"
assert ts.shots_in('<div class="toon-shot" data-shot="wide">') is None, "a shot that is not closed"
assert ts.pin_of("a5e1713f38bbbc:2") == ("a5e1713f38bbbc", "2") and ts.pin_of("a5e1713f38bbbc:") == ("a5e1713f38bbbc", "") and ts.pin_of("x") == ("", "")
assert ts._set('<div class="a" data-at="x y">', "data-at", "start") == '<div class="a" data-at="start">'
assert ts._set('<section id="s1">', "data-at", "On May") == '<section id="s1" data-at="On May">'
print("ok    the shots of a scene are found and grouped; a scene with more than its shots is left alone")

# ---- a real project: a scene of three drawn shots and a card becomes three scenes
p = xv.ensure_sample_project(tmp, "Split test")
raw = p.read(p.version_name(1))
body = ("\n  " + shot("wide", "start", "A kitchen at night.", '<div class="toon-cap" data-anim="pop" data-at="+0.4">#10</div>')
        + "\n  " + '<div class="toon-shot" data-shot="card" data-at="+1.0">Well</div>'
        + "\n  " + shot("close", "+2.0", "Mom frowns at her phone.") + "\n  " + shot("insert", "+4.0", "A phone on the table.") + "\n")
p.write(p.version_name(1), put(raw, 0, body))
p._compiled = None
sid = xv.split_sections(p.composition())[0]["id"]
with p.lock:
    p.data["toon_takes"] = {sid: 2}
    p.data["mix"] = {"on": True, "plan": {sid: "ink"}}
    p.data["hidden_slides"] = []
p.save()
p._compiled = None
c = p.compile()
shots = td.shots_of(c)
assert len(shots) == 3 and all(s["slide"] == sid for s in shots)
for s in shots:
    td.path_of(p.dir, s["key"]).parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 360), (40, 60, 90)).save(td.path_of(p.dir, s["key"]), "JPEG")
clip = td.clip_path(p.dir, shots[1]["key"])
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=3", "-pix_fmt", "yuv420p", str(clip)], check=True)
clip_bytes = clip.read_bytes()
p._compiled = None
c = p.compile()
was = {w["key"]: (w["t0"], w["t1"]) for w in td.shot_windows(c)}
n_before, ids_before = p.data["current"], [s["id"] for s in xv.split_sections(p.composition())]

plan = ts.plan_split(p, c)
assert list(plan["parts"]) == [sid] and [r["shots"] for r in plan["parts"][sid]] == [[0, 1], [2], [3]] and not plan["skipped"], plan
assert all(r["at"].strip() for r in plan["parts"][sid]), "every part has words to start on"

# a split that would move a shot too far changes nothing at all
snapshot, plan_text = copy.deepcopy(p.data), p.read("plan.json")
slack = ts.WINDOW_SLACK
ts.WINDOW_SLACK = -1.0
try:
    res = ts.split(p)
finally:
    ts.WINDOW_SLACK = slack
assert res["version"] == 0 and not res["split"] and sid in res["skipped"] and "nothing was changed" in res["skipped"][sid], res
assert p.data == snapshot and p.read("plan.json") == plan_text and p.data["current"] == n_before
assert not (p.dir / p.version_name(n_before + 1)).exists(), "the trial version is taken away again"
print("ok    a split that would not play the same shots changes nothing")

res = ts.split(p)
assert res["version"] == n_before + 1 and list(res["split"]) == [sid] and len(res["split"][sid]) == 3 and res["moved"] <= ts.WINDOW_SLACK, res
ids = res["split"][sid]
assert ids[0] == sid and not set(ids[1:]) & set(ids_before), "the first part keeps the scene's id; the others are new ids"
secs = xv.split_sections(p.composition())
assert [s["id"] for s in secs][:3] == ids and len(secs) == len(ids_before) + 2, "the parts stand where the scene stood, in order"
assert secs[0]["inner"].count("toon-shot") == 2 and 'data-shot="card"' in secs[0]["inner"], "the card stays with the shot before it"
assert all(s["attrs"].get("data-style") == "cartoon" and s["attrs"].get("data-kind") == "scene" for s in secs[:3])
assert all(re.search(r'<div class="toon-shot"[^>]*data-at="start"', s["raw"]) for s in secs[:3]), "each part's first shot starts with its scene"
assert 'class="toon-cap" data-anim="pop" data-at="+0.4">#10</div>' in secs[0]["raw"], "what is inside a shot is untouched"
p._compiled = None
c2 = p.compile()
now = {w["key"]: (w["slide"], w["t0"], w["t1"]) for w in td.shot_windows(c2)}
assert set(now) == set(was), "every shot keeps its key: its drawing and its clip are the ones it had"
assert [now[s["key"]][0] for s in shots] == ids, "one drawn shot a scene"
assert all(abs(now[k][1] - was[k][0]) <= ts.WINDOW_SLACK and abs(now[k][2] - was[k][1]) <= ts.WINDOW_SLACK for k in was)
assert td.state(p, c2)["missing"] == 0 and clip.read_bytes() == clip_bytes, "nothing to draw again, and the clip is not touched"
assert all(f'{ts.PIN}="{s["key"]}:2"' in p.composition() for s in shots), "each shot carries the key and the take it had"
assert p.data["toon_takes"] == {i: 2 for i in ids} and p.data["mix"]["plan"] == {i: "ink" for i in ids}, "the parts are kept like their scene"
last = p.data["versions"][-1]
assert last["kind"] == "split" and "is now 3 scenes" in last["note"] and p.data["current"] == last["n"]
rows = [r for r in (p.plan().get("slides") or []) if str(r.get("id")) in ids]
assert [str(r["id"]) for r in rows] == ids or not rows, "the plan has a row for each part, after the scene's row"

again = ts.split(p)
assert again["version"] == 0 and not again["split"], "a scene of one shot is not split again"
only = ts.plan_split(p, slides=[ids[1]])
assert only["skipped"].get(ids[1]) == "it has one shot already"
print("ok    one scene a shot: the parts stand in order, every shot keeps its drawing, its clip and its take")

# ---- a redraw of one part gets a new drawing (the pin holds only for the take it was made with)
key2 = now and shots[1]["key"]
with p.lock:
    p.data["toon_takes"][ids[1]] = 3
p._compiled = None
c3 = p.compile()
keys3 = {s["slide"]: s["key"] for s in td.shots_of(c3)}
assert keys3[ids[1]] != key2 and keys3[ids[0]] == shots[0]["key"] and keys3[ids[2]] == shots[2]["key"], \
    "a new take of one part is a new drawing; the other parts keep theirs"
print("ok    a part drawn again takes a new drawing; the others keep theirs")

# ---- the pin: a shot whose words would now give another key still shows the drawing it was split with
sec0 = xv.split_sections(p.composition())[0]
other = "0123456789abcd"
Image.new("RGB", (64, 36), (9, 9, 9)).save(td.path_of(p.dir, other), "JPEG")
pinned = sec0["raw"].replace(f'{ts.PIN}="{shots[0]["key"]}:2"', f'{ts.PIN}="{other}:2"')
assert pinned != sec0["raw"]
p.write(p.version_name(p.data["current"]), p.composition().replace(sec0["raw"], pinned))
p._compiled = None
assert {s["slide"]: s["key"] for s in td.shots_of(p.compile())}[ids[0]] == other, "the key written on the shot is used while its drawing is there"
with p.lock:
    p.data["toon_takes"][ids[0]] = 9
p._compiled = None
assert {s["slide"]: s["key"] for s in td.shots_of(p.compile())}[ids[0]] not in (other, shots[0]["key"]), "a new take is a new drawing: the pin no longer holds"
td.path_of(p.dir, other).unlink()
with p.lock:
    p.data["toon_takes"][ids[0]] = 2
p._compiled = None
assert {s["slide"]: s["key"] for s in td.shots_of(p.compile())}[ids[0]] == shots[0]["key"], "a pin whose drawing is gone is not used"
print("ok    a split shot keeps the drawing it was split with, until it is drawn again")

for f in ("explainer_toonsplit.py", "explainer_video.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  one scene a shot")
