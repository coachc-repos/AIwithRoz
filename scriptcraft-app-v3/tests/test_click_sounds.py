"""Click sounds (user, 2026-11-28): a crisp click as a checkmark pops in and a
soft tick as each item of a list comes in, in the render and the preview; on
unless the project turns them off. Also the 3D look's caption card shadow and
the darker, finer desk wood asked for the same day.

    python scriptcraft-app-v3/tests/test_click_sounds.py
"""
from __future__ import annotations

import array
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

TICK = ('<svg class="{cls}" width="56" height="56" viewBox="0 0 56 56" data-anim="pop" data-at="{at}">'
        '<rect x="4" y="4" width="48" height="48" rx="10" fill="#f5b83d"/>'
        '<path d="M15 29 L24 38 L41 19" fill="none" stroke="#090c12" stroke-width="6"/></svg>')
ROW = ('<div class="card it"><svg width="56" height="56" viewBox="0 0 56 56"><rect x="4" y="4" width="48" height="48"'
       ' rx="10" fill="none" stroke="#2a3446" stroke-width="4"/></svg>{tick}<span class="body">{label}</span></div>')
RAW = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide"><h1 class="h1">The claim</h1>'
       '<div class="list" data-anim="rise" data-stagger="0.12" data-at="Musk said one founder">'
       + ROW.format(tick=TICK.format(cls="ck", at="run a company"), label="Amount")
       + ROW.format(tick=TICK.format(cls="", at="with bots"), label="Due date")
       + '</div><svg width="600" height="200" viewBox="0 0 600 200" data-anim="draw" data-at="so let me">'
         '<path d="M10 20 L300 180 L590 10" fill="none" stroke="#fff"/></svg>'
         '<div class="card" data-anim="pop" data-at="show you">Not a list</div></section>\n'
       '<section id="s02" data-at="then we test it" data-kind="slide"><h1 class="h1">The test</h1>'
       '<ul><li data-anim="left" data-at="then we test">One</li><li data-anim="left" data-at="step by step">Two</li></ul>'
       '</section>')


def pcm(path: Path) -> array.array:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = array.array("h")
    a.frombytes(raw)
    return a


def lufs(path: Path) -> float:
    import re
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])


def peak_db(a, t0: float, t1: float) -> float:
    seg = a[int(t0 * 48000):int(t1 * 48000)]
    return 20 * math.log10(max(1, max((abs(v) for v in seg), default=1)) / 32768)


CHAT = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide">'
        '<div class="chatui" data-anim="rise" data-at="Musk said one" style="position:absolute; left:160px; top:300px; width:1240px">'
        '<div class="chat-head"><span>Grok Bot</span><span class="chat-dot"></span></div><div class="chat-body"><div class="chat-input">'
        '<div class="chat-text"><span class="chat-type" data-anim="type" data-at="founder can run">Here is my idea: '
        '<span class="slot">[your idea]</span>. </span><span class="chat-type" data-anim="type" data-at="so let me">Act as my bot.</span>'
        '</div><div class="chat-send"></div></div></div></div></section>\n'
        '<section id="s02" data-at="then we test it" data-kind="slide"><h1 class="h1">The test</h1></section>')


def check_typing() -> None:
    """A prompt typed into a chat window: a keystroke for each letter as it appears
    (a space bar for spaces), the keys a little different from each other."""
    assert "type" in xv.ANIMS and {"key1", "key2", "key3", "space"} <= set(xv.SFX_KINDS)
    k1, k2, sp = xv.sfx_click("key1"), xv.sfx_click("key2"), xv.sfx_click("space")
    assert k1 != k2 and len(sp) > len(k1) and max(abs(v) for v in k1) < max(abs(v) for v in xv.sfx_click("check"))
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="xv-type-")))
    p.add_version(xv.split_sections(CHAT), "build", "chat")
    comp = p.compile()
    s1 = next(s for s in comp["slides"] if s["id"] == "s01")
    assert not [w for w in s1["warnings"] if "anim" in w["msg"]], s1["warnings"]
    page = xv.write_page(p, comp, "render", "render.html")
    ev = xv.sfx_events(page)
    keys = [e for e in ev if e["kind"].startswith("key") or e["kind"] == "space"]
    assert len([e for e in ev if e["kind"] == "typing"]) == 2, "a stretch for each typed part"
    text = "Here is my idea: [your idea]. Act as my bot."
    assert len(keys) == len(text), (len(keys), len(text))
    assert sum(1 for e in keys if e["kind"] == "space") == text.count(" ")
    assert len({e["kind"] for e in keys if e["kind"] != "space"}) >= 2, "the keys vary"
    tl = p.timeline()
    first = tl.find("founder can run")[0]
    assert first <= keys[0]["t"] < first + 0.2 and all(b["t"] > a["t"] for a, b in zip(keys, keys[1:]))
    # On screen: the letters typed so far, the cursor after them, [your idea] hidden until reached.
    import asyncio
    async def look():
        exe, new = xv.find_chrome()
        async with xv._Chrome(exe, new) as ch:
            await ch.open(page, 0.25)
            out = []
            for t in (first - 0.1, first + 0.4, first + 1.6, s1["t0"] + 0.02):
                await ch.evaluate(f"window.__seek({t:.3f})")
                out.append(await ch.evaluate("JSON.stringify([document.querySelector('#s01 .chat-text').textContent, "
                                             "!!document.querySelector('#s01 .chat-caret') && document.querySelector('#s01 .chat-caret').style.display !== 'none', "
                                             "document.querySelector('#s01 .slot').style.display, "
                                             "(document.getElementById('xv-focus') || {style: {}}).style.display || '', "
                                             "((document.querySelector('#xv-focus .chat-text') || {}).textContent || ''), "
                                             "document.querySelector('#s01 .chatui').style.visibility])"))
            return [json.loads(x) for x in out]
    before, mid, later, start = asyncio.run(look())
    assert before[0] == "" and not before[1], before
    assert 0 < len(mid[0]) < 17 and mid[1] and mid[2] == "none", mid
    assert later[0].startswith("Here is my idea: [your idea]") and later[2] == "", later
    # Up front: a copy of the chat window, centered over a blurred background, typing along; the one on
    # the slide hidden meanwhile. Not before it appears.
    assert start[3] in ("", "none") and start[5] != "hidden", start                 # not before the window appears
    assert before[3] == "block" and before[4] == "", before                       # up front, nothing typed yet
    assert mid[3] == "block" and mid[4] == mid[0] and mid[5] == "hidden", mid
    assert later[3] == "block" and later[4] == later[0], later
    css = (ROOT / APPS[0] / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
    js = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "#xv-focus .xv-focus-card" in css and "function chatFocus(t)" in js and "dim.style.backdropFilter = blur;" in js
    print(f"ok    a prompt types into a chat window, up front over a blurred background: {len(keys)} keystrokes, the cursor after the letters, [your idea] when reached")


def check_own_typing() -> None:
    """Your own typing sound (channel): a short file is one keystroke played on
    each letter, a longer one a typing recording played across each typing
    stretch; set to a level under the narration; reset to the made keys."""
    root = Path(tempfile.mkdtemp(prefix="xv-own-typing-"))
    work = Path(tempfile.mkdtemp(prefix="xv-own-typing-w-"))
    key = work / "key.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=0.05", "-f", "lavfi", "-i",
                    "sine=frequency=1200:sample_rate=44100:duration=0.04", "-filter_complex", "[0][1]concat=n=2:v=0:a=1",
                    str(key)], check=True)
    t = xv.save_typing_sound(key, "my key.wav", root=root)
    assert t["mode"] == "key" and t["seconds"] < 0.06 and t["name"] == "my key.wav", t     # leading silence trimmed
    a = pcm(Path(t["file"]))
    assert abs(max(abs(v) for v in a) / 32768 - xv.TYPING_KEY_PEAK) < 0.02
    evs = [{"t": 1.0, "kind": "key1"}, {"t": 1.2, "kind": "key2"}, {"t": 1.4, "kind": "typing", "dur": 0.5}]
    out = work / "k.wav"
    assert xv.sfx_track(evs, 0.0, 2.0, out, typing=t) == 2, "keys from your file; no stretch for one keystroke"
    b = pcm(out)
    assert peak_db(b, 1.0, 1.03) > 20 * math.log10(xv.TYPING_KEY_PEAK) - 1.5 and peak_db(b, 1.45, 1.9) < -80
    loop = work / "typing.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    "aevalsrc='0.5*sin(2*PI*900*t)*lt(mod(t,0.12),0.02)':s=44100:d=3", str(loop)], check=True)
    t2 = xv.save_typing_sound(loop, "typing.wav", root=root)
    assert t2["mode"] == "loop" and 2.5 < t2["seconds"] < 3.1, t2
    lu = lufs(Path(t2["file"]))
    assert abs(lu - xv.TYPING_LUFS) < 2.5, lu
    out2 = work / "l.wav"
    assert xv.sfx_track(evs, 0.0, 2.0, out2, typing=t2) == 1, "the recording plays; the keys do not"
    c = pcm(out2)
    assert peak_db(c, 1.0, 1.35) < -80 and peak_db(c, 1.45, 1.85) > -30 and peak_db(c, 1.95, 2.0) < -80
    xv.remove_typing_sound(root=root)
    assert xv.typing_sound(root=root) == {}
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvTypingRender(t)", "async function xvTypingUpload(input)", "async function xvTypingReset()",
                       "if (keyish && mode === 'loop') return;", "src.loop = true;"):
            assert needle in html, needle
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '@app.route("/api/explainer/sfx/typing", methods=["POST"])' in gui and '"typing_sound": _xv_typing_public(),' in gui
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "kind: 'typing', dur:" in js
    print("ok    your own typing sound: one keystroke on each letter, or a typing recording across each stretch; reset")


def main() -> None:
    check_own_typing()
    check_typing()
    # The sounds: short, peak-limited, the check louder than the tick, the same every time.
    c, i = xv.sfx_click("check"), xv.sfx_click("item")
    assert len(c) == int(xv.SFX_SR * 0.07) and abs(max(abs(v) for v in c) - 0.22) < 1e-6
    assert abs(max(abs(v) for v in i) - 0.22) < 1e-6 and len(i) < len(c) and xv.sfx_click("check") == c   # list ticks as loud
    wav = xv.sfx_wav_bytes("check")
    assert wav[:4] == b"RIFF" and len(wav) > 2 * len(c)
    # The track: a click at each moment in the stretch, silence between.
    work = Path(tempfile.mkdtemp(prefix="xv-sfx-"))
    track = work / "sfx.wav"
    n = xv.sfx_track([{"t": 11.0, "kind": "check"}, {"t": 12.5, "kind": "item"}, {"t": 99, "kind": "check"},
                      {"t": 9.0, "kind": "check"}], 10.0, 4.0, track)
    a = pcm(track)
    assert n == 2 and abs(len(a) / 48000 - 4.0) < 0.001, (n, len(a))
    assert peak_db(a, 1.0, 1.03) > -16 and peak_db(a, 2.5, 2.53) > -16 and peak_db(a, 0.0, 0.95) < -80
    # The page lists them: ticks on the list's rows, clicks on the checkmarks, nothing for the chart line
    # or a card outside a list; <li> items too.
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="xv-sfx-p-")))
    p.add_version(xv.split_sections(RAW), "build", "checks")
    comp = p.compile()
    page = xv.write_page(p, comp, "render", "render.html")
    ev = xv.sfx_events(page)
    kinds = [e["kind"] for e in ev]
    assert kinds.count("check") == 2 and kinds.count("item") == 4, ev
    s1 = next(s for s in comp["slides"] if s["id"] == "s01")
    rows = [e["t"] for e in ev if e["kind"] == "item" and e["t"] < s1["t1"]]
    assert len(rows) == 2 and abs(rows[1] - rows[0] - 0.12) < 0.01, rows          # one after another
    tl = p.timeline()
    ck = [e["t"] for e in ev if e["kind"] == "check"]
    assert abs(ck[0] - tl.find("run a company")[0]) < 0.05 and abs(ck[1] - tl.find("with bots")[0]) < 0.05, ck
    # The mux mixes the track in at unity (both paths); the render does it unless the project turns it off.
    for cmd in (xv.build_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), 0.0, 4.0, [], extra=[track]),
                xv.build_paused_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"),
                                        xv.narration_clock(4.0, hook_end=0, intro_dur=0, end_dur=0, tail=0), [],
                                        extra=[track])):
        g = cmd[cmd.index("-filter_complex") + 1]
        assert str(track) in cmd and "apad=whole_dur=4.000[x0]" in g and "[x0]amix=inputs=2" in g.replace("[narr][x0]", "[x0]"), g
    tv.tone(p.dir / "narration.wav", 220, float(p.data["audio_seconds"]))
    import threading
    out = p.dir / "out.mp4"
    xv.render_video(p, page, start=0.0, end=comp["end"], scale=0.25, crf=30, out=out,
                    status=lambda *a_, **k: None, cancel=threading.Event(), label="test")
    hp = work / "hp.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out), "-vn", "-af", "highpass=f=1500,highpass=f=1500",
                    "-ac", "1", "-ar", "48000", str(hp)], check=True)
    b = pcm(hp)
    assert peak_db(b, ck[0], ck[0] + 0.03) > peak_db(b, ck[0] - 0.4, ck[0] - 0.1) + 15, "a click in the render"
    p.data["sfx"] = False
    out2 = p.dir / "out2.mp4"
    xv.render_video(p, page, start=0.0, end=comp["end"], scale=0.25, crf=30, out=out2,
                    status=lambda *a_, **k: None, cancel=threading.Event(), label="test")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out2), "-vn", "-af", "highpass=f=1500,highpass=f=1500",
                    "-ac", "1", "-ar", "48000", str(hp)], check=True)
    b2 = pcm(hp)
    assert peak_db(b2, ck[0], ck[0] + 0.03) < peak_db(b, ck[0], ck[0] + 0.03) - 15, "off: no click"
    # The preview and the dialog; the caption card's shadow; the desk wood.
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for s in ('id="xvSfx"', "async function xvSfxToggle(on)", "function _xvSfxPlay(from, to)", "_xv.sfx = d.sfx || [];",
                  "'/api/explainer/sfx/' + e.kind + '.wav'"):
            assert s in html, s
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '@app.route("/api/explainer/sfx/<kind>.wav", methods=["GET"])' in gui and '"sfx": d.get("sfx", True) is not False,' in gui
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "window.__xvSfx = function ()" in js and "sfx: sfx }, '*');" in js
        css = (ROOT / app / "explainer_styles.py").read_text(encoding="utf-8")
        assert "box-shadow: 6px 8px 0 rgba(0, 0, 0, 0.16)" in css
        s3 = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        assert "var W = 1024, H = 1024;" in s3 and "seeded(20261128)" in s3 and "_wood.repeat.set(3, 2);" in s3
        assert "scene.background = new T.Color(0x6e5344);" not in s3
        assert "var MAT_T = 0.016, matTop = MAT_T + 0.0015;" in s3 and "o.position.y += MAT_T;" in s3 and "matBox.castShadow = true;" in s3 and "function matShadowTex()" in s3
        dcss = (ROOT / app / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
        assert ".chatui .chat-input" in dcss and ".chat-caret" in dcss
        assert "type (the text types out letter by letter" in (ROOT / app / "explainer_video.py").read_text(encoding="utf-8")
    for name in ("explainer_video.py", "explainer_styles.py", "web_gui.py", "templates/index.html",
                 "static/explainer/runtime.js", "static/explainer/scene3d.js", "static/explainer/design.css"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print(f"ok    {len(ev)} click moments: ticks on list rows one after another, clicks on checkmarks at their words; "
          f"in the render ({out}), not when off")
    print("PASS  click sounds on checkmarks and lists; caption shadow; darker desk wood")


if __name__ == "__main__":
    main()
