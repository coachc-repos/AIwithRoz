"""🖍️ Drawn cartoon: a new hand-drawn picture for almost every sentence.

The user, 2026-12-17, of the reference video (Crayon Capital, "Data Centers are Insane"): "Please work until the
fidelity is the same as the video I had you reference, use any means necessary to add it as a style I would like to
start with for the whole video or only parts." What the reference has and the app-drawn cartoon scenes lacked: a new
bespoke drawing per sentence (wide shots, close-ups, inserts, text cards), simple bean-and-stick people, and any
place at all (not eight drawn sets).

How it works. Claude writes a SHOT LIST inside a cartoon scene: one <div class="toon-shot"> per sentence, each with
what its drawing shows. Grok draws every shot (a paid picture each) in ONE house style, with the video's cast sheet
as its reference picture, so the same person looks the same in every shot. The page cuts from shot to shot on the
spoken words with a slow camera move; speech bubbles, captions and text cards are lettered by the app on top (a
picture model cannot spell).

The house style is the channel's own (the user: "have my own style spin to it ... I dont' want an exact copy cat"):
an ink line and bean people like the genre, in the deck's evening colours (navy shadows, amber light, the deck's
accents), so a drawn scene sits beside the slides and the other scene styles.

A drawing is a file named by what it shows (toons/<key>.jpg in the project): a shot whose words did not change
keeps its drawing, an undo finds the old drawing again, and nothing is drawn twice.
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

DIR = "toons"
MODELS = ("grok-imagine-image-2.0", "grok-imagine-image-pro")
PRICE_LOW, PRICE_HIGH = 0.02, 0.07          # dollars a picture (an estimate shown before a run; xAI bills the real price)
WORKERS = 4
SHOTS = ("wide", "close", "insert", "card")
MOVES = ("push", "pull", "left", "right", "up", "down", "still")
STYLE_VERSION = "ink-1"                     # (a new house style is a new set of drawings)

# Where the Grok key comes from; web_gui points this at its saved key (🔑 API Keys).
xai_key: Callable[[], str] = lambda: (os.environ.get("XAI_API_KEY") or "").strip()

STYLE = (
    "Hand-drawn 2D cartoon illustration, one frame of an animated explainer video. Thick, even, slightly wobbly dark ink "
    "outline around every shape. Clean flat colour fills with one simple darker shade per shape; no gradients, no paint "
    "texture, no grain, no photo realism, no 3D render. Well lit and easy to read: muted mid-tone colours with navy and "
    "indigo in the shadows, warm amber light, and teal, dusty violet, coral and sage accents. "
    "People are simple stick-and-bean characters: a large round head in a skin tone, set on top of a small smooth "
    "bean-shaped body in one flat shirt colour, thin single-line stick arms and stick legs, small round mitten hands, "
    "two small black dot eyes, a tiny mouth, no nose, a simple solid hair shape. The head is separate from the body. "
    "The place is rich and specific, drawn in perspective with depth and many props. Cinematic 16:9 composition with "
    "the subject clear of the edges. The scene fills the whole frame edge to edge: no border, no letterbox bars, no "
    "bands or blank blocks of flat colour, no split panels. "
    "No text, no letters, no numbers, no words, no captions, no speech bubbles, no logos, no watermark.")
LEAD = {
    "wide": "Wide shot of the whole place. ",
    "close": "Close-up shot, head and shoulders, the face large in the frame with the top of the head below the top fifth of the frame, the background simple and soft. ",
    "insert": "Insert shot: an extreme close-up of the thing itself, filling the frame. ",
}
_SHIRT_NAMES = {"#f5b83d": "amber yellow", "#a78bfa": "dusty violet", "#5dbea3": "teal", "#f05252": "coral red",
                "#4c8dff": "blue", "#6bcb77": "sage green", "#f08fc0": "coral pink"}
_WHO_NAMES = {"woman": "a woman", "man": "a man", "girl": "a young girl, smaller than the adults",
              "boy": "a young boy, smaller than the adults"}
_SKIN_NAMES = {"light": "light", "tan": "tan", "brown": "brown", "dark": "dark brown"}


class DrawError(RuntimeError):
    pass


def person_line(c: dict) -> str:
    """One cast member as the picture model is told: who they are and how they look."""
    look = " ".join(str(c.get("look") or "").split())
    shirt = _SHIRT_NAMES.get(str(c.get("shirt") or "").lower(), "teal")
    base = (f'{_WHO_NAMES.get(c.get("toon"), "a person")} with {c.get("hair") or "brown"} hair, '
            f'a {_SKIN_NAMES.get(c.get("skin"), "light")} skin head and a {shirt} bean body')
    return f'{c.get("name") or "a person"}: {base}' + (f", {look}" if look else "")


def cast_key(cast: list) -> str:
    text = STYLE_VERSION + "|" + "|".join(person_line(c) for c in cast or [])
    return "cast_" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def sheet_prompt(cast: list) -> str:
    n = len(cast)
    rows = " ".join(f"Number {k + 1} from the left, {person_line(c)}." for k, c in enumerate(cast))
    return (f"Character sheet on a plain flat slate blue background with nothing else in it: {n} cartoon "
            f"character{'s' if n != 1 else ''} standing side by side in one row, full body, facing the viewer, "
            f"evenly spaced, all the same drawing style. {rows} " + STYLE)


def _named(text: str, who: str, cast: list) -> list:
    """The cast members a shot shows: those its `who` names, else those its words name."""
    low = " " + re.sub(r"[^a-z0-9]+", " ", (who or "").lower()) + " "
    hits = [c for c in cast if f' {re.sub(r"[^a-z0-9]+", " ", str(c.get("name") or "").lower()).strip()} ' in low]
    if hits or (who or "").strip():
        return hits
    low = " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()) + " "
    return [c for c in cast if f' {re.sub(r"[^a-z0-9]+", " ", str(c.get("name") or "").lower()).strip()} ' in low]


_EMPTY_RE = re.compile(r"(?:(?<=[.!?])\s+|^)[^.!?]*\b(?:upper|top|left|right|corner)\b[^.!?]*\b(?:empty|blank|plain|bare)\b[^.!?]*[.!?]", re.I)


def shot_prompt(shot: dict, cast: list, has_sheet: bool, has_place: bool = False) -> str:
    kind = shot.get("shot") if shot.get("shot") in LEAD else "wide"
    text = " ".join(str(shot.get("draw") or "").split()).rstrip(".") + ". "
    # (A brief that asks for an empty part of the frame gets a flat dark block painted there: left out.)
    text = _EMPTY_RE.sub("", text).strip() + " "
    people = _named(text, shot.get("who") or "", cast)
    who = ""
    if people:
        who = "The characters: " + "; ".join(person_line(c) for c in people) + ". "
        if has_sheet:
            who += "They look exactly like the same characters in the reference picture: same hair, same colours, same shapes. "
    elif has_sheet:
        who = ("Use the reference picture only for its drawing style. None of its characters are in this picture"
               + ("" if kind == "insert" else "; any person here is a new simple character in the same style") + ". ")
    place = ""
    if has_place:
        place = ("The last reference picture is this same place, drawn before: keep its walls, furniture, props, colours "
                 "and light, and show them from this shot's own camera. Do not copy its people or its framing. ")
    return LEAD[kind] + text + who + place + STYLE


# ---------------------------------------------------------------------------------------------
# One place, one look. The scenes of a video are written side by side, so five scenes each describe "the living
# room" in their own words; drawn one by one that is five different rooms. The shots are grouped by the place
# they show (one small Claude call, else by the name the writer gave it), the first wide shot of a place is drawn
# first, and every later shot of that place gets it as a reference picture.
_PLACE_STOP = frozenset("the a an of in at on same this that cozy cosy warm old big small little dim dark night evening".split())


def _place_name(text: str) -> str:
    return " ".join(w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _PLACE_STOP)


def group_by_name(shots: list) -> dict:
    """{shot key: place name} from the names the writer gave (data-place)."""
    return {s["key"]: _place_name(s.get("place")) for s in shots if _place_name(s.get("place"))}


PLACES_MODEL = os.environ.get("TOON_PLACES_MODEL", "claude-haiku-5-5")


def group_by_claude(client, shots: list) -> dict:
    """{shot key: place id}: Claude reads every shot's brief and says which shots show the same physical place."""
    rows = "\n".join(f'{k + 1}. [{s.get("shot")}] {s.get("place") or ""} :: {s.get("draw")}' for k, s in enumerate(shots))
    msg = client.messages.create(
        model=PLACES_MODEL, max_tokens=2000,
        system=("You group the shots of a cartoon storyboard by the physical place they show. Two shots are the same "
                "place when a viewer would expect the same room or the same spot outdoors (a 'living room' and a "
                "'dining room' with the same Christmas tree and dessert table are one place). A shot of a different "
                "location, an imagined scene, or a thing on a plain background is its own place. Reply with JSON only: "
                "a list with one short lower-case place name per shot, in order."),
        messages=[{"role": "user", "content": rows}])
    text = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\[[\s\S]*\]", text)
    import json
    names = json.loads(m.group(0)) if m else []
    if len(names) != len(shots):
        raise ValueError("the places reply does not match the shots")
    return {s["key"]: _place_name(str(n)) for s, n in zip(shots, names) if _place_name(str(n))}


def shot_key(shot: dict, cast: list) -> str:
    """The name of a shot's drawing: what it shows, who is in it and how they look."""
    people = _named(str(shot.get("draw") or ""), shot.get("who") or "", cast)
    text = "|".join([STYLE_VERSION, str(shot.get("shot") or "wide"), " ".join(str(shot.get("draw") or "").lower().split()),
                     "|".join(person_line(c) for c in people), str(shot.get("take") or "")])
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:14]


def path_of(project_dir, key: str) -> Path:
    return Path(project_dir) / DIR / f"{key}.jpg"


def draw(prompt: str, refs: Optional[list] = None, *, api_key: str, size: int = 2816) -> bytes:
    """Grok's picture of `prompt` (16:9) as JPEG bytes, with `refs` (JPEG bytes) as its reference pictures.
    A paid call."""
    if not (api_key or "").strip():
        raise DrawError("There is no xAI (Grok) key. Add it under API keys.")
    try:
        import xai_sdk
        from PIL import Image
    except ImportError as e:
        raise DrawError(f"A library is missing: {e}")
    client = xai_sdk.Client(api_key=api_key.strip())
    extra = {}
    if refs:
        extra["image_urls"] = ["data:image/jpeg;base64," + base64.b64encode(r).decode("ascii") for r in refs if r]
    last = None
    for model in MODELS:
        try:
            resp = client.image.sample(prompt=prompt, model=model, image_format="base64", aspect_ratio="16:9",
                                       resolution="2k", **extra)
            data = resp.image
            if isinstance(data, str):
                data = base64.b64decode(data.split(",", 1)[-1])
            if not data:
                continue
            im = Image.open(io.BytesIO(data)).convert("RGB")
            if im.width > size:
                im = im.resize((size, round(im.height * size / im.width)), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90)
            return buf.getvalue()
        except Exception as e:       # noqa: BLE001 - the SDK raises its own kinds
            last = e
            if "moderation" in str(e).lower():
                break
    raise DrawError("Grok could not draw the picture: " + str(last)[:200])


# ---------------------------------------------------------------------------------------------
# A project's drawings
def cast_of(project) -> list:
    """The video's people: its own cast (the people its scenes show already, or set by the user), else the cast
    read from the script."""
    import explainer_toons as _toons
    own = [c for c in (project.data.get("cartoon_cast") or []) if isinstance(c, dict) and c.get("toon") in _toons.WHO]
    return own or _toons.cast(project.read("script.txt"))


def shots_of(compiled: dict) -> list:
    return [s for s in (compiled.get("toon_shots") or []) if s.get("shot") != "card" and s.get("key")]


def state(project, compiled: dict) -> dict:
    """What the page shows about the drawings: how many shots, how many are drawn, what the rest would cost."""
    shots = shots_of(compiled)
    keys = list(dict.fromkeys(s["key"] for s in shots))
    missing = [k for k in keys if not path_of(project.dir, k).is_file()]
    errors = {k: v for k, v in (project.data.get("toon_draw_errors") or {}).items() if k in missing}
    n = len(missing) + (1 if missing and not path_of(project.dir, cast_key(cast_of(project))).is_file() else 0)
    return {"shots": len(keys), "made": len(keys) - len(missing), "missing": len(missing),
            "slides": sorted({s["slide"] for s in shots if s["key"] in missing}),
            "errors": [{"slide": next((s["slide"] for s in shots if s["key"] == k), ""), "msg": v} for k, v in errors.items()],
            "pictures": n, "low": round(n * PRICE_LOW, 2), "high": round(n * PRICE_HIGH, 2)}


def payload(compiled: dict, url: Optional[Callable] = None) -> dict:
    """{key: where the page loads the drawing from} for the drawings that exist. `url(rel)`: the preview's file
    address; without it the file itself (a render page is a local file)."""
    root = compiled.get("toon_dir")
    out = {}
    if not root:
        return out
    for s in shots_of(compiled):
        p = path_of(root, s["key"])
        if s["key"] not in out and p.is_file():
            out[s["key"]] = url(f"{DIR}/{p.name}") if url else p.resolve().as_uri() + f"?v={int(p.stat().st_mtime)}"
    return out


def sheet(project, api_key: str, log=print) -> Optional[bytes]:
    """The video's cast sheet (drawn once for a cast): the reference picture of every shot."""
    cast = cast_of(project)
    if not cast:
        return None
    p = path_of(project.dir, cast_key(cast))
    if p.is_file():
        return p.read_bytes()
    log(f"🖍️ Drawing the cast sheet ({len(cast)} people)…")
    data = draw(sheet_prompt(cast), api_key=api_key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return data


def make(project, compiled: dict, *, slides: Optional[list] = None, again: bool = False, api_key: str = "",
         cancel=None, status=None, log=print, client=None) -> dict:
    """Draw the shots that have no drawing yet (`slides`: only theirs; `again`: draw those slides' shots anew).
    Paid: one Grok picture a shot, and one for the cast sheet the first time. Returns {"made", "failed"}."""
    api_key = (api_key or xai_key() or "").strip()
    if not api_key:
        raise DrawError("There is no xAI (Grok) key. Add it under API keys.")
    cast = cast_of(project)
    want = [s for s in shots_of(compiled) if not slides or s["slide"] in slides]
    todo, seen = [], set()
    for s in want:
        if s["key"] in seen:
            continue
        seen.add(s["key"])
        if again or not path_of(project.dir, s["key"]).is_file():
            todo.append(s)
    if not todo:
        return {"made": 0, "failed": 0}
    ref = sheet(project, api_key, log)
    refs = [ref] if ref else None
    done, failed, lock = [0], {}, threading.Lock()
    (Path(project.dir) / DIR).mkdir(parents=True, exist_ok=True)
    # The places: every shot of the video (drawn or not), so a new shot finds the drawing of its place.
    every = list({s["key"]: s for s in shots_of(compiled)}.values())
    places = group_by_name(every)
    if client is not None and len(every) > 1:
        try:
            places = group_by_claude(client, every)
        except Exception as e:      # noqa: BLE001 - the names the writer gave still work
            log(f"🖍️ Places grouped by their names (Claude could not group them: {str(e)[:120]})")
    todo_keys = {s["key"] for s in todo}
    anchors: dict = {}              # place -> the shot whose drawing is the place's reference
    for s in every:
        pl = places.get(s["key"])
        if not pl or s.get("shot") != "wide":
            continue
        have = path_of(project.dir, s["key"]).is_file() and s["key"] not in todo_keys
        if pl not in anchors or (have and anchors[pl]["key"] in todo_keys):
            anchors[pl] = s
    first = [s for s in todo if any(a["key"] == s["key"] for a in anchors.values())]
    rest = [s for s in todo if s not in first]

    def place_ref(s):
        a = anchors.get(places.get(s["key"]) or "")
        if not a or a["key"] == s["key"]:
            return None
        p = path_of(project.dir, a["key"])
        return p.read_bytes() if p.is_file() else None

    def one(s):
        if cancel is not None and cancel.is_set():
            return
        try:
            pref = place_ref(s)
            data = draw(shot_prompt(s, cast, bool(refs), bool(pref)), (refs or []) + ([pref] if pref else []) or None, api_key=api_key)
            tmp = path_of(project.dir, s["key"]).with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path_of(project.dir, s["key"]))
        except Exception as e:       # noqa: BLE001
            with lock:
                failed[s["key"]] = str(e)[:200]
            log(f"⚠️ {s['slide']}: {str(e)[:160]}")
        with lock:
            done[0] += 1
            if status:
                status(message=f"Drawing the cartoon: {done[0]} of {len(todo)} pictures", progress=done[0] / len(todo))

    for batch in (first, rest):         # a place's first wide shot, then the shots that follow its look
        with ThreadPoolExecutor(WORKERS) as ex:
            list(ex.map(one, batch))
    with project.lock:
        errs = {k: v for k, v in (project.data.get("toon_draw_errors") or {}).items() if k not in seen}
        errs.update(failed)
        project.data["toon_draw_errors"] = errs
        project.data["toon_draw_v"] = int(project.data.get("toon_draw_v") or 0) + 1
    project.save()
    return {"made": len(todo) - len(failed), "failed": len(failed)}
