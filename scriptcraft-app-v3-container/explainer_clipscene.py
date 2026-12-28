"""🎙️ A scene from a clip's own words (user, 2026-11-30): "when I include a
video clip (whether it's a whole new slide or in a frame on the slide) if the
audio is ON then allow me to generate the scene (3D or flat style) from that
audio which means taking the clip, transcribing it, and animating the scene as
the clip is played."

The clip's sound is transcribed with ElevenLabs Speech-to-Text (word times;
the user picked it over a local model), then Claude writes the slide with its
parts coming in on the clip's words (data-at copied from the transcript). The
slide carries data-voice="clip"; compile_composition times its cues on the
clip's words from where the clip starts playing. The scene sits beside the
clip (📐 Arrange): the clip moves to the left half unless it already has a
spot. A 3D scene (3D looks, a clip on an ordinary slide) keeps the slide 3D
while the clip plays in a small window.

Transcripts are cached per clip file (working/clipwords), so making the scene
again costs only the Claude call.
"""
from __future__ import annotations

import json
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable, Optional

STT_URL = "https://api.elevenlabs.io/v1/speech-to-text"
STT_MODELS = ("scribe_v3", "scribe_v2", "scribe_v1")     # newest first; an account without one gets the next
STT_TIMEOUT = 600
SCENE_PLACE = "left-half"        # where the clip goes when the scene is made (unless it already has a spot)
SCENE_PLACE_3D = "lower-right"   # a 3D scene keeps the frame: the clip plays in a small window
STYLES = ("flat", "3d")


class ClipSceneError(RuntimeError):
    pass


def pick_place(current: str, auto_before: str, style: str) -> str:
    """Where the clip goes when its scene is made: any spot the user put it in
    stays (user, 2026-11-30: any of the spots); a clip in an older place, or
    still where the app put it last time, goes beside the scene for this style."""
    xv = _xv()
    if current in xv.SPOT_BOXES and current != (auto_before or ""):
        return current
    return SCENE_PLACE_3D if style == "3d" else SCENE_PLACE


def _xv():
    import explainer_video as xv
    return xv


# ---------------------------------------------------------------------------
# Which clip speaks on a slide
# ---------------------------------------------------------------------------

def clip_of(project, slide_id: str) -> Optional[dict]:
    """The clip whose sound plays on `slide_id`: {kind: "slide" | "video",
    clip: the clip record, insert: the video slide's record or None}, or None
    when there is no ready clip with its sound on."""
    xv = _xv()
    slide_id = (slide_id or "").strip()
    for rec in xv.inserts_of(project.data):
        if rec.get("id") != slide_id:
            continue
        if rec.get("kind") != "video" or rec.get("sound") == "talk":
            return None
        clip = xv._ready_clip(project, rec.get("clip") or "")
        if not clip or not clip.get("has_audio", True):
            return None
        return {"kind": "video", "clip": clip, "insert": rec}
    bundle = xv.load_youtube(project.data)
    clip = next((c for c in reversed(bundle["clips"]) if c.get("slide") == slide_id and c.get("status") == "ready"), None)
    if not clip or not (project.dir / (clip.get("file") or "-")).is_file():
        return None
    audio = clip.get("audio") if clip.get("audio") in xv.YT_AUDIO_MODES else xv.YT_AUDIO_DEFAULT
    if audio == "mute" or not clip.get("has_audio", True):
        return None
    return {"kind": "slide", "clip": clip, "insert": None}


def audio_on_slides(project) -> dict:
    """{slide id: "slide" | "video"} for every slide whose clip plays with its sound."""
    xv = _xv()
    out = {}
    for c in xv.load_youtube(project.data)["clips"]:
        sid = c.get("slide") or ""
        if sid and clip_of(project, sid):
            out[sid] = "slide"
    for rec in xv.inserts_of(project.data):
        if rec.get("kind") == "video" and clip_of(project, rec["id"]):
            out[rec["id"]] = "video"
    return out


# ---------------------------------------------------------------------------
# Transcripts (ElevenLabs Speech-to-Text), cached per clip file
# ---------------------------------------------------------------------------

def _words_file(project, clip: dict) -> Path:
    path = project.dir / (clip.get("file") or "-")
    try:
        st = path.stat()
        stamp = f"{st.st_size}_{int(st.st_mtime)}"
    except OSError:
        stamp = "0"
    cid = re.sub(r"[^A-Za-z0-9_-]", "", str(clip.get("id") or "clip"))[:40]
    return project.dir / "working" / "clipwords" / f"{cid}_{stamp}.json"


def cached_words(project, clip: dict) -> Optional[list]:
    f = _words_file(project, clip)
    if not f.is_file():
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("words") or []
    except (OSError, ValueError):
        return None


def words_from_reply(data: dict) -> list:
    """The spoken words of an ElevenLabs transcript, {text, start, end} in seconds."""
    out = []
    for w in (data or {}).get("words") or []:
        if (w.get("type") or "word") != "word":
            continue
        text = str(w.get("text") or "").strip()
        try:
            a, b = float(w.get("start")), float(w.get("end"))
        except (TypeError, ValueError):
            continue
        if text and b >= a >= 0:
            out.append({"text": text, "start": round(a, 3), "end": round(b, 3)})
    return out


def _safe(msg: str, key: str) -> str:
    msg = str(msg or "")
    return msg.replace(key, "••••" + key[-4:]) if key and len(key) > 8 else msg


def _stt(audio: Path, key: str, post: Callable, status: Optional[Callable], what: str = "the clip") -> tuple:
    """(ElevenLabs' reply, the model) for an audio file. Raises ClipSceneError."""
    last = ""
    for model in STT_MODELS:
        if status:
            status(message=f"Transcribing {what} with ElevenLabs ({model})…")
        with open(audio, "rb") as fh:
            try:
                resp = post(STT_URL, headers={"xi-api-key": key},
                            data={"model_id": model, "timestamps_granularity": "word", "tag_audio_events": "false"},
                            files={"file": ("clip.mp3", fh, "audio/mpeg")}, timeout=STT_TIMEOUT)
            except Exception as e:
                raise ClipSceneError(_safe(f"Could not reach ElevenLabs: {e}", key)) from e
        code = getattr(resp, "status_code", 0)
        if code == 200:
            return resp.json(), model
        body = (getattr(resp, "text", "") or "")[:300]
        if code == 401:
            raise ClipSceneError("ElevenLabs rejected the API key (401). Check it in 🔑 API Keys.")
        if code in (402, 429) or "quota" in body.lower():
            raise ClipSceneError("ElevenLabs says the account is out of credits or busy. Try again later.")
        last = f"{code}: {_safe(body, key)}"
        if code in (400, 404, 422) and "model" in body.lower():
            continue          # this account does not have that model: try the next
        break
    raise ClipSceneError(f"ElevenLabs could not transcribe {what} ({last}).")


def _to_mp3(src: Path, audio: Path, start: Optional[float] = None, end: Optional[float] = None) -> None:
    span = (["-ss", f"{max(0.0, float(start)):.3f}"] if start is not None else []) + \
           (["-to", f"{float(end):.3f}"] if end is not None else [])
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *span, "-i", str(src), "-vn", "-ac", "1",
                        "-ar", "16000", "-c:a", "libmp3lame", "-b:a", "64k", str(audio)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not audio.is_file() or audio.stat().st_size < 200:
        raise ClipSceneError("The clip has no sound to transcribe.")


def transcribe(project, clip: dict, key: str, *, post: Optional[Callable] = None,
               status: Optional[Callable] = None) -> list:
    """Word times for the clip's sound (cached). Raises ClipSceneError."""
    have = cached_words(project, clip)
    if have is not None:
        return have
    if not key:
        raise ClipSceneError("Add your ElevenLabs API key in 🔑 API Keys first: it transcribes the clip.")
    src = project.dir / (clip.get("file") or "-")
    if not src.is_file():
        raise ClipSceneError("The clip's file is missing. Cut it again in the Clips tab.")
    if post is None:
        import requests
        post = requests.post
    with tempfile.TemporaryDirectory(prefix="xv-stt-") as tmp:
        audio = Path(tmp) / "clip.mp3"
        _to_mp3(src, audio)
        data, model = _stt(audio, key, post, status)
    words = words_from_reply(data)
    f = _words_file(project, clip)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"words": words, "text": data.get("text") or "", "model": model,
                             "language": data.get("language_code") or "", "at": time.time()},
                            ensure_ascii=False), encoding="utf-8")
    return words


def transcribe_range(src: Path, key: str, start: float, end: float, *, cache_dir: Optional[Path] = None,
                     post: Optional[Callable] = None, status: Optional[Callable] = None) -> list:
    """Word times (seconds in `src`, punctuation kept) for src's sound from `start` to `end`: the ✂️ whole-sentences
    pass hears a clip with room on each side. Cached in `cache_dir` by the file and the stretch. Raises
    ClipSceneError."""
    src = Path(src)
    try:
        st = src.stat()
    except OSError:
        raise ClipSceneError("The video file is missing. Download it again.")
    cache = None
    if cache_dir is not None:
        name = re.sub(r"[^A-Za-z0-9_-]", "", src.stem)[:40]
        cache = Path(cache_dir) / f"{name}_{st.st_size}_{int(st.st_mtime)}_{start:.2f}_{end:.2f}.json"
        if cache.is_file():
            try:
                return json.loads(cache.read_text(encoding="utf-8")).get("words") or []
            except (OSError, ValueError):
                pass
    if not key:
        raise ClipSceneError("Add your ElevenLabs API key in 🔑 API Keys: it hears the clip to find whole sentences.")
    if post is None:
        import requests
        post = requests.post
    with tempfile.TemporaryDirectory(prefix="xv-stt-") as tmp:
        audio = Path(tmp) / "range.mp3"
        _to_mp3(src, audio, start, end)
        data, model = _stt(audio, key, post, status, "the stretch around the clip")
    words = [{**w, "start": round(w["start"] + start, 3), "end": round(w["end"] + start, 3)} for w in words_from_reply(data)]
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"words": words, "model": model, "at": time.time()}, ensure_ascii=False),
                         encoding="utf-8")
    return words


def transcript_lines(words: list, per: int = 9) -> str:
    """[m:ss.s] lines of about `per` words, for Claude."""
    lines = []
    for i in range(0, len(words), per):
        chunk = words[i:i + per]
        t = float(chunk[0]["start"])
        lines.append(f"[{int(t // 60)}:{t % 60:04.1f}] " + " ".join(w["text"] for w in chunk))
    return "\n".join(lines)


def voices(project) -> dict:
    """{slide id: clip words} for slides whose clip has a transcript (compile
    times a data-voice="clip" slide's cues on them)."""
    xv = _xv()
    out = {}
    for c in xv.load_youtube(project.data)["clips"]:
        sid = c.get("slide") or ""
        if sid and c.get("status") == "ready":
            words = cached_words(project, c)
            if words:
                out[sid] = words
    return out


# ---------------------------------------------------------------------------
# The scene
# ---------------------------------------------------------------------------

def _set_voice_attr(raw: str, sid: str, at: Optional[str] = None) -> str:
    m = re.search(r"<section\b[^>]*>", raw)
    if not m:
        return raw
    tag = re.sub(r'\sdata-voice="[^"]*"', "", m.group(0))
    tag = re.sub(r'\bid="[^"]*"', f'id="{sid}"', tag)
    if f'id="{sid}"' not in tag:
        tag = tag.replace("<section", f'<section id="{sid}"', 1)
    if at is not None:
        tag = re.sub(r'\sdata-at="[^"]*"', "", tag)
        tag = tag[:-1].rstrip() + f' data-at="{at}">'
    tag = tag[:-1].rstrip() + ' data-voice="clip">'
    return raw[:m.start()] + tag + raw[m.end():]


def make_scene(project, client, cancel, status, log, *, slide_id: str, style: str = "flat",
               eleven_key: str = "", post: Optional[Callable] = None) -> dict:
    """Transcribe the slide's clip (cached), have Claude write the slide with
    its parts on the clip's words, and place the clip beside it. A slide with
    a clip: a new version. A video slide: its own section."""
    xv = _xv()
    style = style if style in STYLES else "flat"
    found = clip_of(project, slide_id)
    if not found:
        raise ClipSceneError("That slide has no clip playing with its sound on. Turn the clip's sound on first.")
    if style == "3d" and found["kind"] == "video":
        raise ClipSceneError("A video slide's scene is flat. Put the clip on an ordinary slide for a 3D scene.")
    clip, kind = found["clip"], found["kind"]
    status("transcribe", "Transcribing the clip with ElevenLabs…", 0.05)
    words = transcribe(project, clip, eleven_key, post=post, status=status)
    if not words:
        raise ClipSceneError("No speech was found in the clip, so there is nothing to animate to.")
    log(f"🎙️ Clip {clip.get('id')}: {len(words)} words transcribed")
    seconds = float(clip.get("seconds") or words[-1]["end"])
    current = xv.split_sections(project.composition())
    compiled = project.compile()
    timeline = project.timeline()
    meta = next((m for m in compiled.get("slides") or [] if m.get("id") == slide_id), {}) or {}
    t0, t1 = float(meta.get("t0") or 0), float(meta.get("t1") or 0)
    shown = min(seconds, t1 - t0) if kind == "slide" and t1 > t0 else seconds
    arr = (compiled.get("spots") or {}).get("slides") or {}
    look = xv.project_look(project)
    three = style == "3d"
    first = " ".join(w["text"] for w in words[:6])
    if kind == "slide":
        target = next((s for s in current if s["id"] == slide_id), None)
        if target is None:
            raise ClipSceneError("That slide is not in this version.")
        start_at = target["attrs"].get("data-at") or ""
        head = (f"- Return exactly one <section id=\"{slide_id}\" data-at=\"{start_at}\" data-voice=\"clip\" "
                f"data-kind=\"{'scene' if three else 'slide|scene'}\" ...>. Keep that section data-at exactly: it is "
                "where the narration brings the slide on.")
        around = "Current markup of the slide:\n" + target["raw"]
        idx = next((k for k, s in enumerate(current) if s["id"] == slide_id), 0)
    else:
        start_at = first
        head = (f"- Return exactly one <section id=\"{slide_id}\" data-at=\"{first}\" data-voice=\"clip\" "
                "data-kind=\"slide|scene\" ...>.")
        after = (found["insert"] or {}).get("after") or ""
        idx = next((k for k, s in enumerate(current) if s["id"] == after), 0)
        around = ""
    pane = arr.get(slide_id)
    if three:
        size = ("The slide is built as a 3D diorama in this look and fills the frame; the clip plays in a small "
                "window in the lower right (x 1320-1864, y 718-1024): keep that corner free of anything important.")
    else:
        pct = 46
        if isinstance(pane, list) and pane[2]:
            pct = max(30, min(100, round(pane[2] / 19.2)))
        size = (f"While the clip plays the slide is shown at about {pct}% of its size beside the clip (the clip "
                "takes one side). Design it for that: few words, very large type (headlines 110px or more), bold "
                "shapes, nothing small or dense.")
    parts = [
        "TASK: A SCENE FROM A CLIP'S WORDS",
        f"Slide {slide_id} plays a video clip with its own sound ({shown:.1f} s). Make the slide that animates "
        "what the speaker in the clip says, as they say it: the clip plays beside the slide and the slide's parts "
        "come in on the clip's words. Show the speaker's points: key numbers, names, a short list, or an "
        "illustrated scene when they describe a situation. Do not copy whole sentences; a few words per part.",
        "",
        "THE CLIP'S WORDS (transcribed, with times from the start of the clip)",
        transcript_lines(words),
        "",
        "RULES",
        head,
        "- Every part that comes in has data-anim (rise, pop, words, draw ... as in the design rules) and data-at: "
        "an exact phrase of 2 to 6 words copied from THE CLIP'S WORDS above (not from the narration), or \"+1.5\" "
        f"for seconds after the clip starts. Parts come in as those words are said; spread them over the clip's "
        f"{shown:.0f} seconds, in order.",
        "- " + size,
        "- Follow every design rule and the look of the deck, like the slides around it. Keep everything inside the "
        "1920x1080 slide with the usual margins. No data-host.",
        ("- Make it data-kind=\"scene\": an illustrated scene from the 3D kit's kinds of objects (people, screens, "
         "charts, a desk, buildings), described clearly, so it builds as a 3D diorama in the " + look + " look."
         if three else "- A slide, or an illustrated scene (data-kind=\"scene\") when the speaker describes a "
         "situation better shown than listed."),
        "Start your reply with one line: CHANGES: one sentence on the scene. Then the <section>.",
        "",
    ]
    if around:
        parts.append(around)
    if 0 <= idx < len(current):
        parts.append(f"\n=== A slide near it ({current[idx]['id']}), for the look:\n" + current[idx]["raw"][:6000])
    index = "\n".join(f"- {m['id']} {m['t0']:.1f}-{m['t1']:.1f}s {m['kind']} [{m.get('section') or ''}]: "
                      f"{(m.get('idea') or '')[:120]}" for m in compiled.get("slides") or [])
    blocks = xv._context_blocks(project, timeline) + [xv._plan_block(project, "CURRENT SLIDES\n" + index)]
    status("clipscene", f"{xv.model_label()} is making {slide_id}'s scene from the clip's words…", 0.35)

    def prog(t):
        if t.startswith("__retry__"):
            status(message=f"{xv.model_label()}: {t[10:]}")

    res = xv.claude_call(client, blocks + [{"type": "text", "text": "\n".join(parts)}], max_tokens=24000,
                         progress=prog, cancel=cancel)
    project.add_usage(res["usage"])
    got = xv.split_sections(res["text"])
    sec = next((x for x in got if x["id"] == slide_id), got[0] if got else None)
    if sec is None:
        raise ClipSceneError("Claude returned no slide. Press 🎙️ Make scene again.")
    raw = _set_voice_attr(sec["raw"], slide_id, start_at if kind == "slide" else None)
    m = re.search(r"CHANGES:\s*(.+)", res["text"].split("<section", 1)[0])
    summary = m.group(1).strip()[:300] if m else ""
    cost = xv.usage_cost(res["usage"])
    if kind == "slide":
        merged, _changed = xv.merge_sections(current, xv.split_sections(raw))
        merged, _kept = xv.keep_host_picks(project, merged)
        n = project.add_version(merged, "clipscene", f"{slide_id}: scene from the clip's words"
                                + (f" → {summary}" if summary else ""))
        place = xv.clip_place(clip)
        want = pick_place(place, clip.get("scene_place") or "", style)
        if want != place:
            xv.yt_set_place(project, clip["id"], want)

        def mark(bundle, _id=clip["id"], _want=want):
            cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
            if cur is not None:
                cur["scene_place"] = _want          # where the app put it (moving it yourself sticks)
        xv._yt_mutate(project, mark)
        if three:
            xv.set_slide_spot(project, slide_id, "full")
            try:
                import explainer_scenes3d as s3d
                s3d.set_pick(project, slide_id, "scene")
            except Exception as e:      # not a 3D-able slide: it stays flat
                log(f"⚠️ {slide_id} stays flat: {e}")
        else:
            spots = project.data.get("slide_spots") or {}
            if spots.get(slide_id) == "full":
                xv.set_slide_spot(project, slide_id, "")       # Auto: beside the clip
            if look in getattr(xv, "THREE_LOOKS", ()):
                try:                                            # a flat scene stays flat, beside the clip
                    import explainer_scenes3d as s3d
                    s3d.set_pick(project, slide_id, "slide")
                except Exception:
                    pass
        log(f"🎙️ Version {n}: {slide_id} animates the clip's words (${cost:.2f})" + (f": {summary}" if summary else ""))
        msg = f"Version {n}: {slide_id}'s scene follows the clip's words."
        if three:
            msg += " Press 🧊 Update 3D to build it as a 3D scene."
        return {"message": msg + (f" {summary}" if summary else ""), "version": n}
    set_video_scene(project, slide_id, raw)
    log(f"🎙️ Video slide {slide_id} animates the clip's words (${cost:.2f})" + (f": {summary}" if summary else ""))
    return {"message": f"The video slide {slide_id} now has a scene beside the clip." + (f" {summary}" if summary else "")}


def set_video_scene(project, iid: str, html: Optional[str]) -> dict:
    """A video slide's scene from its clip's words (or None: back to the clip
    large in the middle). The clip goes to the left half unless it has a spot."""
    xv = _xv()

    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is None or rec.get("kind") != "video":
            raise ClipSceneError("That video slide is no longer there.")
        if html:
            rec["scene_html"] = html
            rec["voice"] = "clip"
            rec["scene_made"] = time.time()
            rec["place"] = pick_place(rec.get("place") or "", rec.get("scene_place") or "", "flat")
            rec["scene_place"] = rec["place"]
        else:
            for k in ("scene_html", "voice", "scene_made", "place", "scene_place"):
                rec.pop(k, None)
        return dict(rec)
    return xv._inserts_mutate(project, edit)


def set_video_place(project, iid: str, place: str) -> dict:
    """📐 Arrange: where a video slide's clip plays (any spot; "" = large in the
    middle). It can be placed before its scene is made (user, 2026-11-30)."""
    xv = _xv()
    place = (place or "").strip()
    if place and place not in xv.SPOT_BOXES:
        raise ClipSceneError("Pick one of the spots for the clip.")

    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is None or rec.get("kind") != "video":
            raise ClipSceneError("That video slide is no longer there.")
        if place:
            rec["place"] = place
        else:
            rec.pop("place", None)
            rec.pop("scene_place", None)
        return dict(rec)
    return xv._inserts_mutate(project, edit)


def remove_scene(project, slide_id: str) -> str:
    """Take a video slide's clip scene off (the clip plays large in the middle
    again). A slide's scene is a version: go back a version to undo it."""
    xv = _xv()
    if any(v.get("id") == slide_id and v.get("kind") == "video" for v in xv.inserts_of(project.data)):
        set_video_scene(project, slide_id, None)
        return "The video slide plays its clip large in the middle again."
    raise ClipSceneError("Only a video slide's scene can be taken off here. For a slide, open the version before it.")
