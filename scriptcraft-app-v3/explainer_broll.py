"""🎥 B-roll backgrounds: a real-world video behind a flat slide's graphics.

User, 2026-12-09: "generate a realistic video that looks like b-roll eg. real world videos that are used
as background for some of the scenes using 'slide' style so the graphics and some text go on top of the
video similar to what you see in a documentary", and "an intelligent mix of scenes that are 2D, 3D, and
slides with live video and text graphics already as the default which I can turn off".

How it works
- The app proposes the slides (`picks`): flat slides only, about one slide in six of the video, never two
  in a row. Nothing is made, and nothing is spent, until the user presses the button.
- One Claude call writes a real-world shot for each slide from its narration (`write_shots`); Grok makes a
  6 second silent clip of it (`generate`). The user can type the shot, or upload a video of their own.
- The clip becomes the slide's background file (`build_background`): cropped to the frame, slowed a
  little, played forward then backward so it has no jump, as long as the slide. The preview and the render
  then just play that file from the slide's start.
- The page leaves the frame see-through under such a slide and lays a dark veil over the video, so the
  graphics read (runtime.js BROLL); the render puts the file under the page frames, where the presenter's
  footage goes (explainer_video._host_filter, plan["under"]).

Project data: "broll" = {slide id: {"file", "seconds", "w", "h", "prompt", "source", "created"}} and
"broll_on" (False = the video plays without them; the files stay).
"""
from __future__ import annotations

import json
import re
import subprocess
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

FPS = 30
W, H = 1920, 1080
SHARE = 6                   # about one slide in this many gets a b-roll background
MIN_SECONDS = 4.0           # a shorter slide is over before a real picture reads
TAIL = 2.0                  # the file runs this much past its slide (the next scene's effect plays over it)
SLOW = 1.25                 # the clip plays this much slower: calm under words
GROK_MODEL = "grok-imagine-video"
GROK_SECONDS = 6
SHOT_MODEL = "claude-opus-5-5"
FLAT_KINDS = ("slide", "chapter")
REAL = (" Photorealistic live-action documentary b-roll, filmed on a cinema camera with natural light and a"
        " shallow depth of field, one slow steady camera move, a real place and real materials. No text, no"
        " captions, no logos, no watermarks, no screens with readable words, no graphics, no cartoon or"
        " animation look. Silent.")


class BrollError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Project data
# ---------------------------------------------------------------------------

def broll_on(data: Optional[dict]) -> bool:
    return (data or {}).get("broll_on", True) is not False


def broll_of(data: Optional[dict]) -> dict:
    """{slide id: record} of the backgrounds that have a file."""
    raw = (data or {}).get("broll")
    return {str(k): dict(v) for k, v in (raw or {}).items()
            if isinstance(v, dict) and v.get("file")} if isinstance(raw, dict) else {}


def prompts_of(data: Optional[dict]) -> dict:
    """{slide id: the shot typed or written for it} (kept when a background is removed)."""
    raw = (data or {}).get("broll_prompts")
    return {str(k): str(v) for k, v in (raw or {}).items() if str(v or "").strip()} if isinstance(raw, dict) else {}


def cache_key(data: Optional[dict]) -> list:
    return [broll_on(data), sorted((k, v.get("file"), v.get("seconds")) for k, v in broll_of(data).items())]


def can_take(meta: dict, taken: Optional[set] = None) -> bool:
    """A slide that may get a video background: one that `eligible` shows it on, or a slide Claude drew as a
    slide (graphics and words, not a story scene or an opening card) that plays as a 3D scene now. Giving
    that one a background makes it play as a slide (build_background), which is the mix the user asked for:
    "scenes that are 2D, 3D, and slides with live video and text graphics"."""
    if eligible(meta, taken):
        return True
    return (isinstance(meta, dict) and bool(meta.get("plays3d")) and meta.get("kind") == "slide" and not meta.get("hook")
            and eligible({**meta, "plays3d": False}, taken))


def eligible(meta: dict, taken: Optional[set] = None) -> bool:
    """A slide a video can lie behind: a flat slide (not a 3D scene, a video, the intro or the end), with
    no presenter, clip or recording on it, long enough to read."""
    if not isinstance(meta, dict) or meta.get("plays3d") or meta.get("kind") not in FLAT_KINDS:
        return False
    if meta.get("host") or meta.get("media") or meta.get("video_slide") or meta.get("insert") or meta.get("demo"):
        return False            # (a presenter, a clip or a recording has that slide's frame)
    if str(meta.get("id")) in (taken or set()):
        return False
    return float(meta.get("t1") or 0) - float(meta.get("t0") or 0) >= MIN_SECONDS


def rows(data: Optional[dict], slides: list, root: Optional[Path] = None) -> list:
    """What the page and the render play: [{slide, t0, t1, file, seconds}] for slides that have a background
    and can show it, when b-roll is on."""
    if not broll_on(data):
        return []
    have, out = broll_of(data), []
    for m in slides or []:
        rec = have.get(str(m.get("id")))
        if not rec or not eligible(m):
            continue
        if root is not None and not (Path(root) / rec["file"]).is_file():
            continue
        out.append({"slide": str(m["id"]), "t0": round(float(m["t0"]), 3), "t1": round(float(m["t1"]), 3),
                    "file": rec["file"], "seconds": round(float(rec.get("seconds") or 0), 3)})
    return out


def picks(data: Optional[dict], slides: list, taken: Optional[set] = None) -> list:
    """The slides the app proposes for a background, in time order: about one slide in SHARE of the whole
    video, spread evenly over it, never two in a row, never one that already has a background."""
    slides = [m for m in slides or [] if isinstance(m, dict)]
    have = set(broll_of(data))
    want = max(0, round(len(slides) / SHARE) - sum(1 for m in slides if str(m.get("id")) in have and eligible(m)))
    order = {str(m.get("id")): i for i, m in enumerate(slides)}
    hidden = {str(x) for x in (data or {}).get("hidden_slides") or []}        # (a hidden scene is not in the video)
    pool = [m for m in slides if can_take(m, taken) and str(m.get("id")) not in have and str(m.get("id")) not in hidden]
    used = {order[s] for s in have if s in order}
    out = []
    if want <= 0 or not pool:
        return out
    # Evenly over the video: the open slide nearest each of `want` equal steps, longest first on a tie.
    n = len(slides)
    for k in range(want):
        centre = (k + 0.5) * n / want
        best = None
        for m in pool:
            i = order[str(m["id"])]
            if i in used or i - 1 in used or i + 1 in used:
                continue
            # (a slide that is flat already wins over one that plays in 3D, within a slide's distance)
            score = (abs(i - centre) + (1.0 if m.get("plays3d") else 0.0), -(float(m["t1"]) - float(m["t0"])))
            if best is None or score < best[0]:
                best = (score, m, i)
        if best is None:
            break
        used.add(best[2])
        out.append(best[1])
    return sorted((str(m["id"]) for m in out), key=lambda s: order[s])


def set_on(project, on: bool) -> None:
    with project.lock:
        project.data["broll_on"] = bool(on)
    project.save()


def set_prompt(project, slide: str, prompt: str) -> None:
    with project.lock:
        cur = prompts_of(project.data)
        text = re.sub(r"\s+", " ", str(prompt or "")).strip()[:600]
        if text:
            cur[str(slide)] = text
        else:
            cur.pop(str(slide), None)
        project.data["broll_prompts"] = cur
    project.save()


def remove(project, slide: str) -> bool:
    """Take a slide's background off (the file goes to the undo trash)."""
    with project.lock:
        cur = dict(project.data.get("broll") or {})
        rec = cur.pop(str(slide), None)
        project.data["broll"] = cur
        if rec and rec.get("was_pick"):         # it played as a 3D scene before: it does again
            picks3d = dict(project.data.get("scenes3d_pick") or {})
            if picks3d.get(str(slide)) == "slide":
                if rec["was_pick"] == "auto":
                    picks3d.pop(str(slide), None)
                else:
                    picks3d[str(slide)] = rec["was_pick"]
                project.data["scenes3d_pick"] = picks3d
    if not rec:
        return False
    try:
        project.discard(project.dir / rec["file"])
    except Exception:       # noqa: BLE001 - the record is gone either way
        pass
    project.save()
    return True


# ---------------------------------------------------------------------------
# The background file
# ---------------------------------------------------------------------------

def background_cmd(src: Path, out: Path, sw: int, sh: int, src_seconds: float, need: float) -> list:
    """ffmpeg: `src` cropped to cover the frame, slowed by SLOW, played forward then backward (no jump where
    it starts again), repeated to `need` seconds, silent, 30 fps."""
    k = max(W / max(1, sw), H / max(1, sh))
    w2, h2 = int(round(sw * k / 2) * 2), int(round(sh * k / 2) * 2)
    w2, h2 = max(W, w2), max(H, h2)
    take = max(0.5, min(float(src_seconds), 12.0))
    one = take * SLOW * 2                      # one forward-and-back pass
    loops = max(0, int(need / one + 0.999) - 1)
    fit = (f"trim=duration={take:.3f},setpts=PTS-STARTPTS,scale={w2}:{h2}:flags=lanczos,"
           f"crop={W}:{H}:{(w2 - W) // 2}:{(h2 - H) // 2},setsar=1,"
           f"minterpolate=fps={FPS}:mi_mode=blend,setpts={SLOW}*PTS,fps={FPS},format=yuv420p")
    graph = (f"[0:v]{fit},split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0[pp];"
             f"[pp]loop=loop={loops}:size={int(one * FPS) + 2}:start=0,trim=duration={need:.3f},setpts=PTS-STARTPTS[v]")
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-filter_complex", graph,
            "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-movflags", "+faststart", str(out)]


def build_background(project, slide: str, src: Path, *, need: float, prompt: str = "", source: str = "upload",
                     probe: Optional[Callable] = None) -> dict:
    """Make `slide`'s background file from the video `src` and save its record. Returns the record."""
    if probe is None:
        import explainer_video as xv
        probe = xv.probe_video
    info = probe(Path(src))
    if not info or not info.get("w") or float(info.get("seconds") or 0) < 0.5:
        raise BrollError("That file is not a video the app can read.")
    need = max(MIN_SECONDS, float(need)) + TAIL
    media = project.dir / "working" / "media"
    media.mkdir(parents=True, exist_ok=True)
    rel = f"working/media/br_{re.sub(r'[^A-Za-z0-9_-]', '', str(slide))}_{uuid.uuid4().hex[:6]}.mp4"
    out = project.dir / rel
    r = subprocess.run(background_cmd(Path(src), out, int(info["w"]), int(info["h"]), float(info["seconds"]), need),
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0 or not out.is_file():
        raise BrollError("The background video could not be made: " + (r.stderr or "").strip()[-200:])
    made = probe(out) or {}
    rec = {"file": rel, "seconds": round(float(made.get("seconds") or need), 3), "w": W, "h": H,
           "prompt": str(prompt or "")[:600], "source": source, "created": time.time()}
    import explainer_video as _xv
    plays3d = str(slide) in _xv.plays_3d_ids(project)
    with project.lock:
        cur = dict(project.data.get("broll") or {})
        old = cur.get(str(slide))
        if old and old.get("was_pick"):
            rec["was_pick"] = old["was_pick"]
        elif plays3d:
            # A slide that plays as a 3D scene: with a video behind it, it plays as the slide it was drawn as.
            picks3d = dict(project.data.get("scenes3d_pick") or {})
            rec["was_pick"] = picks3d.get(str(slide)) or "auto"
            picks3d[str(slide)] = "slide"
            project.data["scenes3d_pick"] = picks3d
        cur[str(slide)] = rec
        project.data["broll"] = cur
    if old and old.get("file") and old["file"] != rel:
        try:
            project.discard(project.dir / old["file"])
        except Exception:       # noqa: BLE001
            pass
    project.save()
    return rec


# ---------------------------------------------------------------------------
# The shots (Claude) and the clips (Grok)
# ---------------------------------------------------------------------------

SHOT_PROMPT = """You choose documentary b-roll for a narrated explainer video. For each numbered stretch of narration, write ONE real-world shot that a camera could film and that shows what the words are about: a place, people at work, a machine, hands doing a task, a street, a building. It plays dimmed behind on-screen graphics, so it must be calm and plain to read at a glance.

Rules
- One sentence, 12 to 30 words: the subject, where it is, the light, and one slow camera move (push in, slide, tilt, rack focus).
- A literal picture of the topic, not a metaphor. Name real kinds of places and things ("a server hall with rows of racks and blue status lights"), not brands or logos.
- No named real people, no faces in close-up, no readable text, signs, screens of text, logos or flags.
- No graphics, charts, holograms, robots or anything that looks animated. It must look like filmed footage.
- Each shot different from the others."""
SHOT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["shots"],
               "properties": {"shots": {"type": "array", "items": {
                   "type": "object", "additionalProperties": False, "required": ["n", "shot"],
                   "properties": {"n": {"type": "integer"}, "shot": {"type": "string"}}}}}}


def write_shots(client, *, title: str, items: list) -> dict:
    """Claude's shot for each item ({"slide", "text"}): {"shots": {slide: shot}, "usage": {...}}."""
    if not items:
        return {"shots": {}, "usage": {}}
    user = f"VIDEO: {title}\n\n" + "\n".join(f'{i + 1}. {it["text"]}' for i, it in enumerate(items))
    msg = client.messages.create(model=SHOT_MODEL, max_tokens=4000, system=SHOT_PROMPT,
                                 messages=[{"role": "user", "content": user}], thinking={"type": "adaptive"},
                                 output_config={"effort": "low", "format": {"type": "json_schema", "schema": SHOT_SCHEMA}})
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    try:
        raw = json.loads(text).get("shots") or []
    except ValueError:
        raise BrollError("Claude's list of shots was not readable. Try again.")
    shots = {}
    for x in raw:
        try:
            it = items[int(x["n"]) - 1]
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        shot = re.sub(r"\s+", " ", str(x.get("shot") or "")).strip()[:400]
        if shot and int(x["n"]) >= 1:
            shots[it["slide"]] = shot
    u = msg.usage
    return {"shots": shots, "usage": {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}}


def grok_prompt(shot: str) -> str:
    return re.sub(r"\s+", " ", str(shot or "")).strip().rstrip(".") + "." + REAL


def generate(shot: str, out: Path, *, api_key: str, cancel=None) -> Path:
    """One Grok clip of `shot`, saved to `out`. A paid call."""
    if not (api_key or "").strip():
        raise BrollError("There is no xAI (Grok) key. Add it under API keys.")
    try:
        import xai_sdk
    except ImportError as e:
        raise BrollError(f"xai_sdk is not installed: {e}")
    import certifi
    import requests
    client = xai_sdk.Client(api_key=api_key.strip())
    try:
        resp = client.video.generate(prompt=grok_prompt(shot), model=GROK_MODEL, duration=GROK_SECONDS,
                                     aspect_ratio="16:9", resolution="720p")
    except Exception as e:       # noqa: BLE001 - the SDK raises its own kinds; the user sees the reason
        raise BrollError("Grok could not make the clip: " + str(e)[:240])
    url = getattr(resp, "url", "") or ""
    if not url:
        raise BrollError("Grok returned no video.")
    if cancel is not None and cancel.is_set():
        raise BrollError("Stopped.")
    out.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=180, verify=certifi.where()) as dl:
        dl.raise_for_status()
        with open(out, "wb") as f:
            for chunk in dl.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
    return out


def slide_texts(compiled: dict, ids: list) -> list:
    """[{slide, text}]: the narration each slide plays over."""
    out = []
    by = {str(m.get("id")): m for m in compiled.get("slides") or []}
    for sid in ids:
        m = by.get(str(sid))
        if not m:
            continue
        said = str(m.get("spoken") or m.get("idea") or m.get("at") or "")
        out.append({"slide": str(sid), "text": re.sub(r"\s+", " ", said).strip()[:700]})
    return out


def make(project, ids: list, *, shots: Optional[dict] = None, writer: Optional[Callable] = None,
         api_key: str = "", cancel=None, status: Optional[Callable] = None, generator: Optional[Callable] = None) -> dict:
    """Make a background for each slide in `ids`: its shot (typed, or written by `writer` for the ones with
    none), one Grok clip each, then the background file. Returns {"made": [...], "failed": {slide: why}}."""
    generator = generator or generate
    compiled = project.compile()
    by = {str(m.get("id")): m for m in compiled.get("slides") or []}
    ids = [str(s) for s in ids if str(s) in by and can_take(by[str(s)])]
    if not ids:
        raise BrollError("None of those slides can take a video background (a flat slide of 4 seconds or more).")
    shots = {**prompts_of(project.data), **{str(k): v for k, v in (shots or {}).items() if str(v or "").strip()}}
    need = [s for s in ids if s not in shots]
    if need:
        if writer is None:
            raise BrollError("Type what the video should show, or add a Claude key so the app can write it.")
        if status:
            status(message=f"B-roll: Claude writes {len(need)} shot(s)…")
        got = writer(slide_texts(compiled, need))
        shots.update(got.get("shots") or {})
    made, failed = [], {}
    tmp = project.dir / "working" / "media"
    for i, sid in enumerate(ids):
        if cancel is not None and cancel.is_set():
            break
        shot = shots.get(sid)
        if not shot:
            failed[sid] = "no shot was written"
            continue
        set_prompt(project, sid, shot)
        if status:
            status(message=f"B-roll {i + 1} of {len(ids)}: Grok films “{shot[:70]}”…", progress=i / len(ids))
        raw = tmp / f"br_src_{sid}_{uuid.uuid4().hex[:6]}.mp4"
        try:
            generator(shot, raw, api_key=api_key, cancel=cancel)
            m = by[sid]
            build_background(project, sid, raw, need=float(m["t1"]) - float(m["t0"]), prompt=shot, source="grok")
            made.append(sid)
        except BrollError as e:
            failed[sid] = str(e)
        finally:
            try:
                raw.unlink()
            except OSError:
                pass
    return {"made": made, "failed": failed}


def public_state(project, compiled: Optional[dict] = None, url_of: Optional[Callable] = None) -> dict:
    """For the page: what is on, which slides have a background, which the app proposes."""
    compiled = compiled or project.compile()
    slides = compiled.get("slides") or []
    have = broll_of(project.data)
    return {"on": broll_on(project.data),
            "slides": {k: {"prompt": v.get("prompt") or "", "source": v.get("source") or "",
                           "url": url_of(v["file"]) if url_of else ""} for k, v in have.items()},
            "prompts": prompts_of(project.data),
            "can": [str(m["id"]) for m in slides if can_take(m)],
            "picks": picks(project.data, slides)}
