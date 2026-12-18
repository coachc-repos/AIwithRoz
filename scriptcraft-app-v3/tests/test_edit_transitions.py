"""New transitions and transition sounds (user, 2026-12-18: "a couple more transitions, like a camera lens that is
flipping", "download some of the open source sound effects that we can then use during those transitions as an
option").

1. lens (an iris closes to a lens, the lens flips, the iris opens), shutter (a shutter snap) and whip (a whip pan)
   are in every list a style is in: the registry, the lengths, the automatic rotation (now and then), the clip
   filter, the page's two menus, and transitions.js.
2. In the real page each one draws what it says: the lens covers the frame around a round opening and swaps the
   picture when it is edge-on; the shutter is shut at the middle; the whip smears both pictures inside a filter.
3. Transition sounds are an option (project.data["fx_sfx"], off by default): a sound for every style, made by the
   app, a file in the sfx folder in its place; the page lists one moment per stylized transition only when on;
   the render mixes them (also with click sounds off); `fetch` takes only an approved list and is never called.

No Claude and no network; Chrome is used when it is installed.

    python scriptcraft-app-v3/tests/test_edit_transitions.py
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import os
import re
import struct
import sys
import tempfile
import wave
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "scriptcraft-app-v3"
sys.path.insert(0, str(APP))
EDIT = ("lens", "shutter", "whip")


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, APP / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


xv = load("explainer_video")
import explainer_fxsound as fxs  # noqa: E402  (the one explainer_video loaded)


def check_registry() -> None:
    assert xv.TRANSITION_STYLES[-4:] == EDIT + ("xmas",), xv.TRANSITION_STYLES
    # 🎄 Christmas: a style like the others, but only where it is picked (never automatic).
    assert 0.9 <= xv.TRANSITION_DURS["xmas"] <= 1.1 and "xmas" in xv.SLIDE_FX_CHOICES
    assert xv._clip_fx_filters("xmas", 1.0, 0.5, 0, 3.0).startswith(",")
    assert all("xmas" not in cyc for cyc in xv._STYLE_CYCLE.values()) and "xmas" not in xv.HOOK_CYCLE
    assert fxs.STYLE_SOUND["xmas"] == "fx-bells" and fxs.KINDS["fx-bells"]["fx"] == "bells"
    auto = [{"id": f"s{i:02d}", "t0": i * 6.0, "t1": i * 6.0 + 6.0, "kind": ("slide", "scene", "chapter")[i % 3], "text": f"Step {i} scene",
             "section": "A", "section_key": "a"} for i in range(80)]
    assert "xmas" not in {e["style"] for e in xv.plan_slide_transitions(auto, mode="full")}
    assert xv.normalize_gaps({"s01>s02": {"fx": "xmas", "dur": "normal"}}) == {"s01>s02": {"fx": "xmas", "dur": "normal"}}
    for st in EDIT:
        assert 0.4 < xv.TRANSITION_DURS[st] < 1.4 and st in xv.SLIDE_FX_CHOICES, st
        assert xv._clip_fx_filters(st, 1.0, 0.5, 0, 3.0).startswith(","), st
        assert st in fxs.STYLE_SOUND
    used = [st for cyc in xv._STYLE_CYCLE.values() for st in cyc]
    for st in EDIT:
        assert used.count(st) >= 1, f"{st} is in the automatic rotation"
        # now and then, not every time: at most one place in any list
        assert all(cyc.count(st) <= 1 for cyc in xv._STYLE_CYCLE.values()), st
    assert xv.HOOK_STYLE == "slam" and not set(EDIT) & set(xv.HOOK_CYCLE), "the opening keeps its own cuts"
    tr = (APP / "static/explainer/transitions.js").read_text(encoding="utf-8")
    known = tr.split("var known = {", 1)[1].split("};", 1)[0]
    for st in xv.TRANSITION_STYLES:
        assert re.search(r"\b%s: 1" % st, known), st
    for needle in ("function drawLens(", "function drawShutter(", "function drawWhip(", "function lensMove(", "function whipDef(",
                   "function drawXmas(", "fx.style === 'xmas'", "fx.style === 'lens'", "fx.style === 'shutter'", "fx.style === 'whip'", "lens: 0.5, shutter: 0.5, whip: 0.5"):
        assert needle in tr, needle
    ui = (APP / "templates/index.html").read_text(encoding="utf-8")
    for label in ("Lens flip", "Shutter snap", "Whip pan", "Christmas"):
        assert ui.count(label) >= 2, label
    for needle in ('id="xvFxSfx"', "async function xvFxSfxToggle(", "{ fx_sfx: !!on }", "s.slide_sfx_off, s.fx_sfx,"):
        assert needle in ui, needle
    gui = (APP / "web_gui.py").read_text(encoding="utf-8")
    assert '"fx_sfx": bool(d.get("fx_sfx"))' in gui and 'if "fx_sfx" in data:' in gui
    # a plan that asks for one by name plays it
    many = [{"id": f"s{i:02d}", "t0": i * 6.0, "t1": i * 6.0 + 6.0, "kind": "slide", "text": f"Scene {i}", "section": "A",
             "section_key": "a"} for i in range(4)]
    ev = xv.plan_slide_transitions(many, mode="full", overrides={"s01": "lens", "s02": "shutter", "s03": "whip"})
    assert [e["style"] for e in ev if e["id"] in ("s01", "s02", "s03")] == list(EDIT), ev


def _card(sid, t0, t1, bg, panel):
    return (f'<section class="slide kind-slide" id="{sid}" data-kind="slide" data-t0="{t0:.3f}" data-t1="{t1:.3f}" '
            f'data-sidx="0" data-slabel="" data-hud="on" data-transition="push" data-tracker="">'
            f'<div style="position:absolute;left:0;top:0;width:1920px;height:1080px;background:{panel}"></div>'
            f'<h1 class="h1" id="{sid}-h" style="position:absolute;left:200px;top:330px">Heading {sid}</h1>'
            f'<div style="position:absolute;left:1100px;top:300px;width:560px;height:560px;border-radius:280px;background:{bg}"></div>'
            f'</section>')


def _comp(overrides: dict, fx_sfx=None) -> dict:
    times = [(0.0, 3.0), (3.0, 6.0), (6.0, 9.0), (9.0, 12.0)]
    ids = ["a", "b", "c", "d"]
    col = [("#f5b83d", "#13213a"), ("#4c8dff", "#241a12"), ("#3cc878", "#1a2232"), ("#f05252", "#121824")]
    slides = [{"id": i, "t0": t0, "t1": t1, "kind": "slide", "section": "A", "section_key": "a", "text": i}
              for i, (t0, t1) in zip(ids, times)]
    comp = {"html": "\n".join(_card(i, t0, t1, *c) for i, (t0, t1), c in zip(ids, times, col)), "slides": slides,
            "duration": 12.0, "start": 0.0, "end": 12.0, "sections": ["A"], "host_windows": [], "host_sections": []}
    xv.apply_transition_plan(comp, mode="full", overrides=overrides)
    if fx_sfx:
        comp["fx_sfx"] = fx_sfx
    return comp


def _px(png: bytes):
    from PIL import Image
    return Image.open(io.BytesIO(png)).convert("RGB")


def _dark(c) -> bool:
    return max(c) < 28


async def _frames(page: Path, times: list, probe: str = "") -> list:
    exe, new = xv.find_chrome()
    out = []
    async with xv._Chrome(exe, new) as ch:
        await ch.open(page, 0.25, transparent=False)
        for t in times:
            png = await ch.frame(t)
            out.append((_px(png), json.loads(await ch.evaluate(probe)) if probe else None))
        err = await ch.evaluate("window.__err || ''")
    assert not err, err
    return out


PROBE = """JSON.stringify((() => { const pick = id => { const e = document.getElementById(id);
    return {tf: e.style.transform || '', f: e.style.filter || '', o: e.style.opacity}; }; return {a: pick('a'), b: pick('b'), c: pick('c'), d: pick('d')}; })())"""


def check_render(folder: Path) -> None:
    if not xv.find_chrome():
        print("  (Chrome not installed: the page checks are skipped)")
        return
    # 🎄 Christmas: the red ribbon is on the frame at the middle, the new picture behind it and the old one ahead.
    xpage = folder / "xmas.html"
    xcomp = _comp({"b": "xmas"})
    xdur = next(s["fx_dur"] for s in xcomp["slides"] if s["id"] == "b")
    xpage.write_text(xv.page_html(xcomp, mode="render"), encoding="utf-8")
    ((xm, _), (xe, xp)) = asyncio.run(_frames(xpage, [3.0 + 0.5 * xdur, 3.0 + 0.999 * xdur], PROBE))
    XW, XH = xm.size
    row = [xm.getpixel((x, XH // 2)) for x in range(XW)]
    red = [x for x, c in enumerate(row) if c[0] > 170 and c[1] < 70 and c[2] < 90]
    assert red and 0.3 * XW < sum(red) / len(red) < 0.7 * XW, "the ribbon crosses the middle of the frame at the swap"
    assert not any(c[0] > 170 and c[1] < 70 and c[2] < 90 for c in (xe.getpixel((x, XH // 2)) for x in range(XW))), "gone at the end"
    assert xp["b"]["f"] == "" and xp["b"]["tf"] == "" and xp["a"]["o"] == "0", xp
    comp = _comp({"b": "lens", "c": "shutter", "d": "whip"})
    durs = {s["id"]: s["fx_dur"] for s in comp["slides"] if s.get("fx")}
    assert {s["id"]: s["fx"] for s in comp["slides"] if s.get("fx")} == {"b": "lens", "c": "shutter", "d": "whip"}
    page = folder / "edit_fx.html"
    page.write_text(xv.page_html(comp, mode="render"), encoding="utf-8")
    at = lambda sid, p: {"b": 3.0, "c": 6.0, "d": 9.0}[sid] + p * durs[sid]          # noqa: E731
    times = [at("b", 0.42), at("b", 0.58), at("b", 0.5), at("b", 0.999), at("c", 0.5), at("c", 0.2), at("d", 0.5), at("d", 0.999), 4.9]
    (l0, p0), (l1, p1), (lm, _), (lend, pend), (sh, _), (sh0, _), (wh, pw), (wend, pwend), (rest, prest) = \
        asyncio.run(_frames(page, times, PROBE))
    W, H = l0.size
    mid, corner = (W // 2, H // 2), (int(W * 0.06), int(H * 0.1))
    # Lens: the frame around the opening is the lens body (dark); the old picture, then the new one, is in the opening.
    assert _dark(l0.getpixel(corner)) and _dark(l1.getpixel(corner)), "the lens body covers the frame around the opening"
    assert not _dark(l0.getpixel(mid)) and not _dark(l1.getpixel(mid)), (l0.getpixel(mid), l1.getpixel(mid))
    assert l0.getpixel(mid) != l1.getpixel(mid), "the picture in the lens changed at the flip"
    assert "rotateY(" in p0["a"]["tf"] and p0["b"]["o"] == "0", p0                # the old picture turns; the new one waits
    assert "rotateY(" in p1["b"]["tf"] and p1["a"]["o"] == "0", p1
    assert _dark(lm.getpixel((int(W * 0.3), H // 2))), "edge-on, nothing of either picture shows beside the barrel"
    assert pend["b"]["tf"] == "" and pend["b"]["f"] == "", pend["b"]              # landed clean
    assert not _dark(lend.getpixel(corner))
    # Shutter: shut at the middle (the whole frame dark), open before it.
    assert all(_dark(sh.getpixel(q)) for q in (mid, corner, (W - 5, H - 5))), "the shutter is shut at the swap"
    assert not _dark(sh0.getpixel(mid))
    # Whip: both pictures are smeared inside their own filter; neither element is moved or scaled.
    assert "xv-whip-out" in pw["c"]["f"] and "xv-whip-inn" in pw["d"]["f"], pw
    assert pw["c"]["tf"] == "" and pw["d"]["tf"] == "", "a picture is never slid out of the frame"
    assert pwend["d"]["f"] == "" and pwend["c"]["o"] == "0", pwend
    assert prest["b"]["f"] == "" and prest["b"]["tf"] == "", "nothing is left on a slide at rest"
    assert rest.getpixel(corner) == rest.getpixel(corner) and not _dark(rest.getpixel(corner))


def _rms(x: list) -> float:
    return (sum(v * v for v in x) / max(1, len(x))) ** 0.5


def check_sounds(folder: Path) -> None:
    assert set(fxs.STYLE_SOUND) == set(xv.TRANSITION_STYLES), "a sound for every style"
    assert set(fxs.STYLE_SOUND.values()) <= set(fxs.KINDS) and set(fxs.KINDS) <= set(xv.SFX_KINDS)
    assert fxs.STYLE_SOUND["lens"] == "fx-lens" and fxs.STYLE_SOUND["shutter"] == "fx-shutter" and fxs.STYLE_SOUND["whip"] == "fx-whoosh"
    shapes = {}
    for kind, k in fxs.KINDS.items():
        x = xv.sfx_click(kind)
        assert abs(len(x) - int(xv.SFX_SR * k["dur"])) <= 1 or fxs.has_file(kind), kind
        if not fxs.has_file(kind):
            assert abs(max(abs(v) for v in x) - k["peak"]) < 1e-6 and _rms(x) > 0.01, (kind, _rms(x))
            assert abs(x[-1]) < 0.01, f"{kind} ends without a click"
            assert x == xv.sfx_click(kind), "the same every time"
        shapes[kind] = round(_rms(x[: len(x) // 4]) / (_rms(x) or 1), 3)
        w = wave.open(io.BytesIO(xv.sfx_wav_bytes(kind)))
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 48000)
    assert len(set(shapes.values())) == len(shapes), f"each sound has its own shape: {shapes}"
    # Off by default; on only by the video's own switch.
    assert fxs.page_map({}) is None and fxs.page_map({"fx_sfx": False}) is None and fxs.page_map({"fx_sfx": True}) == fxs.STYLE_SOUND
    # A file in the sfx folder replaces the made sound (48 kHz mono 16 bit); another format does not.
    saved_dir, saved_cache = xv.SFX_DIR, dict(xv._SFX_FILE_CACHE)
    try:
        xv.SFX_DIR = folder / "sfx"
        xv.SFX_DIR.mkdir()
        made = xv.sfx_click("fx-shutter")
        with wave.open(str(xv.SFX_DIR / "fx-shutter.wav"), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
            w.writeframes(b"".join(struct.pack("<h", 12000 if i % 40 < 20 else -12000) for i in range(4800)))
        got = xv.sfx_click("fx-shutter")
        assert len(got) == 4800 and got != made and abs(max(got) - fxs.KINDS["fx-shutter"]["file_peak"]) < 1e-6
        with wave.open(str(xv.SFX_DIR / "fx-lens.wav"), "wb") as w:        # 44.1 kHz: not used
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(44100)
            w.writeframes(b"\x00\x10" * 1000)
        assert len(xv.sfx_click("fx-lens")) == int(48000 * fxs.KINDS["fx-lens"]["dur"])
    finally:
        xv.SFX_DIR = saved_dir
        xv._SFX_FILE_CACHE.clear()
        xv._SFX_FILE_CACHE.update(saved_cache)
    # fetch: an approved list only, converted by ffmpeg, noted in the README; never a non-https link or an unknown kind.
    calls, dest = [], folder / "fetched"

    def run(cmd):
        calls.append(cmd)
        Path(cmd[-1]).write_bytes(b"RIFF")
    done = fxs.fetch([{"kind": "fx-whoosh", "url": "https://example.org/a/whoosh.ogg", "name": "whoosh.ogg", "source": "Test pack",
                       "licence": "Creative Commons Zero (CC0)"},
                      {"kind": "fx-nope", "url": "https://example.org/x.ogg"}, {"kind": "fx-lens", "url": "http://example.org/x.ogg"}],
                     dest=dest, opener=lambda url: b"OggS....", run=run, log=lambda *_: None)
    assert done == ["fx-whoosh"] and (dest / "fx-whoosh.wav").is_file() and len(calls) == 1
    assert "-ar" in calls[0] and "48000" in calls[0] and "pcm_s16le" in calls[0]
    note = (dest / "README.txt").read_text(encoding="utf-8")
    assert "fx-whoosh.wav" in note and "Creative Commons Zero" in note and "Test pack" in note
    src = "".join((APP / n).read_text(encoding="utf-8") for n in ("explainer_video.py", "web_gui.py"))
    assert "_fxsound.fetch(" not in src and "fxsound.fetch(" not in src, "the app never downloads sounds itself"


def check_page_and_mix(folder: Path) -> None:
    if not xv.find_chrome():
        return
    over = {"b": "lens", "c": "shutter", "d": "whip"}
    off = folder / "fx_off.html"
    off.write_text(xv.page_html(_comp(over), mode="render"), encoding="utf-8")
    assert not [e for e in xv.sfx_events(off) if fxs.is_fx(e["kind"])], "off: no transition sounds"
    on = folder / "fx_on.html"
    on.write_text(xv.page_html(_comp(over, fxs.page_map({"fx_sfx": True})), mode="render"), encoding="utf-8")
    ev = [e for e in xv.sfx_events(on) if fxs.is_fx(e["kind"])]
    assert [(e["t"], e["kind"]) for e in ev] == [(3.0, "fx-lens"), (6.0, "fx-shutter"), (9.0, "fx-whoosh")], ev
    track = folder / "sfx.wav"
    assert xv.sfx_track(ev, 0.0, 12.0, track) == 3
    x = xv._wav_samples(track)
    sr = xv.SFX_SR
    for t in (3.0, 6.0, 9.0):
        assert _rms(x[int((t + 0.02) * sr): int((t + 0.18) * sr)]) > 0.01, f"a sound at {t}"
    assert _rms(x[int(1.0 * sr): int(2.5 * sr)]) == 0 and _rms(x[int(7.0 * sr): int(8.5 * sr)]) == 0, "silence between"
    # In a render the track goes in with the click sounds' (also when click sounds are off).
    src = (APP / "explainer_video.py").read_text(encoding="utf-8")
    assert 'if project.data.get("sfx", True) or _fxsound.on(project.data):' in src
    assert "events = [e for e in events if _fxsound.is_fx(e.get(\"kind\"))]" in src


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="xv-editfx-") as tmp:
        folder = Path(tmp)
        for name, fn in (("registry", check_registry), ("render", lambda: check_render(folder)),
                         ("sounds", lambda: check_sounds(folder)), ("page and mix", lambda: check_page_and_mix(folder))):
            fn()
            print(f"  ok  {name}")
    print("PASS test_edit_transitions")


if __name__ == "__main__":
    main()
