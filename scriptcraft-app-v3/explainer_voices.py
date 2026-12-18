"""🗣️ Character voices for a cartoon video.

The user, 2026-12-18: "I want to be able to use other voices from eleven labs to have the characters talk in
those voices where it makes sense for the script e.g. mom asking about AI".

The narration is one reading in one voice, and every picture of the video is timed to its words. So a
character's line is not read again: the stretch of the narration that holds the line is cut out, changed into
the character's voice by the ElevenLabs Voice Changer (the same words, the same timing, the same melody) and
laid back in at the same place and the same length. No word moves, so no scene, clip or presenter moves.

  1. cast voices   project.data["toon_voices"] = {cast name (lower case): {"voice_id", "name"}}
  2. the lines     one Claude call reads the narration's sentences and says which ones a cast member with a
                   voice says aloud (find_lines); the user sees the list and can take lines out
  3. the change    apply(): one Voice Changer request a line; the narration before is kept as a copy, so
                   ↶ Undo puts it back (the same copies a script change keeps, explainer_reread)

The ElevenLabs request itself is web_gui's (`changer`), so this file needs no key.
"""
from __future__ import annotations

import array
import json
import os
import re
import shutil
import subprocess
import time
import wave
from pathlib import Path
from typing import Callable, Optional

LINES_MODEL = os.environ.get("TOON_LINES_MODEL", "claude-opus-5-5")
PAD_BEFORE, PAD_AFTER = 0.07, 0.12      # of quiet kept around a line, where the gap to the next word allows
FADE = 0.025                            # seconds the old and the new voice cross at each end of a line
MAX_LINES = 60
MAX_LINE_SECONDS = 30.0
SENT_END_RE = re.compile(r"[.!?…][\"'”’)\]]*$")


class VoiceError(RuntimeError):
    pass


def _reread():
    import explainer_reread
    return explainer_reread


def voices_of(project) -> dict:
    out = {}
    for k, v in (project.data.get("toon_voices") or {}).items():
        if isinstance(v, dict) and re.fullmatch(r"[A-Za-z0-9_-]{6,64}", str(v.get("voice_id") or "")):
            out[str(k).strip().lower()] = {"voice_id": str(v["voice_id"]), "name": str(v.get("name") or "")[:80]}
    return out


def set_voices(project, voices: dict) -> None:
    """{cast name: {"voice_id", "name"}}; an empty voice_id takes the voice off that person."""
    with project.lock:
        cur = dict(project.data.get("toon_voices") or {})
        for name, v in (voices or {}).items():
            key = str(name).strip().lower()
            vid = str((v or {}).get("voice_id") or "").strip()
            if not key:
                continue
            if re.fullmatch(r"[A-Za-z0-9_-]{6,64}", vid):
                cur[key] = {"voice_id": vid, "name": str((v or {}).get("name") or "")[:80]}
            else:
                cur.pop(key, None)
        project.data["toon_voices"] = cur
    project.save()


def sentences(words: list) -> list:
    """[{n, w0, w1, text, t0, t1}]: the narration's sentences with their word ranges."""
    out, start = [], 0
    for i, w in enumerate(words):
        if SENT_END_RE.search(str(w.get("text") or "")) or i == len(words) - 1:
            out.append({"n": len(out) + 1, "w0": start, "w1": i,
                        "text": " ".join(str(x.get("text") or "") for x in words[start:i + 1]),
                        "t0": float(words[start].get("start") or 0), "t1": float(w.get("end") or 0)})
            start = i + 1
    return out


def _norm(text: str) -> list:
    return re.findall(r"[a-z0-9']+", (text or "").lower().replace("’", "'"))


def find_lines(client, words: list, cast: list, voices: dict) -> list:
    """The sentences a cast member with a voice says aloud: [{who, w0, w1, text, t0, t1}]. One Claude call."""
    who = [c for c in cast if str(c.get("name") or "").strip().lower() in voices]
    if not who:
        raise VoiceError("Give at least one person a voice first.")
    sents = sentences(words)
    rows = "\n".join(f'{s["n"]}. {s["text"]}' for s in sents)
    people = "\n".join(f'- {c["name"]}' + (f' ({c.get("look")})' if c.get("look") else "") for c in who)
    msg = client.messages.create(
        model=LINES_MODEL, max_tokens=4000,
        system=("A narrator tells a story in one voice. Some sentences are the words another person in the story says "
                "aloud: a question they ask, an answer they give, a remark, a thought they speak. Those lines will be "
                "played in that person's own voice. From the numbered narration, list ONLY the lines spoken aloud by "
                "one of THE PEOPLE below, where a listener would at once know that person is talking (the narration "
                "says they ask or say it, or it is clearly their side of a talk). Everything the narrator tells, "
                "explains or says themselves stays the narrator's, also when the narrator talks ABOUT that person or "
                "says what they will do. Words a person types or reads on a screen are not spoken. When in doubt, "
                "leave the line out. Reply with JSON only: a list of {\"n\": sentence number, \"who\": the person's "
                "name exactly as given, \"words\": the exact words of the line when it is only a part of the "
                "sentence, else \"\"}."),
        messages=[{"role": "user", "content": "THE PEOPLE\n" + people + "\n\nTHE NARRATION\n" + rows}])
    text = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\[[\s\S]*\]", text)
    try:
        picks = json.loads(m.group(0)) if m else []
    except ValueError:
        picks = []
    by_n = {s["n"]: s for s in sents}
    names = {str(c["name"]).strip().lower(): c["name"] for c in who}
    out, taken = [], set()
    for p in picks if isinstance(picks, list) else []:
        try:
            s = by_n.get(int((p or {}).get("n")))
        except (TypeError, ValueError):
            s = None
        name = names.get(str((p or {}).get("who") or "").strip().lower())
        if not s or not name:
            continue
        w0, w1 = s["w0"], s["w1"]
        part = _norm(str((p or {}).get("words") or ""))
        if part:                                    # a part of the sentence: where its words are
            toks = [(_norm(str(words[i].get("text") or "")) or [""])[0] for i in range(s["w0"], s["w1"] + 1)]
            for a in range(len(toks) - len(part) + 1):
                if toks[a:a + len(part)] == part:
                    w0, w1 = s["w0"] + a, s["w0"] + a + len(part) - 1
                    break
        if any(i in taken for i in range(w0, w1 + 1)):
            continue
        t0, t1 = float(words[w0].get("start") or 0), float(words[w1].get("end") or 0)
        if not 0.25 < t1 - t0 <= MAX_LINE_SECONDS:
            continue
        taken.update(range(w0, w1 + 1))
        out.append({"who": name, "w0": w0, "w1": w1, "t0": round(t0, 3), "t1": round(t1, 3),
                    "text": " ".join(str(x.get("text") or "") for x in words[w0:w1 + 1])})
    return sorted(out, key=lambda r: r["w0"])[:MAX_LINES]


def state(project) -> dict:
    voices = voices_of(project)
    lines = [l for l in (project.data.get("toon_lines") or []) if isinstance(l, dict)]
    secs = sum(float(l["t1"]) - float(l["t0"]) for l in lines if not l.get("voice_id"))
    return {"voices": voices, "lines": lines, "found": project.data.get("toon_lines") is not None,
            "ideas": [i for i in (project.data.get("toon_line_ideas") or []) if isinstance(i, dict)],
            "todo": sum(1 for l in lines if not l.get("voice_id")), "seconds": round(secs, 1)}


def save_lines(project, lines: list) -> None:
    with project.lock:
        project.data["toon_lines"] = lines
    project.save()


# ---- the sound ---------------------------------------------------------------------------------

def _run(cmd: list) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise VoiceError(f"ffmpeg: {r.stderr.strip()[-300:]}")


def _window(words: list, w0: int, w1: int, total: float) -> "tuple[float, float]":
    """The stretch of sound that holds words w0..w1: a little quiet around them, never into a neighbour word."""
    a, b = float(words[w0].get("start") or 0), float(words[w1].get("end") or 0)
    lo = float(words[w0 - 1].get("end") or 0) if w0 > 0 else 0.0
    hi = float(words[w1 + 1].get("start") or total) if w1 + 1 < len(words) else total
    a2 = max(a - PAD_BEFORE, (lo + a) / 2 if a - lo < 2 * PAD_BEFORE else a - PAD_BEFORE, 0.0)
    b2 = min(b + PAD_AFTER, (b + hi) / 2 if hi - b < 2 * PAD_AFTER else b + PAD_AFTER, total)
    return round(a2, 4), round(b2, 4)


def _rms(samples: array.array) -> float:
    if not samples:
        return 0.0
    step = max(1, len(samples) // 60000)
    acc, n = 0, 0
    for i in range(0, len(samples), step):
        acc += samples[i] * samples[i]
        n += 1
    return (acc / max(1, n)) ** 0.5


def splice(pcm: bytearray, new: bytes, f0: int, rate: int, channels: int) -> None:
    """Lay `new` (16-bit PCM in the narration's own format) over `pcm` from frame f0: the same length, made as
    loud as the stretch it replaces, the two crossed over FADE seconds at each end."""
    width = 2 * channels
    old = array.array("h")
    old.frombytes(bytes(pcm[f0 * width: f0 * width + len(new)]))
    fresh = array.array("h")
    fresh.frombytes(new[: len(old) * 2])
    if len(fresh) != len(old):
        raise VoiceError("The new voice does not fit its place in the narration.")
    r_old, r_new = _rms(old), _rms(fresh)
    gain = max(0.4, min(3.0, r_old / r_new)) if r_new > 20 and r_old > 20 else 1.0
    frames = len(old) // channels
    fade = max(1, min(int(FADE * rate), frames // 4))
    for f in range(frames):
        k = 1.0
        if f < fade:
            k = f / fade
        elif f >= frames - fade:
            k = (frames - 1 - f) / fade
        for c in range(channels):
            i = f * channels + c
            v = fresh[i] * gain * k + old[i] * (1.0 - k)
            fresh[i] = 32767 if v > 32767 else -32768 if v < -32768 else int(v)
    pcm[f0 * width: f0 * width + len(new)] = fresh.tobytes()


def apply(project, picks: list, *, changer: Callable, cancel=None, status=None, log=print) -> dict:
    """Change the lines `picks` (indexes into the project's toon_lines) into their people's voices.
    `changer(wav_path, voice_id) -> (audio bytes, credits)` is the paid ElevenLabs Voice Changer request.
    The narration before is kept: ↶ Undo puts it back. Returns {"made", "failed", "credits"}."""
    rr = _reread()
    voices = voices_of(project)
    lines = [dict(l) for l in (project.data.get("toon_lines") or [])]
    todo = [i for i in picks if 0 <= i < len(lines) and str(lines[i].get("who") or "").strip().lower() in voices]
    if not todo:
        raise VoiceError("There is no line to voice: find the lines and give their people a voice first.")
    words = json.loads(project.read("words.json") or "[]")
    src = project.dir / "narration.wav"
    if not src.is_file() or not words:
        raise VoiceError("This video's narration is not there.")
    work = project.dir / "working" / "voices"
    work.mkdir(parents=True, exist_ok=True)
    with wave.open(str(src), "rb") as wf:
        rate, channels, sw, total_frames = wf.getframerate(), wf.getnchannels(), wf.getsampwidth(), wf.getnframes()
        if sw != 2:
            raise VoiceError("The narration is not 16-bit sound.")
        pcm = bytearray(wf.readframes(total_frames))
    total = total_frames / rate
    made, failed, credits = [], {}, 0
    for n, i in enumerate(todo):
        if cancel is not None and cancel.is_set():
            break
        line = lines[i]
        voice = voices[str(line["who"]).strip().lower()]
        if status:
            status(message=f"Voice {n + 1} of {len(todo)}: {line['who']} says “{str(line.get('text') or '')[:50]}”", progress=n / len(todo))
        try:
            w0, w1 = int(line["w0"]), int(line["w1"])
            if w1 >= len(words) or " ".join(_norm(" ".join(str(x.get("text") or "") for x in words[w0:w1 + 1]))) != " ".join(_norm(line.get("text") or "")):
                raise VoiceError("the script changed here: find the lines again")
            a, b = _window(words, w0, w1, total)
            f0, f1 = int(round(a * rate)), min(total_frames, int(round(b * rate)))
            if f1 - f0 < rate // 4:
                raise VoiceError("the line is too short")
            cut = work / f"line_{i}.wav"
            with wave.open(str(cut), "wb") as out:
                out.setnchannels(channels); out.setsampwidth(2); out.setframerate(rate)
                out.writeframes(bytes(pcm[f0 * 2 * channels: f1 * 2 * channels]))
            audio, cost = changer(cut, voice["voice_id"])
            credits += int(cost or 0)
            raw = work / f"line_{i}.raw.bin"
            raw.write_bytes(audio)
            fit = work / f"line_{i}.fit.wav"
            _run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af",
                  f"aresample={rate},apad=whole_len={f1 - f0},atrim=end_sample={f1 - f0}",
                  "-ac", str(channels), "-ar", str(rate), "-c:a", "pcm_s16le", str(fit)])
            with wave.open(str(fit), "rb") as wf:
                new = wf.readframes(wf.getnframes())
            new = new[: (f1 - f0) * 2 * channels].ljust((f1 - f0) * 2 * channels, b"\0")
            splice(pcm, new, f0, rate, channels)
            line.update(voice_id=voice["voice_id"], voice=voice["name"], when=time.time())
            made.append(i)
        except Exception as e:  # noqa: BLE001 - the other lines are still voiced
            failed[i] = str(e)[:200]
            log(f"⚠️ Voice for “{str(line.get('text') or '')[:40]}” not made: {str(e)[:160]}", "warning")
    if not made:
        shutil.rmtree(work, ignore_errors=True)
        raise VoiceError("No line was voiced" + (": " + next(iter(failed.values())) if failed else "."))
    new_wav, new_m4a = work / "narration.new.wav", work / "narration.new.m4a"
    with wave.open(str(new_wav), "wb") as out:
        out.setnchannels(channels); out.setsampwidth(2); out.setframerate(rate)
        out.writeframes(bytes(pcm))
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(new_wav), "-c:a", "aac", "-b:a", "160k",
          "-movflags", "+faststart", str(new_m4a)])
    with project.lock:
        rev = int(project.data.get("narration_rev") or 0)
        rr.keep_copy(project, rev)                      # the narration from before, for ↶ Undo
        rr._set_files_rev(project, rev)
        for later in (project.dir / "narration_edits").glob("r[0-9][0-9][0-9]"):
            if int(later.name[1:]) > rev:
                shutil.rmtree(later, ignore_errors=True)
        new_wav.replace(project.dir / "narration.wav")
        new_m4a.replace(project.dir / "narration.m4a")
        project.data["toon_lines"] = lines
        project.data["narration_rev"] = rev + 1
        project.save()
        rr.keep_copy(project, rev + 1)                  # the narration from now on, for ↷ Redo
        rr._set_files_rev(project, rev + 1)
        rr.prune(project)
    shutil.rmtree(work, ignore_errors=True)
    return {"made": len(made), "failed": len(failed), "credits": credits}


# ---------------------------------------------------------------------------------------------
# 💬 A new line for a person (user, 2026-12-18: "allow me to add dialog for the characters per scene if needed
# with different voice and message bubble if cartoon is selected"). The line is not in the narration, so it is
# read new (ElevenLabs, in the person's voice) and put into the narration after a sentence of the scene: a
# short pause, the line, a short pause. Everything after it moves later by that much (the same way a script
# change moves it, explainer_reread.apply), and the scene is drawn again with the line in a bubble.
PAUSE_BEFORE, PAUSE_AFTER = 0.30, 0.38
MAX_ADD_CHARS = 220


def plan_line(project, sid: str, who: str, text: str, after: int = 0, compiled: Optional[dict] = None) -> dict:
    """Where a new line goes: after sentence `after` of the scene (1 = its first sentence; 0 = its last).
    A plan explainer_reread.apply() takes, plus {who, line, at: the insertion time, w: the word index}."""
    rr = _reread()
    line = " ".join(str(text or "").split())
    if not line:
        raise VoiceError("Write the line first.")
    if len(line) > MAX_ADD_CHARS:
        raise VoiceError(f"A line goes up to {MAX_ADD_CHARS} characters; this one has {len(line)}.")
    if not SENT_END_RE.search(line):
        line += "."
    cur = rr.scene_script(project, sid, compiled)
    words = json.loads(project.read("words.json") or "[]")
    sents = [s for s in sentences(words) if s["w1"] >= cur["s0"] and s["w0"] < cur["s1"]]
    if not sents:
        raise VoiceError("That scene has no words.")
    pick = sents[-1] if not after or after > len(sents) else sents[after - 1]
    w = pick["w1"] + 1                                   # the line's words go in before this word
    end = float(words[pick["w1"]]["end"])
    nxt = float(words[w]["start"]) if w < len(words) else end + 0.4
    at = round(end + min(0.12, max(0.0, (nxt - end) / 2)), 3)
    return {"slide": sid, "s0": w, "s1": w, "old_read": pick["text"], "read": pick["text"] + " " + line,
            "text": cur["text"], "new": (cur["text"] + " " + line).strip(), "who": who, "line": line, "at": at, "w": w,
            "after_text": pick["text"]}


def insert_audio(narration: Path, take: Path, at: float, gain_db: float, out_wav: Path) -> float:
    """The narration with the take put in at `at` (a pause, the take, a pause). Returns the seconds added."""
    graph = (f"[0:a]atrim=end={at:.4f},asetpts=PTS-STARTPTS[a];[0:a]atrim=start={at:.4f},asetpts=PTS-STARTPTS[c];"
             f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={gain_db:.2f}dB,"
             f"adelay={int(PAUSE_BEFORE * 1000)}:all=1,apad=pad_dur={PAUSE_AFTER:.3f}[b];[a][b][c]concat=n=3:v=0:a=1[out]")
    _run(["ffmpeg", "-y", "-nostats", "-hide_banner", "-loglevel", "error", "-i", str(narration), "-i", str(take),
          "-filter_complex", graph, "-map", "[out]", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)])
    with wave.open(str(take), "rb") as wf:
        return round(PAUSE_BEFORE + wf.getnframes() / wf.getframerate() + PAUSE_AFTER, 3)


def after_insert(project, plan: dict, n_words: int, delta: float, t0: float, t1: float, voice: dict) -> None:
    """The lines list after a line went in: the lines after it moved, and the new one is on it, in its voice."""
    with project.lock:
        lines = []
        for l in project.data.get("toon_lines") or []:
            l = dict(l)
            if int(l.get("w0") or 0) >= plan["w"]:
                l.update(w0=l["w0"] + n_words, w1=l["w1"] + n_words, t0=round(float(l["t0"]) + delta, 3), t1=round(float(l["t1"]) + delta, 3))
            lines.append(l)
        lines.append({"who": plan["who"], "w0": plan["w"], "w1": plan["w"] + n_words - 1, "t0": round(t0, 3), "t1": round(t1, 3),
                      "text": plan["line"], "voice_id": voice.get("voice_id") or "", "voice": voice.get("name") or "the narrator's voice",
                      "added": True, "slide": plan["slide"], "when": time.time()})
        project.data["toon_lines"] = sorted(lines, key=lambda l: l["w0"])
    project.save()


def line_note(plan: dict) -> str:
    """What Claude is told when it draws the scene again with the new line."""
    return (f'The script of this scene has a new line: after "{plan["after_text"][:160]}" {plan["who"]} now SAYS ALOUD, in '
            f'their own voice: "{plan["line"]}". Show it: {plan["who"]} is in the scene and says it, with the line (or its '
            "first 3 to 9 words) in a toon-bubble whose data-at is the line's own first words, copied exactly. In a drawn "
            "cartoon scene give the line its own shot (a close-up of the speaker, or the wide shot with them turned to "
            "the listener), with data-act saying they talk. Keep everything else of the scene: its other shots or people, "
            "its place, its data-at cue and its other words.")


SUGGEST_MODEL = os.environ.get("TOON_LINES_MODEL", "claude-opus-5-5")


def suggest_lines(client, scenes: list, cast: list, have: Optional[list] = None) -> list:
    """Lines the people could say that are not in the script yet: [{slide, after, who, text, why}]. One Claude
    call. `scenes`: [{id, text}] in order."""
    rows = "\n".join(f'[{s["id"]}] {s["text"]}' for s in scenes if s.get("text"))
    people = "\n".join(f'- {c["name"]}' + (f' ({c.get("look")})' if c.get("look") else "") for c in cast)
    said = "\n".join(f'- {l["who"]}: {l["text"]}' for l in (have or []))
    msg = client.messages.create(
        model=SUGGEST_MODEL, max_tokens=3000,
        system=("A narrated cartoon video tells a story with a few people in it. The narrator tells it in one voice; "
                "now and then a person says a short line of their own, in their own voice, with a speech bubble. "
                "Suggest 5 to 8 NEW short lines the people could say that make the story warmer and clearer: a "
                "question a viewer would also ask, a small reaction, a plain answer. Each line is 3 to 12 words of "
                "plain spoken English, true to what the narration around it says, and adds NO new fact, number, "
                "product name or claim. Spread them over the video; at most one in a scene; none where a line is said "
                "already. Reply with JSON only: a list of {\"slide\": the scene id in brackets, \"after\": which "
                "sentence of that scene the line follows (1 = the first), \"who\": the person's name exactly as "
                "given, \"text\": the line, \"why\": 6 to 12 words on what it adds}."),
        messages=[{"role": "user", "content": "THE PEOPLE\n" + people + ("\n\nLINES SAID ALREADY\n" + said if said else "")
                   + "\n\nTHE SCENES AND THEIR NARRATION\n" + rows}])
    text = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\[[\s\S]*\]", text)
    try:
        rows = json.loads(m.group(0)) if m else []
    except ValueError:
        rows = []
    ids = {s["id"] for s in scenes}
    names = {str(c["name"]).strip().lower(): c["name"] for c in cast}
    out = []
    for r in rows if isinstance(rows, list) else []:
        sid = str((r or {}).get("slide") or "").strip("[] ")
        who = names.get(str((r or {}).get("who") or "").strip().lower())
        line = " ".join(str((r or {}).get("text") or "").split())[:MAX_ADD_CHARS]
        if sid in ids and who and line and all(o["slide"] != sid for o in out):
            try:
                after = max(0, int((r or {}).get("after") or 0))
            except (TypeError, ValueError):
                after = 0
            out.append({"slide": sid, "after": after, "who": who, "text": line, "why": " ".join(str((r or {}).get("why") or "").split())[:120]})
    return out[:8]
