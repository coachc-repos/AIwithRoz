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
assert len(ts.shots_in("<!-- a note -->" + inner)) == 3 and ts.shots_in("""<div class='toon-shot' data-shot='card' data-draw="a > b">w</div>""")[0]["card"], "notes, single quotes and a > in a brief"
assert ts.shift_seconds('<i data-at="+4.4" data-out-at="+6" data-cam="start: 1; +5.5: 2; on it: 3"></i><b data-at="the words">', 4.0) == \
    '<i data-at="+0.4" data-out-at="+2" data-cam="start: 1; +1.5: 2; on it: 3"></i><b data-at="the words">'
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
assert [s["attrs"].get(ts.PART) for s in secs[:3]] == [None, sid, sid], "the later parts say which scene they were cut from"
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

# ---- a drawing whose key came from the whole scene's words is kept under the shot's own key, until its brief changes
own = td.shot_key({k: v for k, v in td.shots_of(c3)[0].items() if k not in ("said", "tesla", "key")}, td.cast_of(p))
other = "0123456789abcd"
Image.new("RGB", (64, 36), (9, 9, 9)).save(td.path_of(p.dir, other), "JPEG")
first = lambda: {s["slide"]: s["key"] for s in td.shots_of(p.compile())}[ids[0]]        # noqa: E731
had = td.path_of(p.dir, shots[0]["key"])
aside = had.with_suffix(".aside")
had.rename(aside)                                    # (as for a drawing that was made with the scene's words)
with p.lock:
    p.data[ts.PINS] = {own: other}
p._compiled = None
assert first() == other, "the kept drawing is used"
text = p.composition()
p.write(p.version_name(p.data["current"]), text.replace("A kitchen at night.", "A kitchen at noon."))
p._compiled = None
assert first() != other, "a new brief is a new drawing (a revise of a part is seen)"
p.write(p.version_name(p.data["current"]), text)
aside.rename(had)
with p.lock:
    p.data.pop(ts.PINS)
p._compiled = None
assert first() == shots[0]["key"]
print("ok    a split shot keeps its drawing until its brief changes")


# ---- what the review found (2026-12-27): nothing around the split scenes changes, and nothing is lost
def project(name: str, scenes: dict):
    q = xv.ensure_sample_project(tmp / name, name)
    html = q.read(q.version_name(1))
    for n, b in scenes.items():
        html = put(html, n, b)
    q.write(q.version_name(1), html)
    q.save()
    q._compiled = None
    for s in td.shots_of(q.compile()):
        td.path_of(q.dir, s["key"]).parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (64, 36), (40, 60, 90)).save(td.path_of(q.dir, s["key"]), "JPEG")
    q._compiled = None
    return q, [s["id"] for s in xv.split_sections(q.composition())]


two = lambda a: "\n" + shot("wide", "start", a + " one.") + shot("close", "+2.0", a + " two.", '<div class="toon-cap" data-anim="pop" data-at="+2.6">Later</div>') + "\n"   # noqa: E731
q, sids = project("around", {1: two("Barn"), 2: two("Boat")})
with q.lock:
    q.data["gap_fx"] = {f"{sids[2]}>{sids[3]}": {"fx": "wipe", "dur": "normal"}} if len(sids) > 3 else {}
    q.data["slide_sfx_off"] = [sids[1]]
q._compiled = None
c0 = q.compile()
later = [m["t0"] for m in c0["slides"]][-1]
fx0 = [(m["id"], m.get("fx")) for m in c0["slides"]]
cap0 = ts._letter_times(c0, [sids[1]])
r = ts.split(q)
assert set(r["split"]) == {sids[1], sids[2]} and not r["skipped"], r
q._compiled = None
c1 = q.compile()
new = {i for v in r["split"].values() for i in v[1:]}
assert [(m["id"], m.get("fx")) for m in c1["slides"] if m["id"] not in new] == fx0 and not any(m.get("fx") for m in c1["slides"] if m["id"] in new), \
    "every transition stays; the cut to a part is a plain cut"
assert all(abs(x - y) < 0.4 for x, y in zip(cap0, ts._letter_times(c1, r["split"][sids[1]]))), "lettering timed in seconds comes on at the same moment"
assert set(q.data["slide_sfx_off"]) == set(r["split"][sids[1]])
if len(sids) > 3:
    assert f"{r['split'][sids[2]][-1]}>{sids[3]}" in q.data["gap_fx"], "a transition picked after the scene follows its last part"

# a video slide after a split scene plays after its last part; one scene that cannot be split does not stop the others
q, sids = project("after", {1: two("Barn"), 2: two("Boat")})
rel = "working/media/yc_x1.mp4"
(q.dir / "working" / "media").mkdir(parents=True, exist_ok=True)
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=3", "-pix_fmt", "yuv420p", str(q.dir / rel)], check=True)
with q.lock:
    bundle = xv.load_youtube(q.data)
    bundle["clips"].append({"id": "yc_x1", "video": "yt_x", "label": "Demo", "file": rel, "start": 0, "end": 3.0, "seconds": 3.0, "width": 320,
                            "height": 180, "has_audio": False, "audio": "mute", "slide": "", "status": "ready"})
    q.data["youtube"] = bundle
    q.save()
xv.insert_add(q, sids[1], "yc_x1", known=set(sids))
r = ts.split(q)
assert q.data["inserts"][0]["after"] == r["split"][sids[1]][-1], "the video slide plays after the whole former scene"
q, sids = project("one bad", {1: two("Barn"), 2: two("Boat")})
real = ts._try
ts._try = lambda pr, co, parts, keep: {"why": "a shot would move by 9.9 seconds: nothing was changed"} if sids[1] in parts else real(pr, co, parts, keep)
try:
    r = ts.split(q)
finally:
    ts._try = real
assert list(r["split"]) == [sids[2]] and list(r["skipped"]) == [sids[1]], r

# an undone change is still there for Redo after a split that was refused
q, sids = project("redo", {1: two("Barn")})
v2 = q.dir / q.version_name(2)
v2.write_text("the undone version", encoding="utf-8")
slack, ts.WINDOW_SLACK = ts.WINDOW_SLACK, -1.0
try:
    assert ts.split(q)["version"] == 0
finally:
    ts.WINDOW_SLACK = slack
assert v2.read_text(encoding="utf-8") == "the undone version", "the undone version's file is put back"
# a deleted scene stays one scene
with q.lock:
    q.data["deleted_slides"], q.data["hidden_slides"] = [sids[1]], [sids[1]]
q._compiled = None
assert ts.split(q)["version"] == 0 and ts.plan_split(q, slides=[sids[1]])["skipped"][sids[1]] == "it is deleted from the video"
print("ok    transitions, lettering, slides that follow, Redo and deleted scenes are kept; one refused scene does not stop the others")

for f in ("explainer_toonsplit.py", "explainer_video.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  one scene a shot")
