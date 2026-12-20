"""🎥 B-roll backgrounds: a real-world video behind a flat slide's graphics.

User, 2026-12-09: "generate a realistic video that looks like b-roll eg. real world videos that are used
as background for some of the scenes using 'slide' style so the graphics and some text go on top of the
video similar to what you see in a documentary", and "an intelligent mix of scenes that are 2D, 3D, and
slides with live video and text graphics already as the default which I can turn off".

How it works
- The app proposes the slides (`picks`): flat slides only, about one slide in six of the video, never two
  in a row. Nothing is made, and nothing is spent, until the user presses the button.
- One Claude call writes a real-world shot for each slide from its narration (`write_shots`), and a
  simpler second shot that needs no real place. The user can type the shot, or upload a video of their own.
- Picture first (user, 2026-12-14: "half of the initial generations are not very close to the correct
  scene or there are hallucinations in them"; the clips showed invented buildings under real names):
  Grok draws a still of the shot (`still`), Claude looks at it (`check_still`: is it the shot, is a named
  place the real one, is anything malformed), a failed still is drawn again and then the simpler shot is
  tried (STILL_TRIES); the best still becomes the clip's first frame (`generate` with `image`), so the
  video cannot wander off to another scene.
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
SLOW_MAX = 3.0              # a clip shorter than its slide is slowed up to this much, so it plays once through
GROK_MODEL = "grok-imagine-video"
GROK_SECONDS = 6            # the shortest clip asked of Grok
GROK_MAX_SECONDS = 15       # the longest one clip can be (xai_sdk video.generate: 1-15)
SHOT_MODEL = "claude-opus-5-5"
FLAT_KINDS = ("slide", "chapter")
STILL_MODELS = ("grok-imagine-image-2.0", "grok-imagine-image-pro")     # (as the 3D reference pictures use)
STILL_TRIES = 3             # stills drawn for one slide at most: the shot, the shot again, the simpler shot
STILL_PASS = 7              # Claude's score (0-10) from which a still is used without another try
STILL_MIN = 5               # below this no clip is made from the best still: a wrong video costs more than none
MOVE = (" Bring this exact picture to life as filmed footage: one slow steady camera move, and only small"
        " natural motion (light, air, people shifting a little). Everything stays what and where it is in the"
        " picture: nothing new appears, nothing changes shape, nobody walks into or out of the frame, no"
        " text appears. Photorealistic live action. Silent.")
REAL = (" Photorealistic live-action documentary b-roll, filmed on a cinema camera with natural light and a"
        " shallow depth of field, one slow steady camera move, the real place named above shown accurately,"
        " with its true architecture and details, real materials. No text, no"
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


def off_ids(data: Optional[dict]) -> set:
    """The slides whose b-roll the user turned off (user, 2026-12-11: "I need to be able to disable the broll
    for that scene"): a background made for one is kept but not played, and the app never proposes one."""
    raw = (data or {}).get("broll_off")
    return {str(x) for x in raw} if isinstance(raw, (list, tuple, set)) else set()


def clip_seconds(slide_seconds: float) -> int:
    """How long a clip to ask Grok for, for a slide of this length (user, 2026-12-11: "the longer scenes needs
    a longer broll video"): enough that, played SLOW, it covers the slide and its tail without starting again,
    up to the longest one clip can be. A slide longer than that still plays it forward, then back."""
    import math
    want = math.ceil((max(MIN_SECONDS, float(slide_seconds or 0)) + TAIL) / SLOW)
    return int(max(GROK_SECONDS, min(GROK_MAX_SECONDS, want)))


def slow_for(shot_seconds: float, need: float) -> float:
    """How much slower a clip plays so that it covers `need` seconds in ONE pass (user, 2026-12-11: "most of
    a broll clips are too short and just hop back and forth"): SLOW when it is long enough, more when it is
    short, never more than SLOW_MAX."""
    return max(SLOW, min(SLOW_MAX, float(need) / max(0.5, float(shot_seconds))))


def loops(rec: Optional[dict], slide_seconds: float) -> bool:
    """True when a slide's background plays forward and then back: its own footage, slowed as far as it
    goes, is still shorter than the slide (or it was made before clips were fitted to their slide)."""
    if not rec:
        return False
    shot = float(rec.get("shot_seconds") or 0)
    if shot <= 0:                                   # (made before 2026-12-11: a 6 s clip, forward then back)
        return GROK_SECONDS * SLOW + 0.3 < float(slide_seconds or 0)
    return shot * float(rec.get("slow") or SLOW) + 0.3 < float(slide_seconds or 0)


def cache_key(data: Optional[dict]) -> list:
    return [broll_on(data), sorted(off_ids(data)),
            sorted((k, v.get("file"), v.get("seconds")) for k, v in broll_of(data).items())]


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
    have, out, off = broll_of(data), [], off_ids(data)
    for m in slides or []:
        rec = have.get(str(m.get("id")))
        if not rec or not eligible(m) or str(m.get("id")) in off:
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
    off = off_ids(data)
    pool = [m for m in slides if can_take(m, taken) and str(m.get("id")) not in have and str(m.get("id")) not in hidden
            and str(m.get("id")) not in off]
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


def set_off(project, slide: str, off: bool = True) -> bool:
    """Turn one slide's b-roll off (its video is kept, not played; the app stops proposing the slide) or on
    again. A slide that played as a 3D scene before it got a video plays in 3D again while it is off."""
    sid = str(slide)
    with project.lock:
        cur = off_ids(project.data)
        if bool(off) == (sid in cur):
            return False
        cur = (cur | {sid}) if off else (cur - {sid})
        project.data["broll_off"] = sorted(cur)
        rec = broll_of(project.data).get(sid)
        if rec and rec.get("was_pick"):
            picks3d = dict(project.data.get("scenes3d_pick") or {})
            if off and picks3d.get(sid) == "slide":
                if rec["was_pick"] == "auto":
                    picks3d.pop(sid, None)
                else:
                    picks3d[sid] = rec["was_pick"]
            elif not off:
                picks3d[sid] = "slide"
            project.data["scenes3d_pick"] = picks3d
    project.save()
    return True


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


def refit(project, slide: str, need: float) -> bool:
    """Fit a background that hops back and forth to its slide again, from its own file and at no cost: its
    forward pass is slowed until it covers the slide once. False when there is nothing to gain."""
    rec = broll_of(project.data).get(str(slide))
    if not rec or not loops(rec, need):
        return False
    src = project.dir / rec["file"]
    if not src.is_file():
        return False
    shot = float(rec.get("shot_seconds") or GROK_SECONDS)       # (before 2026-12-11: a 6 s Grok clip)
    was = float(rec.get("slow") or SLOW)
    if was >= SLOW_MAX - 0.01:
        return False                                # (already as slow as it goes)
    tmp = src.with_name("refit_" + src.name)
    import shutil
    shutil.copy2(src, tmp)                          # (build_background puts the old file in the undo trash)
    try:
        build_background(project, slide, tmp, need=need, prompt=rec.get("prompt") or "",
                         source=rec.get("source") or "grok", forward=shot * was, pre_slow=was)
    finally:
        tmp.unlink(missing_ok=True)
    return True


# ---------------------------------------------------------------------------
# The background file
# ---------------------------------------------------------------------------

def background_cmd(src: Path, out: Path, sw: int, sh: int, src_seconds: float, need: float,
                   pre_slow: float = 1.0) -> list:
    """ffmpeg: `src` cropped to cover the frame and slowed so that ONE pass covers `need` seconds (SLOW at
    least, SLOW_MAX at most), silent, 30 fps. Only when the clip is too short even then does it play forward
    and then backward (no jump where it starts again). `pre_slow`: the source is already this much slower
    than it was filmed (a background made before, being fitted again)."""
    k = max(W / max(1, sw), H / max(1, sh))
    w2, h2 = int(round(sw * k / 2) * 2), int(round(sh * k / 2) * 2)
    w2, h2 = max(W, w2), max(H, h2)
    # (as much of the clip as the slide needs: a long slide uses a long clip whole, before it turns back)
    take = max(0.5, min(float(src_seconds), max(12.0, float(need) / SLOW)))
    slow = max(SLOW / pre_slow, min(SLOW_MAX / pre_slow, float(need) / take))       # (on top of pre_slow)
    fit = (f"trim=duration={take:.3f},setpts=PTS-STARTPTS,scale={w2}:{h2}:flags=lanczos,"
           f"crop={W}:{H}:{(w2 - W) // 2}:{(h2 - H) // 2},setsar=1,"
           f"minterpolate=fps={FPS}:mi_mode=blend,setpts={slow:.4f}*PTS,fps={FPS},format=yuv420p")
    if take * slow + 0.05 >= need:              # one pass covers the slide: it never turns back
        graph = f"[0:v]{fit},trim=duration={need:.3f},setpts=PTS-STARTPTS[v]"
    else:
        one = take * slow * 2                   # one forward-and-back pass
        loops = max(0, int(need / one + 0.999) - 1)
        graph = (f"[0:v]{fit},split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0[pp];"
                 f"[pp]loop=loop={loops}:size={int(one * FPS) + 2}:start=0,trim=duration={need:.3f},setpts=PTS-STARTPTS[v]")
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-filter_complex", graph,
            "-map", "[v]", "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-movflags", "+faststart", str(out)]


def build_background(project, slide: str, src: Path, *, need: float, prompt: str = "", source: str = "upload",
                     probe: Optional[Callable] = None, forward: Optional[float] = None, pre_slow: float = 1.0,
                     extra: Optional[dict] = None) -> dict:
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
    src_seconds = min(float(info["seconds"]), forward) if forward else float(info["seconds"])
    r = subprocess.run(background_cmd(Path(src), out, int(info["w"]), int(info["h"]), src_seconds, need, pre_slow),
                       capture_output=True, text=True, timeout=900)
    if r.returncode != 0 or not out.is_file():
        raise BrollError("The background video could not be made: " + (r.stderr or "").strip()[-200:])
    made = probe(out) or {}
    rec = {"file": rel, "seconds": round(float(made.get("seconds") or need), 3), "w": W, "h": H,
           "shot_seconds": round(min(src_seconds, max(12.0, need / SLOW)) / pre_slow, 3),
           "slow": round(slow_for(min(src_seconds, max(12.0, need / SLOW)) / pre_slow, need), 3),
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
        if extra:
            rec.update(extra)           # (the picture check's verdict: "check")
        cur[str(slide)] = rec
        project.data["broll"] = cur
        if str(slide) in off_ids(project.data):         # (a new video for a slide means it is wanted there)
            project.data["broll_off"] = sorted(off_ids(project.data) - {str(slide)})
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

# The creator, 2026-12-11: "the broll is way too generic". The first prompt asked for "real kinds of places and
# things, not brands", and saw only each slide's own words: it wrote a manila folder, index cards, a glass office
# tower. A shot now has to be of THIS story: the named place, institution, city, machine or event the words are
# about, written by name so the picture is that one and not any office.
SHOT_PROMPT = """You are the documentary researcher who picks b-roll for a narrated explainer video. For each numbered stretch of narration, write ONE shot of real footage that could ONLY belong to this story. It plays dimmed behind on-screen graphics.

HOW TO PICK IT
1. Read THE WHOLE STORY first. List for yourself its real, named things: the institutions and their buildings, the cities and countries, the companies and their campuses or products, the machines, the events, the kinds of people involved.
2. For each stretch, pick the most specific real thing ITS words are about and film that: "the United States Capitol dome from the National Mall", "a rack of GPU servers being slid into a data center cage by a technician seen from behind", "a chip factory clean room with two workers in white suits", "a television interview set, two empty chairs under studio lights, a camera in the foreground".
2a. REAL PLACES. The picture is drawn by a generator that has never seen most real buildings. It draws a place truly only when the whole world knows its shape: the US Capitol, the White House, the Pentagon from the air, the Golden Gate Bridge, Times Square, the Statue of Liberty, Big Ben, the Eiffel Tower, the Kremlin, the Great Wall, a city's famous skyline from afar. Name one of those when the words are about it. NEVER name any other real building, office, campus, studio set or street as the subject (a company's headquarters, a lab's office, a TV programme's set, a newspaper's newsroom, a district): the result is an invented building shown as the real one, which is false. For those, film what happens there in a way that needs no likeness: the kind of room, the equipment, the work, a close detail, with nothing that claims to be that exact building.
3. When the words name nothing you can film, film the specific ACTION they describe, with the details of this story (who, where, doing what, with which object), never a mood object on a desk.
4. THE STOCK TEST: if the shot could sit behind a video on any other topic, it fails. Failing shots: a manila folder on a desk, index cards, hands typing on a laptop, a generic glass office tower, people in a meeting room, a city time lapse, a server hall with blue lights (unless the words are about that very data center, and then name whose and where), a newspaper stack, a handshake, a chess board, a globe. Rewrite until the story is in the picture.
5. Over the whole list, cover the story's different real things; do not show the same building or room twice, and vary the scale (a landmark from afar, a room, a machine close up, people at work).

HOW TO WRITE IT
- EASY TO DRAW RIGHT: one clear subject and few things in the frame. At most two people, still or nearly still, seen from behind or far off; never a crowd, never people walking through the frame. No hands handling paper, no fingers close up, no screens or pages with content on them, no signs, no fountains or traffic. A wrong detail in a busy frame is the usual failure.
- For each stretch also write "safe": a second, simpler shot for the same words with no named real place and no people, a close or medium view of one object, machine or empty room of this story, 15 to 30 words. It is used when the first picture comes out wrong.
- One or two sentences, 20 to 45 words: the named subject and where it is, what is happening in it, two or three concrete details a viewer would recognise (architecture, equipment, clothing, weather, time of day), the light, and one slow camera move (push in, slide, tilt, crane up, rack focus).
- Real companies and institutions are shown by their products, their machines and the work done there (rule 2a: never a building passed off as theirs). Do not ask for a logo, a sign or any readable words: the generator garbles them. People are seen from behind, from afar or as hands; never ask for a named real person's face.
- A literal picture, not a metaphor. No graphics, charts, holograms, robots or anything that looks animated. It must look like filmed news or documentary footage."""
SHOT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["shots"],
               "properties": {"shots": {"type": "array", "items": {
                   "type": "object", "additionalProperties": False, "required": ["n", "shot", "safe"],
                   "properties": {"n": {"type": "integer"}, "shot": {"type": "string"}, "safe": {"type": "string"}}}}}}


STORY_CHARS = 14000         # of the whole narration given to the shot writer


def write_shots(client, *, title: str, items: list, story: str = "", taken: Optional[list] = None) -> dict:
    """Claude's shot for each item ({"slide", "text", "before", "after"}): {"shots": {slide: shot},
    "safe": {slide: simpler shot}, "usage": {...}}.
    `story` is the whole narration (so a shot is of this story's own places and things), `taken` the shots
    other slides already have (so none is made twice)."""
    if not items:
        return {"shots": {}, "usage": {}}
    parts = [f"VIDEO: {title}"]
    story = re.sub(r"\s+", " ", str(story or "")).strip()
    if story:
        parts += ["", "THE WHOLE STORY (the narration):", story[:STORY_CHARS]]
    if taken:
        parts += ["", "SHOTS THE VIDEO ALREADY HAS (write different ones):"] + [f"- {t}" for t in list(taken)[:30]]
    parts += ["", "THE STRETCHES TO WRITE A SHOT FOR:"]
    for i, it in enumerate(items):
        parts.append(f'{i + 1}. {it["text"]}')
        if it.get("before"):
            parts.append(f'   (said just before it: {it["before"]})')
        if it.get("after"):
            parts.append(f'   (said just after it: {it["after"]})')
    user = "\n".join(parts)
    msg = client.messages.create(model=SHOT_MODEL, max_tokens=8000, system=SHOT_PROMPT,
                                 messages=[{"role": "user", "content": user}], thinking={"type": "adaptive"},
                                 output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SHOT_SCHEMA}})
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    try:
        raw = json.loads(text).get("shots") or []
    except ValueError:
        raise BrollError("Claude's list of shots was not readable. Try again.")
    shots, safe = {}, {}
    for x in raw:
        try:
            it = items[int(x["n"]) - 1]
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        shot = re.sub(r"\s+", " ", str(x.get("shot") or "")).strip()[:600]
        if shot and int(x["n"]) >= 1:
            shots[it["slide"]] = shot
            alt = re.sub(r"\s+", " ", str(x.get("safe") or "")).strip()[:400]
            if alt:
                safe[it["slide"]] = alt
    u = msg.usage
    return {"shots": shots, "safe": safe, "usage": {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}}


def real_notes(shot: str) -> str:
    """🚗 A real product the shot names looks like the real one (user, 2026-12-19: "the cars do not look like
    Tesla"): its shapes are spelled out (explainer_models3d.REAL_THINGS), and inside a Tesla the centre screen
    shows the self-driving view."""
    try:
        import explainer_models3d as _m3d
        import explainer_toondraw as _draw
    except Exception:  # noqa: BLE001
        return ""
    out = ""
    for name, look in _m3d.real_things(shot)[:1]:
        out += f" The {name} looks exactly like the real one: {look}. No badge and no logo on it."
    if re.search(r"\btesla\b", shot or "", re.I) and not out and _draw._INSIDE_RE.search(shot or ""):
        out += " It is a real Tesla interior: a clean dashboard with no instrument cluster and one big centre touchscreen."
    if _draw.tesla_inside(shot or ""):
        out += " " + _draw.TESLA_SCREEN.strip()
    return out


def grok_prompt(shot: str) -> str:
    return re.sub(r"\s+", " ", str(shot or "")).strip().rstrip(".") + "." + real_notes(shot) + REAL


def still(shot: str, *, api_key: str) -> bytes:
    """Grok's still picture of `shot` (16:9), as JPEG bytes. A paid call (a picture costs far less than a clip)."""
    if not (api_key or "").strip():
        raise BrollError("There is no xAI (Grok) key. Add it under API keys.")
    try:
        import xai_sdk
    except ImportError as e:
        raise BrollError(f"xai_sdk is not installed: {e}")
    import base64
    import io
    client = xai_sdk.Client(api_key=api_key.strip())
    last = None
    for model in STILL_MODELS:
        try:
            resp = client.image.sample(prompt=grok_prompt(shot), model=model, image_format="base64",
                                       aspect_ratio="16:9", resolution="1k")
            data = resp.image
            if isinstance(data, str):
                data = base64.b64decode(data.split(",", 1)[-1])
            if not data:
                continue
            from PIL import Image
            im = Image.open(io.BytesIO(data)).convert("RGB")
            im.thumbnail((1280, 1280))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90)
            return buf.getvalue()
        except Exception as e:       # noqa: BLE001 - the SDK raises its own kinds
            last = e
            if "moderation" in str(e).lower():
                break
    raise BrollError("Grok could not draw the picture: " + str(last)[:200])


CHECK_PROMPT = """You check one still picture before it becomes b-roll in a documentary-style video. It was drawn by an image generator from the SHOT below, for the NARRATION below. Be strict: a wrong picture in a factual video is worse than a plain one.

Judge three things:
1. THE SHOT: is the picture what the shot asks for (its subject, place and action)? Does it fit the narration? (With no narration given, the editor chose the shot: do not judge its fit, only whether the picture is that shot.)
2. TRUTH: when the shot names a real place or building, is the picture really that place as you know it? An invented building standing in for a real named one fails. A named famous landmark with the wrong shape fails.
3. DEFECTS: malformed or extra hands, fingers, limbs or faces; garbled letters, signs or screens; objects that merge, float or could not exist; repeated copies of one thing; anything that looks drawn, rendered or animated; anything a viewer would notice as fake.

score: 0 to 10. 9-10 right and clean; 7-8 right with a small flaw nobody would notice under dimmed graphics; 4-6 partly right or a visible flaw; 0-3 wrong subject, a false real place or a bad defect.
why: one plain sentence naming the worst problem, or "fine"."""
CHECK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["score", "why"],
                "properties": {"score": {"type": "integer"}, "why": {"type": "string"}}}


def check_still(client, *, shot: str, text: str, jpeg: bytes) -> dict:
    """Claude's look at a still: {"score": 0-10, "ok": score >= STILL_PASS, "why": one sentence}. A paid call (small)."""
    import base64
    msg = client.messages.create(
        model=SHOT_MODEL, max_tokens=600, system=CHECK_PROMPT,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                         "data": base64.b64encode(jpeg).decode("ascii")}},
            {"type": "text", "text": f"SHOT: {shot}\n\nNARRATION: {text or '(none)'}"}]}],
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": CHECK_SCHEMA}})
    raw = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    try:
        got = json.loads(raw)
        score = max(0, min(10, int(got.get("score"))))
    except (ValueError, TypeError):
        return {"score": STILL_PASS, "ok": True, "why": "the check gave no answer"}      # (no verdict: do not block the clip)
    return {"score": score, "ok": score >= STILL_PASS, "why": re.sub(r"\s+", " ", str(got.get("why") or "")).strip()[:240]}


FIX_PROMPT = """A b-roll shot for a documentary-style video was drawn twice by an image generator and failed a check both times. Rewrite the shot so the next picture passes.

- Keep what the shot is for (the NARRATION, when given), but remove what made it fail.
- "An invented building for a real named place": the generator cannot draw that place. Do not name it. Show instead the work, the equipment or the kind of room of this story, with nothing that claims to be that exact building.
- Garbled words: ask for no signs, banners, screens or pages with words.
- Malformed people or hands: fewer people, seen from behind or far off, no hands close up.
- "Does not fit the narration": choose a different literal subject from the narration.
- One clear subject, few things in the frame, one slow camera move. 20 to 40 words. Reply with the shot only."""


def fix_shot(client, *, shot: str, text: str, why: str) -> str:
    """Claude's new shot after two failed stills (a small paid call). "" when it gives none."""
    msg = client.messages.create(
        model=SHOT_MODEL, max_tokens=400, system=FIX_PROMPT,
        messages=[{"role": "user", "content": f"SHOT: {shot}\n\nWHY IT FAILED: {why or 'the picture was wrong'}\n\nNARRATION: {text or '(not given: keep the shot’s own subject)'}"}],
        output_config={"effort": "low"})
    out = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    return re.sub(r"\s+", " ", out).strip().strip('"')[:600]


def pick_still(shot: str, safe: str, text: str, *, stiller: Callable, checker: Optional[Callable],
               cancel=None, note: Optional[Callable] = None, fixer: Optional[Callable] = None) -> Optional[dict]:
    """The best still for a slide: {"jpeg", "shot" (the one it was drawn from), "score", "why", "tries"}, or
    None when no picture could be drawn (the clip is then made from the words alone, as before). The shot is
    drawn, checked, drawn once more when it fails, then the simpler `safe` shot is tried."""
    # The third try: the shot rewritten from the check's own words (`fixer(shot, text, why)`), else the simpler one.
    order = [shot, shot, None]
    best, tries = None, 0
    for cand in order[:STILL_TRIES]:
        if cancel is not None and cancel.is_set():
            break
        if cand is None:
            if fixer is not None and best is not None:
                try:
                    cand = fixer(shot, text, best["why"]) or ""
                except Exception:       # noqa: BLE001 - no rewrite: the simpler shot, if there is one
                    cand = ""
                if cand and note:
                    note(f"the shot is rewritten: {cand[:160]}")
            cand = cand or safe
            if not cand:
                break
        try:
            jpeg = stiller(cand)
        except BrollError as e:
            if note:
                note(f"the picture was not drawn ({str(e)[:120]})")
            continue
        tries += 1
        v = {"score": STILL_PASS, "ok": True, "why": ""}
        if checker is not None:
            try:
                v = checker(cand, text, jpeg)
            except Exception as e:      # noqa: BLE001 - a failed check never stops the clip
                v = {"score": STILL_PASS, "ok": True, "why": f"not checked ({str(e)[:80]})"}
        if note:
            note(f"picture {tries}: {v['score']}/10" + (f", {v['why']}" if v.get("why") else ""))
        if best is None or v["score"] > best["score"]:
            best = {"jpeg": jpeg, "shot": cand, "score": int(v["score"]), "why": v.get("why") or ""}
        if v.get("ok"):
            break
    if best:
        best["tries"] = tries
    return best


def generate(shot: str, out: Path, *, api_key: str, cancel=None, seconds: int = GROK_SECONDS,
             image: Optional[bytes] = None) -> Path:
    """One Grok clip of `shot`, `seconds` long, saved to `out`. With `image` (a JPEG) that picture is the
    clip's first frame and the clip only brings it to life. A paid call."""
    if not (api_key or "").strip():
        raise BrollError("There is no xAI (Grok) key. Add it under API keys.")
    try:
        import xai_sdk
    except ImportError as e:
        raise BrollError(f"xai_sdk is not installed: {e}")
    import certifi
    import requests
    client = xai_sdk.Client(api_key=api_key.strip())
    extra, prompt = {}, grok_prompt(shot)
    if image:
        import base64
        extra["image_url"] = "data:image/jpeg;base64," + base64.b64encode(image).decode("ascii")
        prompt = re.sub(r"\s+", " ", str(shot or "")).strip().rstrip(".") + "." + MOVE
    try:
        resp = client.video.generate(prompt=prompt, model=GROK_MODEL,
                                     duration=int(max(1, min(GROK_MAX_SECONDS, seconds or GROK_SECONDS))),
                                     aspect_ratio="16:9", resolution="720p", **extra)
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
    slides = [m for m in compiled.get("slides") or [] if isinstance(m, dict)]
    by = {str(m.get("id")): (k, m) for k, m in enumerate(slides)}
    one = lambda m: re.sub(r"\s+", " ", str(m.get("spoken") or "")).strip()        # noqa: E731

    def near(k: int, step: int) -> str:
        j = k + step
        while 0 <= j < len(slides):                 # (the nearest slide that says something)
            if one(slides[j]):
                return one(slides[j])[:240]
            j += step
        return ""

    for sid in ids:
        if str(sid) not in by:
            continue
        k, m = by[str(sid)]
        said = str(m.get("spoken") or m.get("idea") or m.get("at") or "")
        out.append({"slide": str(sid), "text": re.sub(r"\s+", " ", said).strip()[:700],
                    "before": near(k, -1), "after": near(k, 1)})
    return out


def make(project, ids: list, *, shots: Optional[dict] = None, writer: Optional[Callable] = None,
         api_key: str = "", cancel=None, status: Optional[Callable] = None, generator: Optional[Callable] = None,
         rewrite: bool = False, stiller: Optional[Callable] = None, checker: Optional[Callable] = None,
         log: Optional[Callable] = None, fixer: Optional[Callable] = None) -> dict:
    """Make a background for each slide in `ids`: its shot (typed, or written by `writer` for the ones with
    none), a checked still (`stiller(shot) -> JPEG`, `checker(shot, text, jpeg) -> {"score", "ok", "why"}`),
    one Grok clip from that still, then the background file. With a stand-in `generator` and no `stiller`
    the clip is made from the words alone. Returns {"made": [...], "failed": {slide: why},
    "checks": {slide: {"score", "why", "tries", "safe"}}}."""
    if generator is None and stiller is None:
        stiller = lambda shot: still(shot, api_key=api_key)        # noqa: E731
    generator = generator or generate
    compiled = project.compile()
    by = {str(m.get("id")): m for m in compiled.get("slides") or []}
    ids = [str(s) for s in ids if str(s) in by and can_take(by[str(s)])]
    if not ids:
        raise BrollError("None of those slides can take a video background (a flat slide of 4 seconds or more).")
    # `rewrite` (🔁 a new video for a scene: user, 2026-12-11, "I also need a way to regenerate the broll for a
    # specific scene"): the shot saved for these slides is not used again; Claude writes a new one.
    saved = {} if rewrite else prompts_of(project.data)
    typed = {str(k) for k, v in (shots or {}).items() if str(v or "").strip()}     # (the user's own words: their fit is theirs to judge)
    shots = {**saved, **{str(k): v for k, v in (shots or {}).items() if str(v or "").strip()}}
    need = [s for s in ids if s not in shots]
    if need:
        if writer is None:
            raise BrollError("Type what the video should show, or add a Claude key so the app can write it.")
        if status:
            status(message=f"B-roll: Claude writes {len(need)} shot(s)…")
        got = writer(slide_texts(compiled, need))
        shots.update(got.get("shots") or {})
        safes = {str(k): str(v) for k, v in (got.get("safe") or {}).items()}
    else:
        safes = {}
    said = {x["slide"]: x["text"] for x in slide_texts(compiled, ids)}
    made, failed, checks = [], {}, {}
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
            m = by[sid]
            secs = clip_seconds(float(m["t1"]) - float(m["t0"]))
            pic = None
            if stiller is not None:
                if status:
                    status(message=f"B-roll {i + 1} of {len(ids)}: a still of “{shot[:60]}” is drawn and checked…", progress=i / len(ids))
                pic = pick_still(shot, safes.get(sid, ""), "" if sid in typed else said.get(sid, ""), stiller=stiller,
                                 checker=checker, cancel=cancel, fixer=fixer,
                                 note=(lambda line, _sid=sid: log(f"🎥 B-roll {_sid}: {line}")) if log else None)
                if cancel is not None and cancel.is_set():
                    break
            if pic:
                checks[sid] = {"score": pic["score"], "why": pic["why"], "tries": pic["tries"], "safe": pic["shot"] != shot}
                if pic["score"] < STILL_MIN:
                    # No clip from a wrong picture (2026-12-14: a 3/10 still of an invented office was filmed anyway).
                    raise BrollError(f"no picture was right after {pic['tries']} tries ({pic['why'] or 'it did not match'}). "
                                     "No video was made. Describe the shot yourself, or upload a video.")
                if pic["shot"] != shot:
                    shot = pic["shot"]              # (the simpler shot's picture was the better one: that is the shot now)
                    set_prompt(project, sid, shot)
                if status:
                    status(message=f"B-roll {i + 1} of {len(ids)}: Grok films the checked picture…", progress=(i + 0.5) / len(ids))
                generator(shot, raw, api_key=api_key, cancel=cancel, seconds=secs, image=pic["jpeg"])
            else:
                try:
                    generator(shot, raw, api_key=api_key, cancel=cancel, seconds=secs)
                except TypeError:               # (a stand-in generator that takes no length)
                    generator(shot, raw, api_key=api_key, cancel=cancel)
            build_background(project, sid, raw, need=float(m["t1"]) - float(m["t0"]), prompt=shot, source="grok",
                             extra={"check": dict(checks[sid])} if sid in checks else None)
            made.append(sid)
        except BrollError as e:
            failed[sid] = str(e)
        finally:
            try:
                raw.unlink()
            except OSError:
                pass
    return {"made": made, "failed": failed, "checks": checks}


def public_state(project, compiled: Optional[dict] = None, url_of: Optional[Callable] = None) -> dict:
    """For the page: what is on, which slides have a background, which the app proposes."""
    compiled = compiled or project.compile()
    slides = compiled.get("slides") or []
    have = broll_of(project.data)
    length = {str(m.get("id")): float(m.get("t1") or 0) - float(m.get("t0") or 0) for m in slides}
    off = off_ids(project.data)
    return {"on": broll_on(project.data), "off": sorted(off),
            "slides": {k: {"prompt": v.get("prompt") or "", "source": v.get("source") or "",
                           "off": k in off, "loops": loops(v, length.get(k, 0)),
                           "can_refit": loops(v, length.get(k, 0)) and float(v.get("slow") or SLOW) < SLOW_MAX - 0.01,
                           "clip_seconds": clip_seconds(length.get(k, 0)),
                           "url": url_of(v["file"]) if url_of else ""} for k, v in have.items()},
            "clip_seconds": {k: clip_seconds(v) for k, v in length.items()},
            "prompts": prompts_of(project.data),
            "can": [str(m["id"]) for m in slides if can_take(m)],
            "picks": picks(project.data, slides)}
