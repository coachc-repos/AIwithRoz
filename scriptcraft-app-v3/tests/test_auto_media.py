"""🚀 Everything a build needs is made with it, by the server (user, 2026-12-21: "make sure when making the 2min
clip and then eventually the full video that all elements are immediately rendered b-roll, cartoon images, cartoon
animiations, 3D models so I don't need them in a separate step"). Nothing is paid here: the routes are stand-ins."""
import json, os, sys, tempfile, threading, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ.pop("SCRIPTCRAFT_AUTO_MEDIA", None)
import web_gui as g
import explainer_scenes3d as s3d

# the switch: only a build that asks, and never with the kill switch
assert g._xv_auto_wanted({"auto_media": True}) and not g._xv_auto_wanted({}) and not g._xv_auto_wanted({"auto_media": False})
os.environ["SCRIPTCRAFT_AUTO_MEDIA"] = "0"
assert not g._xv_auto_wanted({"auto_media": True})
os.environ.pop("SCRIPTCRAFT_AUTO_MEDIA")


class P:
    id = "p1"
    def __init__(self): self.data = {"current": "v1", "title": "T"}


proj, logs, calls = P(), [], []
g._xv_log = lambda m, *a, **k: logs.append(m)
running = {"": False, "draw": False, "anim": False, "broll": False}
g._xv.job_running = lambda pid, lane="": running[lane]
g._xv_project = lambda title, pid: proj
state = {"toon_draw": {"missing": 6, "pictures": 6, "running": False}, "toon_anim": {"can": 0},
         "broll": {"on": True, "picks": ["s03", "s07"], "running": False},
         "footage": {"tiles": [{"key": "s34.0", "made": False, "shot": "a kitchen at night", "slide": "s34"},
                               {"key": "s41.0", "made": True, "shot": "a street", "slide": "s41"},
                               {"key": "s50.0", "made": False, "shot": "", "slide": "s50"}]}}
g._xv_state = lambda p: json.loads(json.dumps(state))


class Web:
    def post(self, path, json=None, headers=None):
        calls.append((path.rsplit("/", 1)[1], dict(json)))
        kind = calls[-1][0]
        if kind == "broll":                                # the b-roll runs for a moment: the boards' footage waits for it
            running["broll"] = True
            def bdone():
                time.sleep(0.2); running["broll"] = False
            threading.Thread(target=bdone, daemon=True).start()
        if kind == "toon-draw" and not json.get("animate"):
            running["draw"] = True                         # the drawings run for a moment, then the shots can move
            def done():
                time.sleep(0.3); state["toon_draw"]["missing"] = 0; state["toon_anim"]["can"] = 6; running["draw"] = False
            threading.Thread(target=done, daemon=True).start()
        class R:
            def get_json(self_): return {"success": True}
        return R()


g.app.test_client = lambda: Web()

# 1. not wanted: nothing at all
made = []
s3d.people_missing = lambda p: ["Elon Musk"]
s3d.things_missing = lambda p: ["Cybercab"]
s3d.make_models = lambda p, client, cancel, status, log: made.append(1) or {"message": "2 3D model(s) made."}
g._xv_auto_media_after_job(proj, object(), wanted=False)
assert not made and not calls and "p1" not in g._XV_AUTO

# 2. wanted: the models in the job, then the lanes, then the animation after the drawings
g._xv_auto_media_after_job(proj, object(), wanted=True)
assert made == [1], "the missing 3D figures and models are made inside the build's job"
g._XV_AUTO["p1"].join(timeout=20)
assert not g._XV_AUTO["p1"].is_alive()
kinds = [(k, bool(b.get("animate"))) for k, b in calls]
assert kinds[:3] == [("toon-draw", False), ("broll", False), ("post-videos", False)], kinds
assert sorted(kinds[3:]) == [("footage", False), ("toon-draw", True)], kinds        # after the b-roll, after the drawings
foot = next(b for k, b in calls if k == "footage")
assert foot == {"title": "T", "action": "make", "keys": ["s34.0"]}, foot           # only the cut-outs not made that have a shot
assert any("footage cut-out(s) of the boards" in m for m in logs), logs
assert calls[1][1] == {"title": "T", "action": "make", "slides": ["s03", "s07"]}, calls[1]
assert any("Started by themselves with the build" in m and "6 cartoon picture(s)" in m and "b-roll for 2 scene(s)" in m for m in logs), logs
assert any("Grok animates 6 shot(s)" in m for m in logs), logs

# 3. nothing missing: nothing is started twice, no model call
calls.clear(); made.clear(); logs.clear()
s3d.people_missing = lambda p: []; s3d.things_missing = lambda p: []
state.update(toon_draw={"missing": 0, "running": False}, toon_anim={"can": 0}, broll={"on": True, "picks": [], "running": False}, footage={"tiles": []})
out = g._xv_auto_media("p1", "T", wait=1, pause=0.05)
assert not made and [k for k, _ in calls] == ["post-videos"], calls      # (the posts' route itself says when there is nothing)

# 4. a build still running after the wait: nothing is started
calls.clear(); running[""] = True
clock = [0.0]
def tick(): clock[0] += 200.0; return clock[0]
import types
g.time = types.SimpleNamespace(time=tick, sleep=lambda s: None)
try:
    assert g._xv_auto_media("p1", "T", wait=0, pause=0.01) == {"started": []} and not calls
finally:
    g.time = time; running[""] = False

# 5. the three builds send it on; a model failure never fails the build
src = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert src.count("_xv_auto_media_after_job(") == 4 and src.count("auto_media = _xv_auto_wanted(data)") == 3
def boom(*a, **k): raise RuntimeError("Meshy is down")
s3d.people_missing = lambda p: ["Elon Musk"]; s3d.make_models = boom
g._xv_models_after_job(proj, object())
assert any("3D models not made with the build" in m for m in logs), logs
print("OK auto media")

# 🧹 every new script is read for the lines a viewer must never get (the creator, 2026-12-21: "make sure the bugs we
# are fixing with the current script does NOT happen again with new scripts")
from linedrive_azure.agents import pro_script_writer as w
script = ('Title: Elon on AI This Week\n\nFINAL HOOK:\nHost:\nFrom December thirteenth to December twentieth, we found forty three Elon Musk posts. '
          'Fifteen were about AI.\n\n[ON SCREEN / RESOLVE] The answered post showed "Not found" in our search. Show the card with that note.\n'
          'Host:\nOn Saturday, Elon replied: "There are also usage bugs that are being fixed." The post that reply answered did not load in our search. '
          'He wrote two words: "first of all." Our search did not show what that post answered. Then he went on.\n\n'
          'Christian and I have more than forty years combined at top software companies, and a cost claim is not a price list. One Tesla price is published.\n'
          '[SRC: https://x.com/elonmusk/status/2134474287478452680]\n')
clean, cut = w.leak_guard(script)
assert len(cut) == 4 and {c["why"] for c in cut} == {"how the script was made", "the hosts' experience"}, cut
for gone in ("our search", "Our search", "did not load", "forty years combined", "Not found"):
    assert gone not in clean, gone
for kept in ("we found forty three Elon Musk posts", 'Elon replied: "There are also usage bugs that are being fixed."', 'He wrote two words: "first of all."',
             "Then he went on.", "One Tesla price is published.", "[SRC: https://x.com/elonmusk/status/2134474287478452680]", "FINAL HOOK:"):
    assert kept in clean, kept
assert w.leak_guard(clean) == (clean, []) and w.leak_summary(cut).startswith("🧹 4 line(s) taken out of the script")
assert "leak_guard(raw_script_content)" in (ROOT / "web_gui.py").read_text(encoding="utf-8")
print("OK script leak guard")

# ✂️ a footage cut-out that was just filmed shows at once: the preview's reload key has the tiles (2026-12-21)
assert "((s.footage || {}).tiles || []).map(t => [t.key, t.made, t.url])]);" in (ROOT / "templates/index.html").read_text(encoding="utf-8")
print("OK the preview reloads for new footage")

# ⏸ a pause before a scene: silence in the narration before its first word (the creator, 2026-12-21)
import explainer_reread as rr, wave, struct, tempfile as _tf
_d = Path(_tf.mkdtemp())
with wave.open(str(_d / "n.wav"), "wb") as wf:
    wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(48000)
    wf.writeframes(b"".join(struct.pack("<hh", 9000, 9000) for _ in range(48000 * 2)))        # two seconds of sound
rr.insert_silence(_d / "n.wav", 1.25, 1.0, _d / "out.wav")
with wave.open(str(_d / "out.wav"), "rb") as wf:
    assert abs(wf.getnframes() / wf.getframerate() - 3.0) < 0.02, "one second longer"
    wf.setpos(int(48000 * 1.5)); quiet = struct.unpack("<hh", wf.readframes(1))
    wf.setpos(int(48000 * 2.6)); loud = struct.unpack("<hh", wf.readframes(1))
assert quiet == (0, 0) and loud[0] > 5000, (quiet, loud)
for bad in (0.05, 9, "x"):
    try:
        rr.plan_pause(None, "s01", bad); raise SystemExit("a pause is 0.2 to 5 seconds")
    except rr.ScriptError:
        pass
_g = (ROOT / "web_gui.py").read_text(encoding="utf-8"); _t = (ROOT / "templates/index.html").read_text(encoding="utf-8")
assert 'if action == "pause":' in _g and "_rr.plan_pause(p, sid, data.get(\"seconds\"))" in _g and "fresh=[]" in _g
assert "async function xvScriptPause(id)" in _t
print("OK a pause before a scene")

# ☁️ the script with the passages added for missed posts goes to the cloud library too (the creator, 2026-12-21:
# "does the new script of the new posts get added to the latest script and saved to cloud in case I have to reload?")
import json as _json
_blobs = {"ld-abc/versions/v-1/artifacts.json": _json.dumps({"script_id": "ld-abc", "version_id": "v-1", "enhanced_script": "Title: T\nScript-ID: ld-abc\nScript-Version: v-1\nOld words.",
                                                              "brief": "the brief", "thumbnails": [{"filename": "a.png"}]}).encode()}
class _Blob:
    def __init__(self, name): self.name = name
    def readall(self): return _blobs[self.name]
class _CC:
    def download_blob(self, name): return _Blob(name)
class _Proj:
    data = {"title": "T"}
    def __init__(self, script): self._s = script
    def read(self, name): return self._s
_keep = (g._artifacts_enabled, g._artifacts_container, g._artifacts_upload_bytes, g._read_version_artifacts)
try:
    g._artifacts_enabled = lambda: True
    g._artifacts_container = lambda: _CC()
    g._artifacts_upload_bytes = lambda name, data, ctype="": _blobs.__setitem__(name, data)
    g._read_version_artifacts = lambda sid, vid: _json.loads(_blobs[f"{sid}/versions/{vid}/artifacts.json"])
    new_script = "Title: T\nScript-ID: ld-abc\nScript-Version: v-1\nOld words.\n\nHeading: More Posts This Week\nHost:\nA new passage."
    got = g._xv_script_to_cloud(_Proj(new_script))
    assert got == {"cloud": True, "script_id": "ld-abc", "version_id": "v-1"}, got
    man = _json.loads(_blobs["ld-abc/versions/v-1/artifacts.json"])
    assert man["enhanced_script"] == new_script and man["brief"] == "the brief" and man["thumbnails"] == [{"filename": "a.png"}], "the version's other parts stay"
    kept = [k for k in _blobs if "/script_before_" in k]
    assert len(kept) == 1 and _blobs[kept[0]].decode().endswith("Old words."), "the script as it was is kept beside it"
    assert g._xv_script_to_cloud(_Proj(new_script)).get("same") is True and len([k for k in _blobs if "/script_before_" in k]) == 1
    assert g._xv_script_to_cloud(_Proj("no ids here"))["cloud"] is False
    g._artifacts_enabled = lambda: False
    assert g._xv_script_to_cloud(_Proj(new_script)) == {"cloud": False, "why": "cloud storage is not set up on this computer"}
finally:
    g._artifacts_enabled, g._artifacts_container, g._artifacts_upload_bytes, g._read_version_artifacts = _keep
assert "saved = _xv_script_to_cloud(proj)" in (ROOT / "web_gui.py").read_text(encoding="utf-8")
print("OK the script with new passages is saved to the cloud library")

# A lane's job must be in the page's job list, or the page never asks again and its spinner turns for ever
# (user, 2026-12-22: "the feature to add posts with date range just keep going -- doesn't error or return":
# the search had ended with 26 posts, but its lane was not a listed lane).
import re as _re
import explainer_video as _xvv
for _lane in set(_re.findall(r'lane="([a-z]+)"', _g)):
    assert _lane == "scene" or _lane in _xvv.JOB_LANES, f"lane {_lane} is not in JOB_LANES"
assert "!!(d.late_posts && d.late_posts.running)" in _t
print("OK every job lane is listed for the page")

# The viewer's size (user, 2026-12-22: "I need to be able to size the viewer to make it bigger and the property panes
# ... will get smaller"): a bar between the viewer and the panes, and one under the viewer.
assert 'grid-template-columns:minmax(0, 1fr) 6px var(--xv-side, 430px)' in _t and 'max-height:var(--xv-view-h, 50vh)' in _t
assert 'id="xvSizeH"' in _t and 'id="xvSizeV"' in _t and "function _xvSizeInit()" in _t and "localStorage.setItem('xvSideW'" in _t
print("OK the viewer and the panes can be sized")

# A pause after a new slide (user, 2026-12-22: "there needs to be a pause after the last added scene from new post
# given it is right before the 'thank you' scene at the end").
assert _xvv.insert_pause(1) == 1.0 and _xvv.insert_pause(99) == _xvv.INSERT_PAUSE_MAX and _xvv.insert_pause(-2) == 0.0 and _xvv.insert_pause("x") == 0.0
_x = (ROOT / "explainer_video.py").read_text(encoding="utf-8")
assert '+ insert_pause(rec.get("pause_after"))' in _x and 'rec["pause_after"] = insert_pause(pause)' in _x
assert "_xv.insert_update(proj, made[-1], pause=_elon_weekly.LATE_PAUSE)" in _g and "Pause after <select" in _t
print("OK a pause after a new slide; the last missed-post scene gets one")

# A quote read out over a 3D scene (user, 2026-12-22: "put the quote somewhere over the 3D scene and highlight along
# with the script instead of just reading it as the scene will just pause").
import explainer_scenes3d as _s3
import explainer_video as _xq
_sp = 'On Monday, Elon shared a post from SpaceX. SpaceX wrote: "Our Starlink production facility in Bastrop, Texas, is home to the terminals." Elon added: "K3 or bust!"'
_tl = _xq.voice_timeline(_xq.talk_timeline(_sp, 20.0).words, 100.0)
_cards = _s3.read_cards(_sp, _tl, 99.0, 121.0, 0.0, 100.0, 120.0)
assert len(_cards) == 1 and _cards[0]["who"] == "SpaceX" and len(_cards[0]["words"]) == 12, _cards       # "K3 or bust!" is too short for a card
_ts = [w[1] for w in _cards[0]["words"]]
assert _ts == sorted(_ts) and 100.0 < _ts[0] < _ts[-1] <= _cards[0]["t1"] <= 120.0 and _cards[0]["words"][0][0] == "Our"
assert _s3.read_who("a post from the account C_3C_3. That account wrote: ") == "C_3C_3" and _s3.read_who("He wrote: ") == ""
assert _s3.read_who("a post from Senator Schumer. Schumer wrote: ") == "Schumer"
assert _s3.read_cards('He said "Yes." and left.', _tl, 0, 1e9, 0, 0, 1e9) == []
_js = (ROOT / "static/explainer/scene3d.js").read_text(encoding="utf-8")
assert "function updateRead(t, cur)" in _js and "ca *= 1 - readA;" in _js and "#s3d-read .rq span.now" in (ROOT / "explainer_styles.py").read_text(encoding="utf-8")
print("OK a quote read out over a 3D scene has a card whose words light as they are spoken")

# Scene numbers on the page (user, 2026-12-22: "name the new scenes 103, 104, 105, 106"; picked "Renumber on the page").
assert "function _xvNums()" in _t and "function _xvNum(id) { return _xvNums()[id] || id; }" in _t
assert "_xvNum(m.id) + ' · new'" in _t and "_xvEsc(_xvNum(m.id)) + '</option>')" in _t
print("OK new scenes take the next number on the page and later scenes move up")

# ⏸ the pause after any scene, set to a length: silence put in or taken out (the creator, 2026-12-23)
_comp = {"slides": [{"id": "s01", "w0": 0.0, "kind": "slide"}, {"id": "vi_x", "insert": True, "new_slide": True, "kind": "slide"},
                    {"id": "s02", "w0": 3.0, "kind": "slide"}, {"id": "s03", "w0": 5.0, "kind": "scene"}]}
_words = [{"text": "One.", "start": 0.0, "end": 1.8}, {"text": "Two", "start": 3.0, "end": 3.4}, {"text": "more.", "start": 3.5, "end": 4.9}, {"text": "Three.", "start": 5.0, "end": 5.6}]
assert rr.pauses_after(_comp, _words) == {"s01": 1.2, "s02": 0.1}, rr.pauses_after(_comp, _words)
with wave.open(str(_d / "q.wav"), "wb") as wf:                  # 1 s of sound, 1 s of silence, 1 s of sound
    wf.setnchannels(2); wf.setsampwidth(2); wf.setframerate(48000)
    wf.writeframes(b"".join(struct.pack("<hh", 9000 if (k // 48000) != 1 else 0, 9000 if (k // 48000) != 1 else 0) for k in range(48000 * 3)))
_qa, _qb = rr.quiet_span(_d / "q.wav", 0.5, 2.5)
assert abs(_qa - 1.0) < 0.05 and abs(_qb - 2.0) < 0.05, (_qa, _qb)
rr.cut_silence(_d / "q.wav", 1.2, 1.8, _d / "q2.wav")
with wave.open(str(_d / "q2.wav"), "rb") as wf:
    assert abs(wf.getnframes() / wf.getframerate() - 2.4) < 0.02, "0.6 s of silence taken out"
for bad in (-1, 9, "x"):
    try:
        rr.plan_pause_after(None, "s01", bad); raise SystemExit("a pause is 0 to 5 seconds")
    except rr.ScriptError:
        pass
assert 'if action == "pause_after":' in _g and "_rr.plan_pause_after(p, sid, data.get(\"seconds\"))" in _g and "_rr.cut_silence(" in _g
assert 'out["pauses"] = _rr_p.pauses_after(comp' in _g and "function _xvPauseCell(m, running)" in _t and "_xvPauseCell(m, running), " in _t
print("OK the pause after a scene can be set longer or shorter")

# 📸 a scene added later picks its post by its OWN words; 💬 its read-out quote gets a card on a flat slide too, with
# the X logo when the quote is a post (the creator, 2026-12-23)
import explainer_scenes3d as _s3 , explainer_video as _xvv
_src = (ROOT / "explainer_video.py").read_text(encoding="utf-8")
assert 'if _m.get("new_slide") and str(_m.get("spoken") or "").strip() and not said_all.get(_m["id"]):' in _src and "_pshots.dress(out[\"html\"], self, said_all)" in _src
_say = 'The same day, Elon shared a post from the account C_3C_3. That account wrote: "Grok is the only politically centered Super Intelligence. No one else is close." Elon agrees.'
_fr = _s3.flat_reads({"slides": [{"id": "vi_a", "new_slide": True, "spoken": _say, "t0": 100.0, "t1": 120.0},
                                 {"id": "vi_b", "new_slide": True, "spoken": _say, "t0": 120.0, "t1": 140.0},
                                 {"id": "s01", "spoken": _say, "t0": 0.0, "t1": 20.0}]}, skip=["vi_b"])
assert [r["id"] for r in _fr] == ["vi_a"] and _fr[0]["reads"][0]["who"] == "C_3C_3" and _fr[0]["reads"][0]["x"] is True, _fr
assert 100.0 <= _fr[0]["reads"][0]["t"] < _fr[0]["reads"][0]["t1"] <= 120.0 and len(_fr[0]["reads"][0]["words"]) == 13
_rt = (ROOT / "static/explainer/runtime.js").read_text(encoding="utf-8"); _sj = (ROOT / "static/explainer/scene3d.js").read_text(encoding="utf-8")
assert "function placeSlideReads(t)" in _rt and "CFG.slide_reads" in _rt and '"slide_reads": slide_reads or []' in _src
assert "(r.x ? ' x' : '')" in _rt and "(r.x ? ' x' : '')" in _sj
_st = (ROOT / "explainer_styles.py").read_text(encoding="utf-8")
assert "#s3d-read .rd.x::after, #xv-read .rd.x::after" in _st and "#s3d-read .rq span.now, #xv-read .rq span.now" in _st
print("OK added post scenes: own words pick the post, the quote card on flat slides, the X logo")

# 😂 an emoji answer fills its 3D bubble (the creator, 2026-12-23)
assert "An emoji answer fills its bubble or screen" in _sj and "boardTex(o.text, '', '#121824', 520, 300, 66), 1.3, 0.75" in _sj
# 🎬 videos of posts added later go on the scenes added for them; what the first look found is kept
import explainer_postvideos as _pv
_scr = "Intro https://x.com/elonmusk/status/1111111111 words.\n\nHeading: More Posts This Week\n[SRC: https://x.com/elonmusk/status/2222222222]\nHost:\nXFreeze wrote about electricity crunch warnings this week."
_at = _pv.late_pos(_scr)
assert _at is not None and [p["id"] for p in _pv.script_posts(_scr) if p["pos"] >= _at] == ["2222222222"]
_got = _pv.find(_scr, reader=lambda ids: {i: {"served": True} for i in ids}, prober=lambda url: None, from_pos=_at)
assert _got["posts"] == 1, _got
assert _pv.late_slide({"pos": _scr.find("2222222222"), "text": ""}, _scr, [{"id": "vi_1", "spoken": "Elon laughed."}, {"id": "vi_2", "spoken": "XFreeze wrote about the electricity crunch warnings Elon gave."}]) == "vi_2"
assert "_xpv_l.pull(proj, cancel=cancel, status=status, log=_xv_log, from_pos=new_from)" in _g and "_xpv.late_pos(proj.read(\"script.txt\") or \"\")" in _g
print("OK emoji in a 3D bubble is large; videos of added posts go on their scenes")

# 🖍️ icons drawn on the board; 🏷️ a logo a 3D or added scene names is a need
# ✏️ on a board surface every icon is the same white chalk drawing, and a mark a slide draws itself is chalk too
import explainer_icons2d as _ic
_ck = _ic.svg("cross", "#f26d6d", chalk=True)
assert 'id="hx"' in _ck and 'filter="url(#ck)"' in _ck and "#f26d6d" not in _ck and "stroke:#fff" in _ck
assert _ic.uri("cross", "#f26d6d", chalk=True) == _ic.uri("cross", "", chalk=True) != _ic.uri("cross", "#f26d6d")
assert _ic.svg("phone", "") and "url(#gl)" in _ic.svg("phone", "")            # (the glass icon is as it was)
assert 'id="chalk-mark"' in (ROOT / "static/explainer/surface.js").read_text(encoding="utf-8")
_css = (ROOT / "static/explainer/design.css").read_text(encoding="utf-8")
assert "svg.chalk-mark { filter: url(#chalk-mark)" in _css and "MARK_MAX = 170" in (ROOT / "static/explainer/surface.js").read_text(encoding="utf-8") and "img.sc-ico.chalk-ico" in _css and "html.surf-slate .h1, html.surf-slate .h2, html.surf-slate .h3 { padding-top: 0.17em; }" in _css
assert 'CHALK_ICON_SURFACES = frozenset(("slate", "lab", "chalk"))' in _src and "_ico_c.uri(name.group(1), chalk=True)" in _src
# 🎬 a clip cut from a post's own address is that post's video, whatever the list of finds says
import explainer_postshots as _psh
assert list(_psh.post_video_clips({"post_videos": {"added": []}, "youtube": {"videos": [{"id": "yt_1", "url": "https://x.com/elonmusk/status/2134477091307446503"}],
        "clips": [{"id": "yc_1", "video": "yt_1", "label": "@elonmusk: his video", "status": "ready"}, {"id": "yc_2", "video": "up_1", "label": "Demo", "status": "ready"}]}})) == ["2134477091307446503"]
assert "A logo a 3D scene names, or a scene added later uses, is a logo the video needs" in _src
print("OK drawn icons; logos of 3D and added scenes are listed as needs")

# 🎛 scenes added later are dealt a style in a mixed video; 🔊 a post's video is its own scene; boxes do not lie on each other;
# the six always-on switches have no tick box
assert "def _xv_deal_added(proj, ids: list, notes: Optional[dict] = None, *, rewrite: bool = True)" in _g and "_xv_deal_added(proj, made, notes)" in _g
assert "function unstack(s)" in _rt and "slides.forEach(unstack); slides.forEach(prep);" in _rt
assert "shapes >= 1 && shapes <= 3" in (ROOT / "static/explainer/surface.js").read_text(encoding="utf-8")
for _id in ("xvHudLabel", "xvPunch", "xvPunchLines", "xvBrollOn", "xvAutoMediaOn", "xvComprehensionWork"):
    _i = _t.index('id="%s"' % _id); _lab = _t[_t.rfind("<label", 0, _i):_i]
    assert 'style="display:none;' in _lab, _id
assert "function _xvAlwaysOn(s)" in _t and "function _xvAutoMediaOn() { return true; }" in _t
print("OK added scenes join the style mix; boxes are unstacked; six switches are always on")

# ✂️ scenes that are gone take no room on the timeline and have no number; a breath at every cut (2026-12-23)
_t = (ROOT / "templates/index.html").read_text(encoding="utf-8"); _g = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert "function _xvPct(t)" in _t and "function _xvAtPct(frac)" in _t and "const pct = t => _xvPct(t).toFixed(3) + '%';" in _t
assert "scenes.forEach((m, i) => { out[m.id] = 's' + String(i + 1).padStart(pad, '0'); });" in _t and "const XV_JOIN_MS = 350" in _t
assert 'out["removed_ranges"]' in _g and 'out["removed"] = sorted(_gone)' in _g
_xs = (ROOT / "explainer_video.py").read_text(encoding="utf-8")
assert "JOIN_PAUSE = 0.35" in _xs and "hold_secs = round((END_PAUSE if k in ends else JOIN_PAUSE) * FPS) / FPS" in _xs
print("OK the timeline leaves out scenes that are gone, scenes are numbered as they play, a breath at every cut")

# 📅 the post's day on a weekly episode's thumbnails; Leave out days is off the page; ⏳ the loading bar (2026-12-23)
_t = (ROOT / "templates/index.html").read_text(encoding="utf-8"); _g = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert '"post_day_label"' in _g and "m.post_day_label || ''" in _t and '<span class="pd"' in _t
_i = _t.index("        function _xvRenderTrim() {"); assert "el.style.display = 'none'; el.innerHTML = '';\n            return;" in _t[_i:_i + 700]
assert 'id="xvLoad"' in _t and "function _xvLoadShow(step)" in _t and "_xvLoadDone('view', true);" in _t and "if (firstRead) _xvLoadShow('read');" in _t
print("OK post days on weekly thumbnails, no Leave out days box, a loading bar when a video opens")

# ⏳ the preview waits for a cartoon shot's clip, and warms the clips near the playhead (2026-12-23)
_rt = (ROOT / "static/explainer/runtime.js").read_text(encoding="utf-8"); _t = (ROOT / "templates/index.html").read_text(encoding="utf-8")
assert "function toonWarm(secs, t)" in _rt and "parent.postMessage({ xv: 'buffer', on: on }, '*')" in _rt and "toonBuffer(waitFor);" in _rt
assert "if (d.xv === 'buffer') { _xv.bufferAt = d.on ? performance.now() : 0; return; }" in _t and "XV_BUFFER_MS = 5000" in _t
print("OK the preview waits for a cartoon clip that is still loading")

# 🚫 no slide tells the viewer about the search (2026-12-23)
import explainer_video as _xvs
_h = '<section id="s1"><div class="chip">Kept</div>\n  <img data-ico="question" style="left:1px">\n  <div class="chip muted">What it answered: not in our search</div></section>'
_o = _xvs.no_search_talk(_h)
assert "not in our search" not in _o and 'data-ico="question"' not in _o and "Kept" in _o
assert _xvs.no_search_talk('<div class="body">Researchers search for a cure. It could not be simpler.</div>') == '<div class="body">Researchers search for a cure. It could not be simpler.</div>'
assert 'out["html"] = no_search_talk(out["html"])' in (ROOT / "explainer_video.py").read_text(encoding="utf-8")
print("OK search talk is taken off every slide")

# A flat slide that shows the post, or has a quote box of its own, gets no read-out quote card (user, 2026-12-23).
import explainer_video as _xvq
_qh = ('<section class="slide" id="vi_a"><div class="skeleton xpost shot"></div></section>'
       '<section class="slide" id="vi_b"><div class="card"><div class="h2">“Try it”</div></div></section>'
       '<section class="slide" id="vi_c"><div class="card"><div class="h2">Three steps</div></div></section>')
assert _xvq.slide_shows_quote(_qh, "vi_a") and _xvq.slide_shows_quote(_qh, "vi_b")
assert not _xvq.slide_shows_quote(_qh, "vi_c") and not _xvq.slide_shows_quote(_qh, "vi_zz")
print("ok: no quote card on a flat slide that shows the post or a quote")

# A short line from a post on X gets its quote card, named for the one who wrote it (user, 2026-12-23: "the newly
# added 3D scene here has an Elon post that is only spoken and not shown").
_say2 = ('On Friday, December 18, Elon shared a post about Grok Bot. The account @Texas_Twins_Dad wrote: "Not sure where to start '
         'with Grok Bot? Give it access to your email and text messages." Elon shared it with his own words: "Try it out! @Bot". '
         'He is pointing people to the Grok Bot feature.')
_fr2 = _s3.flat_reads({"slides": [{"id": "vi_q", "new_slide": True, "spoken": _say2, "t0": 10.0, "t1": 34.0}]})
_r2 = _fr2[0]["reads"]
assert [r["who"] for r in _r2] == ["@Texas_Twins_Dad", "Elon Musk"], [r["who"] for r in _r2]
assert [w[0] for w in _r2[1]["words"]] == ["Try", "it", "out!", "@Bot"] and _r2[1]["x"]
assert _r2[1]["t1"] - _r2[1]["t"] >= 2.5, _r2[1]
assert _s3.read_cards('He called it "a very good plan" in the end.', None, 0, 9, 0, 0, 9) == []
print("ok: a short line from a post on X gets its card, named for its writer")

# A part that waits for the week's closing line is taken off a scene that no longer says it (user, 2026-12-23).
_ch = ('<section id="vi_a" data-at="x"><div class="card">A</div><div class="card" data-at="And that was it for the week">'
       '<div class="row"><div class="h3">That\'s the week</div></div></div><div class="card">B</div></section>'
       '<section id="vi_b"><div data-at="And that was it for the week">Done</div></section>')
_co = _xvq.no_unsaid_close(_ch, {"vi_a": "Elon replied.", "vi_b": "He agreed. And that was it for the week."})
assert "That's the week" not in _co and ">A</div><div class=\"card\">B</div></section>" in _co and ">Done</div>" in _co, _co
print("ok: the closing card leaves a scene that no longer says the closing line")
assert _s3.read_who('Also on Wednesday, December 23, Elon replied to saprmarks, who wrote, ') == "saprmarks"
assert _s3.read_who('Elon shared a post from Jesse Peltan, who wrote: ') == "Jesse Peltan"
assert _s3.read_who('code." Elon replied, ') == "Elon"
print("ok: the quote card names the one who wrote, not the one who answered")

# ⬇️ A clip made in the Clips tab can be saved as an MP4 file under its own name (user, 2026-12-23).
_pg = (_HERE.parent / "templates" / "index.html").read_text() if "_HERE" in globals() else open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "templates", "index.html")).read()
_wg = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "web_gui.py")).read()
assert "⬇️ MP4</a>" in _pg and "&download=1&name=" in _pg
assert 'download_name=(f"{want}{path.suffix}" if want else path.name)' in _wg
print("ok: a clip downloads as an MP4 under its name")
assert "(m.new_slide ? _xvPostTagCell(m, running) + _xvFootageCell(m, running) : '') + _xvInsertAddCell(m, running)" in _pg
print("ok: an added scene's card has the post tag corner menu")

# ⏱️ An added scene's quote lights on the voice: its words' measured times are used when the talk track has them
# (user, 2026-12-23: "the audio of the script is not in beat with the quote text on the 3D scenes").
_tw = [{"text": w, "start": 5.0 + i, "end": 5.4 + i} for i, w in enumerate("He wrote: \"Try it out now please, friends.\" Done.".split())]
_tl = _xvq.talk_timeline('He wrote: "Try it out now please, friends." Done.', 20.0, _tw)
assert [w["start"] for w in _tl.words][:3] == [5.0, 6.0, 7.0]
assert _xvq.talk_timeline("one two three four five six seven eight nine ten", 9.0, _tw[:3]).words[0]["start"] < 1.0      # (too few: spread)
_fr3 = _s3.flat_reads({"slides": [{"id": "vi_t", "new_slide": True, "spoken": 'Elon shared a post. He wrote: "Try it out now please, friends." Done.',
                                   "talk_words": [{"text": w, "start": 5.0 + i, "end": 5.4 + i} for i, w in enumerate('Elon shared a post. He wrote: "Try it out now please, friends." Done.'.split())],
                                   "t0": 100.0, "t1": 125.0}]})
assert _fr3 and abs(_fr3[0]["reads"][0]["words"][0][1] - 111.0) < 0.01, _fr3      # "Try" is the 7th word: 100 + 5 + 6
assert "_xv_talk_time(proj, iid, key)" in _wg and '_xv_talk_time(proj, rec["id"], cfg["key"])' in _wg and 'if action == "time_talks":' in _wg
print("ok: an added scene's words are timed, and its quote lights on them")

# 🖼️ A post with a picture shows more of itself where its slide has room (user, 2026-12-23).
_rtg = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "static", "explainer", "runtime.js")).read()
_psg = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "explainer_postshots.py")).read()
assert "function growPost(el)" in _rtg and "try { growPost(el); }" in _rtg and "(an svg has no offsets)" in _rtg
assert "data-full=" in _psg and "CARD_GROW_MIN" in _psg
print("ok: a post card with a picture grows into the room under it")

# ⏩ The preview plays at 1.25, 1.5 or 2 times its speed (user, 2026-12-23).
_pg2 = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "templates", "index.html")).read()
_rt2 = open(__import__("os").path.join(__import__("os").path.dirname(__file__), "..", "static", "explainer", "runtime.js")).read()
assert 'id="xvRate"' in _pg2 and all(f'<option value="{v}">' in _pg2 for v in ("1", "1.25", "1.5", "2"))
assert "/ 1000) * _xvRate();" in _pg2 and "rate: _xvRate() }" in _pg2 and "el.preservesPitch = true; el.playbackRate = r;" in _pg2
assert "if (d.rate) { PLAY_RATE =" in _rt2 and "function rateVideos()" in _rt2 and "if (toonPlay) rate *= PLAY_RATE;" in _rt2
print("ok: the preview plays at 1.25x, 1.5x and 2x")
