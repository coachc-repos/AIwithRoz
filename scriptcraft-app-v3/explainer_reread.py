"""📜 A scene's script: read it, change some words, and have that part read again.

The creator, 2026-12-11: "add the feature of showing the script (check box) for the scene so i
can read the transcript for that scene AND let me change some of the words and allow me to
regenerate that audio and the video for that scene with that change."

A scene often holds only part of a sentence, and a voice cannot read half a sentence well. So
the whole sentence (or sentences) the scene's words sit in is read again, with the scene's new
words in place, and that reading takes the old one's place in the narration. The new reading has
its own length: everything after it moves by the difference. Slides, 3D scenes and their beats
are placed by spoken phrase, so they follow the new word times on their own; what is kept in
seconds (the presenter clips, a test clip's span) is moved here.

This module holds the parts with no network in them: which words a scene speaks, the text to
read, the new word list, the project's new state, and the copies that let ↶ Undo put the
narration back. web_gui.py makes the reading (ElevenLabs) and the new narration file.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Optional

SENT_END_RE = re.compile(r"[.!?…][\"'”’)\]*_]*$")
MAX_SCENE_CHARS = 1200          # of a scene's new words
MAX_READ_CHARS = 2500           # of the sentences read again (one ElevenLabs request)
KEEP_REVS = 6                   # narration copies kept for ↶ Undo (each holds the narration as FLAC)
FILES = ("narration.m4a", "words.json", "plan.json", "spoken.txt")   # + narration.wav, kept as FLAC
EDIT_LOG = 30                   # script changes remembered in project.json


class ScriptError(ValueError):
    """A plain message for the page."""


def _xv():
    import explainer_video
    return explainer_video


def _clean(text) -> str:
    """What the user typed, as one line of spoken words."""
    t = str(text or "").replace("—", ", ").replace("–", ", ")
    t = re.sub(r"\*\*|__|[<>\[\]{}]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text: str) -> list:
    return re.findall(r"[a-z0-9']+", (text or "").lower())


def scene_window(project, compiled: dict, sid: str) -> "tuple[float, float]":
    """The stretch of the narration (seconds, on the narration's own clock) a slide plays over."""
    import explainer_scenes3d as _s3d
    sl = next((m for m in compiled.get("slides") or [] if m.get("id") == sid), None)
    if sl is None:
        raise ScriptError(f"{sid} is not a scene of this version.")
    if sl.get("kind") in ("intro", "end", "video") or sl.get("insert") or sl.get("new_slide"):
        raise ScriptError("This scene plays a clip or its own words, not the narration. Change its words on its card.")
    if sl.get("voice") == "clip":
        raise ScriptError("This scene is timed to its clip's words, not the narration.")
    shift = _s3d._shift_of(sl, compiled)
    n0, n1 = float(sl["t0"]) - shift, float(sl["t1"]) - shift
    # A slide comes in a moment before its first word, so the window can catch the last word of the
    # scene before it: the scene's words start at the phrase it comes in on, and stop at the next one's.
    tl = project.timeline()

    def first_word(m, t):
        hit = tl.find(str(m.get("at") or ""), floor=max(0.0, t - 0.2), limit=t + 2.0) if m.get("at") else None
        return hit[0] if hit else t

    rows = [m for m in compiled.get("slides") or []
            if m.get("kind") not in ("intro", "end", "video") and not m.get("insert") and not m.get("new_slide")]
    k = next(i for i, m in enumerate(rows) if m.get("id") == sid)
    n0 = first_word(sl, n0)
    if k + 1 < len(rows):
        nxt = rows[k + 1]
        n1 = max(n0 + 0.05, first_word(nxt, float(nxt["t0"]) - _s3d._shift_of(nxt, compiled)))
    return n0, n1


def word_range(words: list, n0: float, n1: float) -> "tuple[int, int]":
    """The words that start in n0..n1: (first index, one past the last)."""
    idx = [k for k, w in enumerate(words) if n0 - 0.01 <= float(w["start"]) < n1]
    if not idx:
        raise ScriptError("No words are spoken in this scene.")
    return idx[0], idx[-1] + 1


def sentence_range(words: list, w0: int, w1: int) -> "tuple[int, int]":
    """The whole sentences that hold words w0..w1: (first index, one past the last)."""
    s0 = w0
    while s0 > 0 and not SENT_END_RE.search(words[s0 - 1].get("text") or ""):
        s0 -= 1
    s1 = w1
    while s1 < len(words) and not SENT_END_RE.search(words[s1 - 1].get("text") or ""):
        s1 += 1
    return s0, s1


def _join(words: list, a: int, b: int) -> str:
    return " ".join(str(w.get("text") or "") for w in words[a:b])


def scene_script(project, sid: str, compiled: Optional[dict] = None) -> dict:
    """What a scene says, for its card: its own words, the rest of its sentence before and after
    them (read again with it, shown grey), and where it is in the narration."""
    compiled = compiled or project.compile()
    words = json.loads(project.read("words.json") or "[]")
    if not words:
        raise ScriptError("This video's words are not timed yet.")
    n0, n1 = scene_window(project, compiled, sid)
    w0, w1 = word_range(words, n0, n1)
    s0, s1 = sentence_range(words, w0, w1)
    return {"slide": sid, "text": _join(words, w0, w1), "before": _join(words, s0, w0), "after": _join(words, w1, s1),
            "w0": w0, "w1": w1, "s0": s0, "s1": s1,
            "start": round(float(words[w0]["start"]), 2), "end": round(float(words[w1 - 1]["end"]), 2),
            "words": w1 - w0, "edits": len(project.data.get("script_edits") or []),
            "rev": int(project.data.get("narration_rev") or 0)}


def plan_reread(project, sid: str, new_text: str, compiled: Optional[dict] = None) -> dict:
    """What a change to a scene's words means: the sentences to read again (`read`), the text
    around them for the voice's tone, and the word indexes they replace."""
    new = _clean(new_text)
    if not new:
        raise ScriptError("Write the scene's words first. To take a scene out, hide or delete it.")
    if len(new) > MAX_SCENE_CHARS:
        raise ScriptError(f"That is {len(new):,} characters; a scene's words go up to {MAX_SCENE_CHARS:,}.")
    cur = scene_script(project, sid, compiled)
    if _tokens(new) == _tokens(cur["text"]) and new == _clean(cur["text"]):
        raise ScriptError("The words are the same as before. Change them first.")
    words = json.loads(project.read("words.json") or "[]")
    read = " ".join(x for x in (_clean(cur["before"]), new, _clean(cur["after"])) if x)
    if len(read) > MAX_READ_CHARS:
        raise ScriptError(f"The sentences around this scene are {len(read):,} characters, over the "
                          f"{MAX_READ_CHARS:,} one reading takes. Shorten the words.")
    prev0 = cur["s0"]
    for _ in range(2):                                   # two sentences each side, for the voice's tone
        if prev0 > 0:
            prev0, _x = sentence_range(words, prev0 - 1, prev0)
    nxt1 = cur["s1"]
    for _ in range(2):
        if nxt1 < len(words):
            _x, nxt1 = sentence_range(words, nxt1, nxt1 + 1)
    return {**cur, "new": new, "read": read, "old_read": _join(words, cur["s0"], cur["s1"]),
            "previous_text": _clean(_join(words, prev0, cur["s0"])), "next_text": _clean(_join(words, cur["s1"], nxt1))}


# ⏸ A pause before a scene (the creator, 2026-12-21: "can you add a pause before the last scene where we thank the
# viewer"). Silence is put into the narration right before the scene's first word; everything after it moves by
# that much, as after a new reading, and the scene before it holds through the pause. No paid request. ↶ Undo
# takes the pause out again.
PAUSE_MIN, PAUSE_MAX = 0.2, 5.0


def plan_pause(project, sid: str, seconds, compiled: Optional[dict] = None) -> dict:
    """Where the silence goes and how long it is, as a plan apply() takes (no word is replaced)."""
    try:
        secs = round(float(seconds), 2)
    except (TypeError, ValueError):
        raise ScriptError("Give the pause's length in seconds.")
    if not (PAUSE_MIN <= secs <= PAUSE_MAX):
        raise ScriptError(f"A pause is {PAUSE_MIN:g} to {PAUSE_MAX:g} seconds long.")
    cur = scene_script(project, sid, compiled)
    words = json.loads(project.read("words.json") or "[]")
    w0 = cur["w0"]
    first = float(words[w0]["start"])
    before = float(words[w0 - 1]["end"]) if w0 > 0 else 0.0
    at = round(min(first, max(0.0, (before + first) / 2 if w0 > 0 else first - 0.05)), 3)      # in the gap between the words
    return {"slide": sid, "s0": w0, "s1": w0, "old_read": "", "read": "", "text": cur["text"], "new": cur["text"],
            "at": at, "seconds": secs, "pause": True}


# ⏸ The pause after a scene, set to a length (the creator, 2026-12-23: "there seems to be a pause after slide 102
# which is a pause we added before we added new slides - can we just have an option where we can add a pause after
# any scene we want to take it away?"). The pause after a scene is the silence in the narration between its last
# word and the next scene's first word; scenes added between the two play after it. A longer pause puts silence in;
# a shorter one cuts silence out, and only where the sound really is silent, so no word's tail is clipped. No paid
# request. ↶ Undo puts the old pause back.
PAUSE_SHORTEST = 0.15           # what "none" leaves between two words
PAUSE_KEEP = 0.06               # silence left beside each word when a pause is cut
PAUSE_QUIET_DB = -45.0


def _narration_rows(compiled: dict) -> list:
    return [m for m in compiled.get("slides") or []
            if m.get("kind") not in ("intro", "end", "video", "endcard") and not m.get("insert") and not m.get("new_slide")
            and m.get("voice") != "clip"]


def pauses_after(compiled: dict, words: list) -> dict:
    """{scene id: seconds of silence between its last word and the next scene's first word}, for every scene of the
    narration that has a next one and whose word times are known."""
    from bisect import bisect_left
    rows = _narration_rows(compiled)
    pts = []
    for w in words or []:
        try:
            pts.append((float(w["start"]), float(w["end"])))
        except (KeyError, TypeError, ValueError):
            continue
    pts.sort()
    starts = [a for a, _ in pts]
    out = {}
    for k in range(len(rows) - 1):
        a, b = rows[k].get("w0"), rows[k + 1].get("w0")
        if a is None or b is None:
            continue
        i = bisect_left(starts, float(b) - 0.01)
        if i <= 0 or i >= len(pts) or pts[i - 1][0] < float(a) - 0.01:
            continue
        out[str(rows[k]["id"])] = round(max(0.0, pts[i][0] - pts[i - 1][1]), 2)
    return out


EDGE_FADE = 0.012           # seconds: each side of a cut in the narration fades, so no cut clicks


def quiet_span(narration: Path, a: float, b: float, db: float = PAUSE_QUIET_DB) -> "tuple[float, float]":
    """The longest stretch of real silence in a..b of the narration (seconds on its clock); (a, a) when none."""
    if b - a < 0.02:
        return a, a
    got = subprocess.run(["ffmpeg", "-nostats", "-hide_banner", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-i", str(narration),
                          "-af", f"silencedetect=n={db:g}dB:d=0.02", "-f", "null", "-"],
                         capture_output=True, text=True, timeout=300).stderr
    best, start = (a, a), None
    for line in got.splitlines():
        m = re.search(r"silence_start:\s*(-?[0-9.]+)", line)
        if m:
            start = max(0.0, float(m.group(1)))
            continue
        m = re.search(r"silence_end:\s*(-?[0-9.]+)", line)
        if m and start is not None:
            end = min(b - a, float(m.group(1)))
            if end - start > best[1] - best[0]:
                best = (a + start, a + end)
            start = None
    if start is not None and (b - a) - start > best[1] - best[0]:      # (silent to the end of the stretch)
        best = (a + start, b)
    return round(best[0], 3), round(best[1], 3)


def plan_pause_after(project, sid: str, seconds, compiled: Optional[dict] = None) -> dict:
    """What setting the pause after scene `sid` to `seconds` means, as a plan apply() takes: {"at", "seconds" (silence
    to put in at `at`), or "cut" (a, b: the silence to take out), "now" / "to" (the pause before and after)}. A
    length under PAUSE_SHORTEST means the shortest pause."""
    try:
        want = round(float(seconds), 2)
    except (TypeError, ValueError):
        raise ScriptError("Give the pause's length in seconds.")
    if want < 0 or want > PAUSE_MAX:
        raise ScriptError(f"A pause is up to {PAUSE_MAX:g} seconds long.")
    want = max(PAUSE_SHORTEST, want)
    compiled = compiled or project.compile()
    rows = _narration_rows(compiled)
    k = next((i for i, m in enumerate(rows) if str(m.get("id")) == str(sid)), None)
    if k is None:
        raise ScriptError("This scene plays a clip or its own words, not the narration. Set its pause on its card.")
    if k + 1 >= len(rows):
        raise ScriptError("This is the last scene of the narration: no scene's words come after it.")
    nxt = scene_script(project, str(rows[k + 1]["id"]), compiled)
    words = json.loads(project.read("words.json") or "[]")
    w0 = nxt["w0"]
    if w0 <= 0:
        raise ScriptError("No words are spoken before the next scene.")
    before, first = float(words[w0 - 1]["end"]), float(words[w0]["start"])
    now = round(max(0.0, first - before), 2)
    mine = scene_script(project, str(sid), compiled)["text"]       # (unchanged: apply() keeps the scene's opening phrase)
    base = {"slide": str(sid), "s0": w0, "s1": w0, "old_read": "", "read": "", "text": mine, "new": mine,
            "pause": True, "now": now, "to": want}
    if abs(want - now) < 0.05:
        raise ScriptError(f"The pause after this scene is {now:g} s already.")
    if want > now:
        # In the real silence, not at the middle of the words' times (user, 2026-12-23: "there is a click at the end
        # of the scene": the times of words read again are a little off, and the cut fell 30 ms into the next sound).
        qa, qb = quiet_span(project.dir / "narration.wav", max(0.0, before - 0.12), first + 0.08)
        at = round((qa + qb) / 2 if qb - qa >= 0.04 else min(first, max(0.0, (before + first) / 2)), 3)
        return {**base, "at": at, "seconds": round(want - now, 3)}
    qa, qb = quiet_span(project.dir / "narration.wav", before, first)
    room = max(0.0, (qb - qa) - 2 * PAUSE_KEEP)
    take = round(min(now - want, room), 3)
    if take < 0.05:
        raise ScriptError("There is no silence to take out after this scene: the voice goes straight on.")
    mid = (qa + qb) / 2
    return {**base, "at": round(mid - take / 2, 3), "cut": [round(mid - take / 2, 3), round(mid + take / 2, 3)],
            "seconds": 0.0, "to": round(now - take, 2)}


def cut_silence(narration: Path, a: float, b: float, out_wav: Path) -> None:
    """The narration without a..b (silence), the two ends joined (48 kHz stereo, as the narration is kept)."""
    fo = f"afade=t=out:st={max(0.0, a - EDGE_FADE):.4f}:d={EDGE_FADE:.4f},"        # (soft edges: a cut never clicks)
    graph = (f"[0:a]atrim=end={a:.4f},{fo}asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo[a];"
             f"[0:a]atrim=start={b:.4f},asetpts=PTS-STARTPTS,afade=t=in:d={EDGE_FADE:.4f},aresample=48000,aformat=channel_layouts=stereo[c];"
             f"[a][c]concat=n=2:v=0:a=1[out]")
    subprocess.run(["ffmpeg", "-y", "-nostats", "-hide_banner", "-loglevel", "error", "-i", str(narration),
                    "-filter_complex", graph, "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
                   check=True, capture_output=True, timeout=900)


def insert_silence(narration: Path, at: float, seconds: float, out_wav: Path) -> None:
    """The narration with `seconds` of silence put in at `at` (48 kHz stereo, as the narration is kept)."""
    fo = f"afade=t=out:st={max(0.0, at - EDGE_FADE):.4f}:d={EDGE_FADE:.4f},"
    graph = (f"[0:a]atrim=end={at:.4f},{fo}asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo[a];"
             f"[0:a]atrim=start={at:.4f},asetpts=PTS-STARTPTS,afade=t=in:d={EDGE_FADE:.4f},aresample=48000,aformat=channel_layouts=stereo[c];"
             f"anullsrc=r=48000:cl=stereo,atrim=duration={seconds:.3f}[b];[a][b][c]concat=n=3:v=0:a=1[out]")
    subprocess.run(["ffmpeg", "-y", "-nostats", "-hide_banner", "-loglevel", "error", "-i", str(narration),
                    "-filter_complex", graph, "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
                   check=True, capture_output=True, timeout=900)


def spread_words(text: str, t0: float, t1: float) -> list:
    """Word times when the reading could not be timed: spread over t0..t1 by each word's length."""
    parts = text.split()
    total = sum(len(p) + 1 for p in parts) or 1
    out, pos = [], 0
    span = max(0.05, t1 - t0)
    for p in parts:
        a = t0 + span * pos / total
        pos += len(p) + 1
        out.append({"text": p, "start": round(a, 3), "end": round(t0 + span * (pos - 0.6) / total, 3)})
    return out


def take_words(text: str, timed: Optional[list], offset: float, length: float) -> list:
    """The new reading's words on the narration's clock. `timed` are its words from the forced
    alignment (seconds from the reading's start); when they are missing or do not match the text,
    the words are spread over the reading."""
    if timed and len(timed) >= max(1, len(text.split()) // 2):
        out, last = [], offset
        for t in timed:
            word = str(t.get("text") or "").strip()
            if not word:
                continue
            a = min(offset + length, max(last, offset + float(t.get("start") or 0)))
            b = min(offset + length + 0.05, max(a + 0.02, offset + float(t.get("end") or 0)))
            out.append({"text": word, "start": round(a, 3), "end": round(b, 3)})
            last = a
        if out:
            return out
    return spread_words(text, offset + 0.02, offset + max(0.1, length - 0.02))


def new_word_list(words: list, s0: int, s1: int, fresh: list, b: float, delta: float) -> list:
    """The narration's words after the reading took the place of words s0..s1: those before as
    they were, the reading's own, and those after moved by `delta`."""
    after = []
    for w in words[s1:]:
        after.append({**w, "start": round(float(w["start"]) + delta, 3), "end": round(float(w["end"]) + delta, 3)})
    out = [dict(w) for w in words[:s0]] + fresh + after
    for k in range(1, len(out)):                         # (never out of order)
        if out[k]["start"] < out[k - 1]["start"]:
            out[k]["start"] = out[k - 1]["start"]
            out[k]["end"] = max(out[k]["end"], out[k]["start"] + 0.02)
    return out


def shift_host(host: Optional[dict], a: float, b: float, delta: float) -> "tuple[Optional[dict], list]":
    """The presenter clips after a change at a..b of the narration: one that starts after it moves
    by `delta`; one that plays over it now speaks other words. Returns (host, the clips that are off)."""
    if not host or not host.get("parts"):
        return host, []
    off, parts = [], []
    for k, part in enumerate(sorted(host["parts"], key=lambda x: float(x.get("offset") or 0)), 1):
        t0 = float(part.get("offset") or 0)
        t1 = t0 + float(part.get("seconds") or 0)
        q = dict(part)
        if t0 >= b - 0.05:
            q["offset"] = round(t0 + delta, 3)
        elif t1 > a + 0.05:
            off.append({"n": k, "name": Path(str(part.get("orig") or part.get("file") or "")).name,
                        "start": round(t0, 2), "end": round(t1, 2)})
        parts.append(q)
    return {**host, "parts": parts}, off


def opening_words(text: str, like: str = "", least: int = 3, most: int = 6) -> str:
    """The first words of a scene's new text, as many as its old anchor phrase had."""
    n = max(least, min(most, len((like or "").split()) or 4))
    return " ".join(text.split()[:n])


_OPEN_TAG_RE = re.compile(r"<section\b[^>]*>")


def retag_section(raw: str, phrase: str) -> str:
    """A slide's markup with its data-at (the words it comes in on) set to `phrase`."""
    m = _OPEN_TAG_RE.search(raw or "")
    if not m:
        return raw
    tag = m.group(0)
    safe = phrase.replace('"', "'").replace("<", "").replace(">", "")
    if re.search(r'\bdata-at="[^"]*"', tag):
        new = re.sub(r'\bdata-at="[^"]*"', f'data-at="{safe}"', tag, count=1)
    else:
        new = tag[:-1] + f' data-at="{safe}">'
    return raw[:m.start()] + new + raw[m.end():]


# ---- copies of the narration, so ↶ Undo and ↷ Redo move it too ------------------------------

def _rev_dir(project, rev: int) -> Path:
    return project.dir / "narration_edits" / f"r{int(rev):03d}"


def _flac(src: Path, dst: Path) -> None:
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-c:a", "flac", str(dst)],
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-300:]}")


def _unflac(src: Path, dst: Path) -> None:
    tmp = dst.with_name(dst.name + ".part.wav")
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-ar", "48000", "-ac", "2",
                        "-c:a", "pcm_s16le", str(tmp)], capture_output=True, text=True, timeout=900)
    if r.returncode != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-300:]}")
    tmp.replace(dst)


def keep_copy(project, rev: int) -> None:
    """Keep the narration as it is now (its sound, word times, plan and text) as copy `rev`."""
    d = _rev_dir(project, rev)
    if (d / "meta.json").is_file():
        return
    d.mkdir(parents=True, exist_ok=True)
    wav = project.dir / "narration.wav"
    if wav.is_file():
        _flac(wav, d / "narration.flac")
    for name in FILES:
        src = project.dir / name
        if src.is_file():
            shutil.copy2(src, d / name)
    (d / "meta.json").write_text(json.dumps({
        "rev": rev, "audio_seconds": project.data.get("audio_seconds"), "timing": project.data.get("timing"),
        "loudness": project.data.get("loudness"), "kept": time.time()}), encoding="utf-8")


def files_rev(project) -> int:
    """Which copy the narration files on disk are."""
    try:
        return int((project.dir / "narration_edits" / "current").read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0


def _set_files_rev(project, rev: int) -> None:
    d = project.dir / "narration_edits"
    d.mkdir(parents=True, exist_ok=True)
    (d / "current").write_text(str(int(rev)), encoding="utf-8")


def prune(project, keep: int = KEEP_REVS) -> None:
    root = project.dir / "narration_edits"
    cur = int(project.data.get("narration_rev") or 0)
    revs = sorted(int(p.name[1:]) for p in root.glob("r[0-9][0-9][0-9]") if p.is_dir())
    for r in revs[:-keep] if len(revs) > keep else []:
        if r != cur and r != 0:                          # (the first narration is always kept)
            shutil.rmtree(_rev_dir(project, r), ignore_errors=True)


def sync_files(project) -> bool:
    """After ↶ Undo or ↷ Redo changed which narration the project means (narration_rev): put that
    copy's files back. True when files changed."""
    want = int(project.data.get("narration_rev") or 0)
    root = project.dir / "narration_edits"
    if not root.is_dir() or files_rev(project) == want:
        return False
    d = _rev_dir(project, want)
    if not (d / "meta.json").is_file():
        raise RuntimeError(f"The narration from before that script change is no longer kept (copy {want}).")
    if (d / "narration.flac").is_file():
        _unflac(d / "narration.flac", project.dir / "narration.wav")
    for name in FILES:
        if (d / name).is_file():
            shutil.copy2(d / name, project.dir / name)
    meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
    for k in ("audio_seconds", "timing", "loudness"):
        if meta.get(k) is not None:
            project.data[k] = meta[k]
    _set_files_rev(project, want)
    project._compiled = None
    try:
        refresh_proxy(project)                      # (the presenter's preview copy follows the narration)
    except Exception:  # noqa: BLE001
        pass
    return True


# ---- the change itself ----------------------------------------------------------------------

def apply(project, plan: dict, *, new_wav: Path, new_m4a: Path, fresh: list, cuts: dict, seconds: float) -> dict:
    """Put a new reading in the project. `plan` is plan_reread()'s; `new_wav` / `new_m4a` the whole
    narration with the reading in place; `fresh` the reading's words on the narration's clock;
    `cuts` where the old reading was cut out (a, b); `seconds` the new narration's length.
    Returns what changed: {delta, clips_off, version, at}."""
    xv = _xv()
    sid = plan["slide"]
    with project.lock:
        try:
            pin_subscribe(project, project.compile())
        except Exception:  # noqa: BLE001
            pass
        words = json.loads(project.read("words.json") or "[]")
        old_seconds = float(project.data.get("audio_seconds") or 0)
        delta = round(seconds - old_seconds, 3)
        rev = int(project.data.get("narration_rev") or 0)
        keep_copy(project, rev)                          # the narration from before, for ↶ Undo
        _set_files_rev(project, rev)
        for later in (project.dir / "narration_edits").glob("r[0-9][0-9][0-9]"):
            if int(later.name[1:]) > rev:                # (copies of changes that were undone: gone for good)
                shutil.rmtree(later, ignore_errors=True)

        new_words = new_word_list(words, plan["s0"], plan["s1"], fresh, float(cuts["b"]), delta)
        Path(new_wav).replace(project.dir / "narration.wav")
        Path(new_m4a).replace(project.dir / "narration.m4a")
        project.write("words.json", json.dumps(new_words))
        spoken = project.read("spoken.txt")
        if spoken and plan["old_read"] in spoken:
            project.write("spoken.txt", spoken.replace(plan["old_read"], plan["read"], 1))

        # The slide comes in on its first words: they may be new.
        old_at = ""
        sections = xv.split_sections(project.composition())
        for s in sections:
            if s["id"] == sid:
                old_at = str((s.get("attrs") or {}).get("data-at") or "")
        at = old_at
        if old_at and not _phrase_in(old_at, plan["new"]):
            at = opening_words(plan["new"], old_at)
            import hashlib
            src_of = lambda raw: hashlib.sha1(raw.strip().encode("utf-8")).hexdigest()[:16]      # noqa: E731
            was_src = next((src_of(s["raw"]) for s in sections if s["id"] == sid), "")
            sections = [{**s, "raw": retag_section(s["raw"], at)} if s["id"] == sid else s for s in sections]
            # Its 3D scene is still this section's scene (explainer_scenes3d.scene_sources): it is changed
            # by the remake, not thrown away as out of date.
            rec3d = (project.data.get("scenes3d") or {}).get(sid)
            if isinstance(rec3d, dict) and rec3d.get("src") == was_src:
                rec3d["src"] = next(src_of(s["raw"]) for s in sections if s["id"] == sid)
            pl = project.plan()
            for entry in pl.get("slides") or []:
                if entry.get("id") == sid:
                    entry["at"] = at
            project.write("plan.json", json.dumps(pl, indent=1, ensure_ascii=False))
            pick = (project.data.get("host_picks") or {}).get(sid)
            if isinstance(pick, dict) and pick.get("at"):
                pick["at"] = at

        host, off = shift_host(project.data.get("host"), float(cuts["a"]), float(cuts["b"]), delta)
        host = shift_sections(host, float(cuts["b"]), delta)
        if host is not None:
            project.data["host"] = host
        if project.data.get("span"):
            a0, b0 = (float(x) for x in project.data["span"])
            project.data["span"] = [round(a0 + (delta if a0 >= cuts["b"] else 0), 3),
                                    round(b0 + (delta if b0 >= cuts["a"] else 0), 3)]
        timing = dict(project.data.get("timing") or {})
        timing.update(words=len(new_words), edits=int(timing.get("edits") or 0) + 1)
        project.data.update(audio_seconds=round(seconds, 3), timing=timing, narration_rev=rev + 1)
        log = list(project.data.get("script_edits") or [])
        log.append({"slide": sid, "was": plan["text"][:600], "now": plan["new"][:600], "at": round(float(cuts["a"]), 2),
                    "delta": delta, "rev": rev + 1, "when": time.time()})
        project.data["script_edits"] = log[-EDIT_LOG:]
        # The scene's picture still shows the old words until it is made again.
        todo = [x for x in project.data.get("script_rebuild") or [] if x != sid] + [sid]
        project.data["script_rebuild"] = todo[-40:]
        project._compiled = None
        note = f"Script of {sid}: “{plan['text'][:60]}” → “{plan['new'][:60]}”"
        n = project.add_version(sections, "script", note)        # (saves; one ↶ Undo step)
        keep_copy(project, rev + 1)                      # the narration from now on, for ↷ Redo
        _set_files_rev(project, rev + 1)
        prune(project)
    return {"delta": delta, "clips_off": off, "version": n, "at": at, "seconds": round(seconds, 3)}


# ---- nothing else may move (user, 2026-12-11: "we need to make sure the presentation clips nor any other
# scenes are not impacted from me adding / editing script and generating a new slide / scene from it") --------

def scene_times(compiled: dict) -> list:
    """[(id, start on the video's clock, start on the narration's clock)] of every scene, in playing order."""
    import explainer_scenes3d as _s3d
    out = []
    for m in (compiled or {}).get("slides") or []:
        try:
            t0 = float(m["t0"])
            out.append((str(m.get("id")), t0, t0 - _s3d._shift_of(m, compiled)))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def untouched_problems(before: dict, after: dict, a: float, b: float, delta: float, tol: float = 0.12) -> list:
    """What a script change did to the rest of the video, in words; [] when it did only what it may:
    every scene is still there in the same order, a scene before the changed sentence starts when it did,
    a scene after it starts later (or earlier) by exactly the change in length, and the presenter has the
    same number of stretches. Scenes inside the changed sentence (narration a..b) may move within it."""
    was, now = scene_times(before), scene_times(after)
    problems = []
    if [x[0] for x in was] != [x[0] for x in now]:
        gone = [i for i in (x[0] for x in was) if i not in {y[0] for y in now}]
        new = [i for i in (y[0] for y in now) if i not in {x[0] for x in was}]
        problems.append("the scenes are not the same or not in the same order"
                        + (f" (gone: {', '.join(gone[:5])})" if gone else "") + (f" (new: {', '.join(new[:5])})" if new else ""))
        return problems
    for (sid, w0, n0), (_sid, w1, _n1) in zip(was, now):
        if a - 0.6 <= n0 <= b + 0.6:
            continue                                # (inside the sentence that was read again)
        want = w0 if n0 < a else w0 + delta
        if abs(w1 - want) > tol:
            problems.append(f"{sid} would start {w1 - want:+.2f} s away from where it belongs")
    wins = lambda c: [w for w in (c or {}).get("host_windows") or [] if not w.get("insert")]      # noqa: E731
    if len(wins(before)) != len(wins(after)):
        problems.append(f"the presenter would have {len(wins(after))} stretches, not {len(wins(before))}")
    return problems[:8]


def pin_subscribe(project, compiled: dict) -> None:
    """The subscribe slide sits a quarter of the way in: a narration that got longer would let it jump to
    another scene, and every scene between would move. It stays after the scene it is after now."""
    xv = _xv()
    try:
        rec = xv.subscribe_record(project.data)
        if rec is None or not rec.get("auto", True) or xv.subscribe_is_off(project.data):
            return
        anchor = xv.subscribe_after(project, compiled.get("slides") or [])
        if not anchor:
            return
        for v in project.data.get("inserts") or []:
            if isinstance(v, dict) and v.get("id") == rec.get("id"):
                v["after"], v["auto"] = anchor, False
    except Exception:  # noqa: BLE001 - the guard below still catches a scene that moved
        pass


def shift_sections(host: Optional[dict], b: float, delta: float) -> Optional[dict]:
    """The presenter sections the user placed (seconds on the narration): one after the change moves with it."""
    if not host or not host.get("sections"):
        return host
    out = []
    for x in host["sections"]:
        try:
            t0, t1 = float(x["t0"]), float(x["t1"])
        except (KeyError, TypeError, ValueError):
            out.append(x)
            continue
        out.append({**x, "t0": round(t0 + (delta if t0 >= b - 0.05 else 0), 3), "t1": round(t1 + (delta if t1 >= b - 0.05 else 0), 3)})
    return {**host, "sections": out}


def refresh_proxy(project, status=None) -> bool:
    """The presenter's small preview copy lies on the narration's timeline: after the narration changed length
    (a script change, or an undo of one) it is made again, or the preview shows her at the old times (found
    2026-12-11: "the presentation clips ... flash on but don't play"). Renders use the clips themselves."""
    host = project.data.get("host")
    if not isinstance(host, dict) or not host.get("parts") or not host.get("proxy"):
        return False
    xv = _xv()
    try:
        xv._host_preview(project, host, status or (lambda *a, **k: None))
    except Exception:  # noqa: BLE001 - the preview copy stays as it was; the render is not touched by it
        return False
    with project.lock:
        host["created"] = time.time()               # (the page loads the new copy)
        project.data["host"] = host
        project.data["host_proxy_rev"] = int(project.data.get("narration_rev") or 0)
    project.save()
    return True


def proxy_stale(project) -> bool:
    host = project.data.get("host")
    return bool(isinstance(host, dict) and host.get("parts") and host.get("proxy")
                and int(project.data.get("host_proxy_rev") or 0) != int(project.data.get("narration_rev") or 0))


def _phrase_in(phrase: str, text: str) -> bool:
    p, t = _tokens(phrase), _tokens(text)
    return bool(p) and any(t[i:i + len(p)] == p for i in range(len(t) - len(p) + 1))


def rebuilt(project, ids: list) -> None:
    """These scenes' pictures were made again from the new words."""
    left = [x for x in project.data.get("script_rebuild") or [] if x not in set(ids)]
    if left != (project.data.get("script_rebuild") or []):
        project.data["script_rebuild"] = left
        project.save()


def rebuild_notes(plan_or_edit: dict) -> str:
    """The notes Claude gets to make a scene again after its words changed."""
    was = plan_or_edit.get("text") or plan_or_edit.get("was") or ""
    now = plan_or_edit.get("new") or plan_or_edit.get("now") or ""
    return ("The narration of this scene was changed and read again. It said: \"" + was + "\". It now says: \""
            + now + "\". Make the scene match the new words: change what it shows and the words on screen where "
            "the meaning changed, take every timing phrase (data-at, at) from the new words exactly, and keep "
            "everything that still fits (the layout, the look, the things that are still spoken of).")


def state(project) -> dict:
    """For the page."""
    edits = project.data.get("script_edits") or []
    todo = list(project.data.get("script_rebuild") or [])
    notes = {}
    for e in edits:                                      # (the last change of each scene still to be made again)
        if e.get("slide") in todo:
            notes[e["slide"]] = rebuild_notes(e)
    return {"edits": len(edits), "rebuild": todo, "notes": notes, "note": project.data.get("narration_note") or "",
            "rev": int(project.data.get("narration_rev") or 0),
            "last": ({k: edits[-1].get(k) for k in ("slide", "was", "now", "delta")} if edits else None)}
