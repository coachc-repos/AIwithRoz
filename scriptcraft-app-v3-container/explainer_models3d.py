"""Custom 3D models of the script's own things (user, 2026-12-02: "The images you created are
not that much different then what I have now. I want more customized 3D objects being rendered
through each scene").

A 3D scene can stand an object of kind "model" whose text names a specific thing from the
script ("SpaceX Starship on its launch mount", "Tesla Optimus humanoid robot", "Nvidia GB200
server rack"). One Claude call per new thing designs it as a model built from parts: boxes,
cylinders, cones, spheres, capsules, tori, lathed profiles (a rocket body, a bottle) and
extruded outlines (a truck's side, a wing), each with its real colour and a finish (steel,
chrome, glass, glow ...), and repeated patterns (tiles, windows, lattice members, a ring of
engines). The page builds the parts in three.js (static/explainer/scene3d.js, KIT.model).

Models live in a shared library in the channel folder (channel_root()/models3d), one JSON file
per thing, so a model is designed once and every later video reuses it (ensure_models(redo=) remakes one).

With a Meshy key (🔑 API Keys; the user picked Meshy, 2026-12-02), each thing is instead made
by Meshy's text-to-3D (one task: mesh + texture, about 30 credits): a real textured model,
downloaded once as a GLB and converted here to a compact mesh the page draws (<key>.mesh.json,
textures as data URIs: the page allows no outside loads). A thing Meshy fails on falls back to
Claude's part model.
"""
from __future__ import annotations

import array
import base64
import io
import json
import math
import os
import re
import struct
import sys
import threading
import time
from pathlib import Path
from typing import Callable, Optional

SHAPES = ("box", "cylinder", "cone", "sphere", "capsule", "torus", "lathe", "extrude")
FINISHES = ("matte", "satin", "steel", "chrome", "glass", "glow", "rubber")
MOTIONS = ("none", "spin", "hover")
MAX_PARTS = 90
MAX_MESHES = 600
MAX_POINTS = 40
MAX_DESIGN_THREADS = 3
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
_LOCK = threading.Lock()

_NUM3 = {"type": "array", "items": {"type": "number"}}
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["name", "looks_like", "span", "motion", "parts"],
    "properties": {
        "name": {"type": "string"},
        "looks_like": {"type": "string"},
        "span": {"type": "number"},
        "motion": {"type": "string", "enum": list(MOTIONS)},
        "parts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["what", "shape", "size", "points", "pos", "rot", "color", "finish", "repeat", "text"],
            "properties": {
                "what": {"type": "string"},
                "shape": {"type": "string", "enum": list(SHAPES)},
                "size": _NUM3,
                "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
                "pos": _NUM3, "rot": _NUM3,
                "color": {"type": "string"},
                "finish": {"type": "string", "enum": list(FINISHES)},
                "repeat": {"type": "object", "additionalProperties": False, "required": ["count", "step", "turn"],
                           "properties": {"count": {"type": "integer"}, "step": _NUM3, "turn": {"type": "number"}}},
                "text": {"type": "string"},
            }}},
    },
}

SYSTEM = """You are a 3D modeler for an explainer video's 3D scenes (a calm, art-directed architectural-model style, like a high-end YouTube channel's 3D animation). You build ONE named real-world thing as a model made of simple parts, so that a viewer recognizes it at a glance.

HOW TO BUILD IT
- Study what the thing really looks like: its silhouette, its proportions and its signature details. A SpaceX Starship is a tall stainless-steel cylinder with an ogive nose, black heat-shield tiles over one side, two small forward flaps and two large aft flaps, and Raptor engine bells at the base; a launch tower is a square steel lattice with two "chopstick" catch arms near the top; a Tesla Cybertruck is a flat-panelled stainless wedge; a humanoid robot has a rounded helmet head, a torso, jointed arms and legs. Get these right: they are why the model exists.
- Y is up. The model stands on y = 0 and faces +z (toward the camera). Use any consistent units (metres are fine).
- 15 to 80 parts. Prefer a few well-placed, well-proportioned parts over many tiny ones. Use repeat for regular patterns: rows of windows or tiles (step), lattice members (step), a ring of engines or columns (turn: degrees around the vertical axis per copy, about the model's centre).
- Shapes and their size field:
  box: [width, height, depth]
  cylinder: [radius top, radius bottom, height]
  cone: [radius, height, 0]
  sphere: [radius, 0, 0]
  capsule: [radius, length of the straight middle, 0]
  torus: [radius, tube radius, arc in degrees (360 = full ring)]
  lathe: points are [radius, height] pairs of the outline from bottom to top, spun around the vertical axis (rocket bodies, nose cones, bottles, bells); size [0, 0, 0]
  extrude: points are the [x, y] outline of a flat shape (a truck's side, a wing, a fin, a tower's cross-brace), extruded along z by size[2]; size [0, 0, depth]
- pos is the part's centre ([x, y, z]); for lathe the axis base. rot is [x, y, z] degrees.
- color: the thing's real colours as "#rrggbb" (stainless steel #c9ccd1, heat-shield tiles #1e2023, tyres #1b1c1e, glass #9fb7c9). finish: steel or chrome for metal, glass for windows, glow for lights and screens, rubber for tyres, satin for paint, matte for everything else.
- text: real generic words printed on a box part's front face (a sign, a screen's short label); "" otherwise. Never a brand logo or brand lettering, never a real person's face or likeness (a person stays a generic figure).
- span: how big the model stands in the scene, in stage units, its largest dimension: a person 0.9 tall, a car 2 long, a house 1.5, a building or a rocket 2.5 to 3.2 tall, a server rack 1.6, a chip 1.2 wide.
- motion: an idle motion (spin for a turbine or a gear, hover for something that floats), else none.
- what: a short note on each part ("forward flap left"). looks_like: one sentence on what the model shows.
Reply with JSON only."""


def _channel_root() -> Path:
    import explainer_video as xv
    return xv.channel_root()


def library_dir() -> Path:
    return _channel_root() / "models3d"


def key_of(name: str) -> str:
    """One file per thing: the name in lower case, letters and digits only."""
    k = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    return k[:80]


def _path(name: str) -> Path:
    return library_dir() / f"{key_of(name)}.json"


def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if x != x:                                  # NaN
        return default
    return max(lo, min(hi, x))


def _vec(v, n: int, lo: float, hi: float, default: float = 0.0) -> list:
    v = v if isinstance(v, (list, tuple)) else []
    return [round(_num(v[i] if i < len(v) else default, lo, hi, default), 4) for i in range(n)]


def clean_model(m: dict, name: str = "") -> dict:
    """Clamp a model to what the engine builds: known shapes, sane sizes, at most MAX_PARTS
    parts and MAX_MESHES meshes after repeats."""
    parts, meshes = [], 0
    for p in (m.get("parts") or [])[:MAX_PARTS]:
        if not isinstance(p, dict) or p.get("shape") not in SHAPES:
            continue
        shape = p["shape"]
        pts = []
        for q in (p.get("points") or [])[:MAX_POINTS]:
            if isinstance(q, (list, tuple)) and len(q) >= 2:
                pts.append([round(_num(q[0], -50, 50, 0), 4), round(_num(q[1], -50, 50, 0), 4)])
        if shape == "lathe":
            pts = [[max(0.0, x), y] for x, y in pts]
            if len(pts) < 2:
                continue
        elif shape == "extrude":
            if len(pts) < 3:
                continue
        else:
            pts = []
        size = _vec(p.get("size"), 3, 0.0, 60.0, 0.0)
        if shape == "box" and min(size) <= 0:
            continue
        if shape in ("cylinder",) and (size[2] <= 0 or max(size[0], size[1]) <= 0):
            continue
        if shape in ("cone", "capsule") and size[0] <= 0:
            continue
        if shape == "sphere" and size[0] <= 0:
            continue
        if shape == "torus" and (size[0] <= 0 or size[1] <= 0):
            continue
        rep = p.get("repeat") if isinstance(p.get("repeat"), dict) else {}
        count = int(_num(rep.get("count"), 1, 64, 1))
        if meshes + count > MAX_MESHES:
            break
        meshes += count
        color = str(p.get("color") or "").strip()
        parts.append({
            "what": re.sub(r"\s+", " ", str(p.get("what") or ""))[:60],
            "shape": shape, "size": size, "points": pts,
            "pos": _vec(p.get("pos"), 3, -100, 100), "rot": _vec(p.get("rot"), 3, -360, 360),
            "color": color if _HEX.match(color) else "#cfcfcf",
            "finish": p.get("finish") if p.get("finish") in FINISHES else "matte",
            "repeat": {"count": count, "step": _vec(rep.get("step"), 3, -40, 40),
                       "turn": round(_num(rep.get("turn"), -360, 360, 0), 3)},
            "text": re.sub(r"\s+", " ", str(p.get("text") or ""))[:24],
        })
    return {"name": re.sub(r"\s+", " ", str(m.get("name") or name))[:90] or name,
            "looks_like": re.sub(r"\s+", " ", str(m.get("looks_like") or ""))[:240],
            "span": round(_num(m.get("span"), 0.3, 4.0, 2.0), 3),
            "motion": m.get("motion") if m.get("motion") in MOTIONS else "none",
            "parts": parts, "meshes": meshes}


_MAP_RE = re.compile(r"\bmap\b[^,.]*?\b(?:shape|outline) of\s+(?:the\s+)?([^,.]+)", re.I)


def map_country(name: str) -> str:
    """The country a model's description is a map of ("... cut-out map in the true outline shape of China,
    solid red ..." gives "China"), or ""."""
    m = _MAP_RE.search(str(name or ""))
    return m.group(1).strip() if m else ""


def _map_sibling(name: str) -> Optional[dict]:
    """A country's map that is already made, whatever words asked for it (user, 2026-12-10: after a Revise
    note reworded the map's description, "there is a pink box in the viewer ... it should be red country
    shape not box"). The library names a model by its exact description, so "solid red" was a new thing
    with no model; a country has one outline, and the app colours it. The newest one with a mesh wins."""
    country = key_of(map_country(name))
    if not country:
        return None
    pat = re.compile(r"(^|-)map-.*(shape|outline)-of-(the-)?" + re.escape(country) + r"(-|$)")
    best = None
    try:
        files = [p for p in library_dir().glob("*.json") if not p.name.endswith(".mesh.json") and pat.search(p.stem)]
    except OSError:
        return None
    for p in files:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        if isinstance(d, dict) and d.get("mesh") and _mesh_path(d["mesh"]).is_file():
            if best is None or float(d.get("made") or 0) > float(best.get("made") or 0):
                best = d
    return best


# Words that add nothing to what a thing is: "an open silver laptop computer" is "an open silver laptop".
_FILLER = {"computer", "device", "pc", "modern", "new", "standard", "ordinary", "typical", "simple", "plain",
           "regular", "generic", "normal", "common", "basic", "everyday", "unit", "machine"}
_ARTICLES = {"a", "an", "the"}
_NAMES_CACHE: dict = {}


def _name_tokens(name: str) -> frozenset:
    return frozenset(w for w in re.findall(r"[a-z0-9]+", str(name or "").lower()) if w not in _ARTICLES)


def _made_names() -> list:
    """[(tokens, name)] of the library's models that have a mesh (read again when the folder changes)."""
    d = library_dir()
    try:
        stamp = (str(d), d.stat().st_mtime_ns)
    except OSError:
        return []
    if _NAMES_CACHE.get("stamp") != stamp:
        rows = []
        for f in d.glob("*.json"):
            if f.name.endswith(".mesh.json"):
                continue
            try:
                m = json.loads(f.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue
            if isinstance(m, dict) and m.get("mesh") and not m.get("person") and _mesh_path(m["mesh"]).is_file():
                name = m.get("asked") or f.stem.replace("-", " ")
                rows.append((_name_tokens(name), name))
        _NAMES_CACHE.update(stamp=stamp, rows=rows)
    return _NAMES_CACHE.get("rows") or []


def canonical(name: str) -> str:
    """The library's own name for a thing asked for in more words: the same thing plus filler ("an open
    silver laptop computer" -> "an open silver laptop"). The user, 2026-12-16, asked for a laptop in place
    of a tablet; the writer named it with one more word, so a second, worse laptop was ordered and a glass
    box stood there until it came. The model already made wins. Any other name comes back as it is."""
    want = _name_tokens(name)
    if len(want) < 2 or is_person(str(name or "")):
        return name
    best = None
    for have, made in _made_names():
        if have and have < want and (want - have) <= _FILLER and (best is None or len(have) > len(best[0])):
            best = (have, made)
    return best[1] if best else name


def _record(name: str) -> Optional[dict]:
    """The library's record of `name` as saved (a part model, a Meshy mesh, a Meshy failure). A country's
    map with no record of its own under these words: the map of that country already made. A thing named
    with filler words is the model already made under the shorter name (canonical)."""
    try:
        name = canonical(name)
    except Exception:  # noqa: BLE001 - the name as asked
        pass
    try:
        d = json.loads(_path(name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except Exception:  # noqa: BLE001
        return _map_sibling(name)


def load(name: str) -> Optional[dict]:
    """A usable model of `name`: Claude's parts, a Meshy mesh, or both."""
    d = _record(name)
    return d if d and (d.get("parts") or (d.get("mesh") and _mesh_path(d["mesh"]).is_file())) else None


# Fields a Meshy model adds to a record; a new part model keeps them (and the other way round).
_MESH_FIELDS = ("mesh", "meshy", "meshy_error", "meshy_failed_at", "mesh_span", "person")


def save(name: str, model: dict) -> None:
    d = library_dir()
    d.mkdir(parents=True, exist_ok=True)
    old = _record(name) or {}
    keep = {k: old[k] for k in _MESH_FIELDS if k in old and k not in model}
    if "parts" not in model and old.get("parts"):
        keep.update({k: old[k] for k in ("parts", "meshes", "looks_like", "span", "motion") if k in old})
    tmp = _path(name).with_suffix(".tmp")
    tmp.write_text(json.dumps({**keep, **model, "asked": name, "made": time.time()}, indent=1), encoding="utf-8")
    tmp.replace(_path(name))


def library() -> list:
    """The models made so far: [{key, name, looks_like, parts, made}]."""
    out = []
    d = library_dir()
    if not d.is_dir():
        return out
    for f in sorted(d.glob("*.json")):
        if f.name.endswith(".mesh.json"):
            continue
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
            out.append({"key": f.stem, "name": m.get("asked") or m.get("name") or f.stem,
                        "looks_like": m.get("looks_like") or "", "parts": len(m.get("parts") or []),
                        "mesh": bool(m.get("mesh")), "made": m.get("made") or 0})
        except Exception:  # noqa: BLE001
            continue
    return out


def design_model(client, name: str, context: str = "", cancel=None) -> dict:
    """One Claude call designs `name` (and `context`: what the script says about it); the
    model is clamped, saved to the library and returned."""
    import explainer_video as xv
    user = (f"THE THING TO BUILD: {name}\n"
            + (f"WHAT THE SCRIPT SAYS ABOUT IT: {context[:1200]}\n" if context else "")
            + "Build it as one model. Reply with the JSON.")
    kwargs = dict(model=xv.MODEL, max_tokens=24000, system=SYSTEM,
                  messages=[{"role": "user", "content": user}], thinking={"type": "adaptive"},
                  output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}})
    res = xv._claude_stream(client, kwargs, None, cancel, None)
    if res.get("stop_reason") == "max_tokens":
        raise RuntimeError(f"The model of {name} was cut off. Try again.")
    model = clean_model(json.loads(res["text"]), name)
    if len(model["parts"]) < 3:
        raise RuntimeError(f"Claude made too few parts for {name}.")
    with _LOCK:
        save(name, model)
    model["usage"] = res.get("usage") or {}
    return model


def wanted(specs: list) -> dict:
    """{key: (name, context)} of the model objects in these scene specs."""
    out = {}
    for spec in specs or []:
        title = " ".join(x for x in (spec.get("kicker"), spec.get("title")) if x)
        for o in spec.get("objects") or []:
            if o.get("kind") == "model" and (o.get("text") or "").strip():
                k = key_of(o["text"])
                if k and k not in out:
                    out[k] = (o["text"].strip(), title)
    return out


# ---------------------------------------------------------------------------------------------
# Meshy (text to 3D). One task makes the mesh and paints it (ai_model latest + texture_model
# meshy-7, about 30 credits); the GLB is downloaded at once (Meshy deletes tasks after 3 days).

MESHY_API = "https://api.meshy.ai/openapi/v2"
MESHY_POLYCOUNT = 30000            # triangles after remeshing (Meshy's default): detail that still fits the page
MESHY_TEX_PX = 2048                # the base colour texture, longest side, as a JPEG (2026-12-03: details must read)
MESHY_NMAP_PX = 1024               # the normal map can be smaller
MESHY_WAIT = 20 * 60               # give up on one task after this
MESHY_THREADS = 4                  # Meshy's Pro plan runs 10 tasks at a time
MESHY_MAX_PER_BUILD = 40           # at most this many new Meshy models per build (every thing is a model in Model world)
MESHY_COOL = 24 * 3600             # a thing Meshy failed on is not tried again for a day (unless redone)
MESHY_CREDITS = 30
MAX_VERTS = 250000
MAX_TRIS = 300000
MAX_GLB = 120 * 1024 * 1024

# Where the Meshy key comes from; web_gui points this at its saved key (🔑 API Keys).
meshy_key: Callable[[], str] = lambda: (os.environ.get("MESHY_API_KEY") or "").strip()
# Image to 3D (user 2026-12-03: the text-to-3D models were "terrible"): Grok Imagine first
# draws a clean reference picture of the exact thing, then Meshy builds the model from it.
# Without an xAI key, text to 3D. web_gui points this at its saved Grok key.
xai_key: Callable[[], str] = lambda: (os.environ.get("XAI_API_KEY") or "").strip()
REF_IMAGE_MODEL = os.environ.get("GROK_REFERENCE_MODEL", "grok-imagine-image-2.0")
REF_IMAGE_FALLBACK = "grok-imagine-image-pro"


class MeshyError(RuntimeError):
    pass


def _mesh_path(key: str) -> Path:
    return library_dir() / f"{key_of(key)}.mesh.json"


# ---------------------------------------------------------------------------------------------
# People. A model whose name describes a person is made as a person (user, 2026-12-04, of a grey
# office block labelled "Dario Amodei": "if there is a specific person mentioned that is 3D you
# need to use a meshy person and put dario's face or characteristics e.g. glasses and brown hair on
# that person in 3D"). The thing prompts end "no people", so "a lab leader in a dark suit" came back
# as a dark building. A named person's model is named "Full Name: how they look"; the pictures are
# asked for by the look alone. The channel keeps each named person's look (people.json), so every
# scene and every video shows the same figure for the same person.
_PERSON = re.compile(
    r"\b(man|woman|person|boy|girl|child|kid|teenager|leader|founder|co-?founder|ceo|cto|cfo|executive|boss|chief|chairman|"
    r"president|senator|politician|minister|official|diplomat|regulator|researcher|scientist|engineer|developer|programmer|"
    r"coder|worker|employee|manager|analyst|investor|banker|trader|lawyer|judge|doctor|nurse|teacher|professor|student|"
    r"author|writer|journalist|reporter|podcaster|interviewer|host|presenter|speaker|artist|designer|farmer|soldier|"
    r"officer|pilot|driver|chef|athlete|runner|customer|shopper|businessman|businesswoman|entrepreneur|economist|"
    r"forecaster|whistleblower|guy|lady|gentleman)\b", re.I)
_NOT_PERSON = re.compile(
    r"\b(robot|android|humanoid|statue|figurine|mannequin|bust|portrait|photo|photograph|poster|badge|silhouette|"
    r"cut-?out|logo|building|tower|office|headquarters|campus)\b|['\u2019]s (?:desk|office|chair|house|car|laptop|phone)\b", re.I)
_NAMED = re.compile(r"^\s*([A-Z][\w.'\u2019-]*(?: [A-Z][\w.'\u2019-]*){0,3})\s*:\s*(\S.+)$", re.S)
PEOPLE_FILE = "people.json"
PERSON_METERS = 1.76                # how tall a person's model stands


def person_parts(name: str) -> tuple:
    """("Full Name", "how they look") of a model named "Full Name: how they look"; ("", name) else."""
    m = _NAMED.match(str(name or ""))
    if m and _person_head(m.group(2)):
        return m.group(1).strip(), " ".join(m.group(2).split())
    return "", str(name or "")


_HEAD_END = re.compile(r"\b(?:in|with|at|on|of|for|from|by|behind|beside|near|holding|wearing|carrying|reading|standing|"
                       r"sitting|looking|pointing|pressing|who|that)\b", re.I)


def _person_head(look: str) -> bool:
    """Is the thing itself a person? The noun the name leads with, before "in a suit", "with a ...", "at a
    podium": "a lab leader in a dark suit" is; "a coffee mug with the word BOSS", "a doctor's bag", "a
    student desk" and "a photo of a president" are not."""
    look = unlettered(str(look or ""))
    if _NOT_PERSON.search(look):
        return False
    head = _HEAD_END.split(look, 1)[0]
    words = re.findall(r"[A-Za-z][A-Za-z-]*(?:['\u2019]s)?", head)
    return bool(words) and bool(_PERSON.fullmatch(words[-1]))


def is_person(name: str) -> bool:
    """Does this model's name describe a person (not a robot, a statue, a building, a person's desk)?"""
    who, look = person_parts(name)
    return bool(who) or _person_head(look)


# 👥 A group of people is people (user, 2026-12-19: "the Tesla team 3D object is weird - it should be a team of
# people"). "a small group of three engineers in black work jackets" leads with "group", so it was asked for as
# "a single object ... no people" and a black equipment cabinet came back. A group, team or crew of people, or a
# counted lot of them ("three engineers"), is asked for as people standing together.
_GROUP = re.compile(r"\b(?:group|team|crew|crowd|pair|couple|trio|row|line|panel|committee|board|bunch|band|squad|staff|"
                    r"handful|gathering|audience|family)\s+of\s+(.+)$", re.I)
_COUNTED = re.compile(r"^\s*(?:a |an |the )?(?:two|three|four|five|six|seven|eight|several|some|many|a few|\d+)\s+(.+)$", re.I)
_PLURALS = {"men": "man", "women": "woman", "people": "person", "children": "child", "kids": "kid", "businessmen": "businessman",
            "businesswomen": "businesswoman", "gentlemen": "gentleman", "ladies": "lady", "staff": "worker"}


def is_group(name: str) -> bool:
    """Does this model's name describe several people together (a team, a group, "three engineers")?"""
    look = unlettered(person_parts(str(name or ""))[1])
    if _NOT_PERSON.search(look):
        return False
    m = _GROUP.search(look) or _COUNTED.match(look)
    if not m:
        return False
    head = _HEAD_END.split(m.group(1), 1)[0]
    words = re.findall(r"[A-Za-z][A-Za-z-]*", head)
    if not words:
        return False
    last = words[-1].lower()
    one = _PLURALS.get(last) or (last[:-1] if last.endswith("s") else "")
    return bool(one) and bool(_PERSON.fullmatch(one))


def group_prompt(name: str) -> str:
    """The reference picture of a group of people: all of them whole, upright, close together, from the front."""
    who = unlettered(person_parts(name)[1])
    return (f"A photorealistic full-body picture of {who}. Real-looking people standing close together side by side in "
            "one tight row, shoulders almost touching, each upright and relaxed with the arms down at the sides and "
            "the hands empty, all facing the viewer with calm, interested faces. Every person is whole in the frame "
            "from the top of the head to the soles of the shoes, the group centred, seen straight from the front at "
            "eye level, with space around them. True human proportions, natural skin, hair and fabric. A plain pure "
            "white background, soft even studio light, no cast shadow. Only these people: no ground, no props, no "
            "machine, nothing in the hands, no text, no logos, no watermark.")[:1400]


def person_prompt(name: str) -> str:
    """The reference picture of a person: whole, upright, from the front, alone (as the audience's)."""
    return audience_prompt(unlettered(person_parts(name)[1]))


def _people_path() -> Path:
    return _channel_root() / PEOPLE_FILE


def people() -> dict:
    """{name in lower case: {"name", "look"}}: the named people the channel has a look for."""
    try:
        raw = json.loads(_people_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k).lower(): v for k, v in (raw or {}).items()
            if isinstance(v, dict) and str(v.get("name") or "").strip() and str(v.get("look") or "").strip()}


def save_person(name: str, look: str, replace: bool = False) -> bool:
    """Keep how a named person looks (the first look given stays, unless `replace`)."""
    name, look = " ".join(str(name or "").split()), " ".join(str(look or "").split())
    if not name or not look or not is_person(f"{name}: {look}"):
        return False
    with _LOCK:
        got = people()
        if name.lower() in got and not replace:
            return False
        got[name.lower()] = {"name": name, "look": look[:300]}
        path = _people_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(got, indent=1, ensure_ascii=False), encoding="utf-8")
    return True


def person_text(label: str) -> str:
    """The model name ("Full Name: look") of the person a label names: their full name, or a family or
    first name that only one of the channel's people has ("Amodei", "Dario"). "" when none."""
    words = re.findall(r"[A-Za-z][\w'\u2019-]*", str(label or ""))
    if not words or len(words) > 4:
        return ""
    got = people()
    hit = got.get(" ".join(words).lower())
    if not hit:
        tokens = {w.lower() for w in words}
        some = [v for v in got.values() if tokens & {t.lower() for t in v["name"].split()}]
        hit = some[0] if len(some) == 1 else None
    return f'{hit["name"]}: {hit["look"]}' if hit else ""


def person_ok(rec: Optional[dict]) -> bool:
    """Is this library record a person's model made AS a person (not the thing prompts' guess)?"""
    return bool(rec and rec.get("person") and rec.get("mesh") and _mesh_path(rec["mesh"]).is_file())


def person_standin(name: str) -> Optional[dict]:
    """Until a person's own model is made: one of the channel's grown-up watchers stands in (the same
    one for the same name), so a person is never shown as whatever else the library has."""
    grown = [a for a in audience() if a["span"] >= 1.5]
    if not grown:
        return None
    # A man stands in for a man and a woman for a woman, where the look says which.
    look = person_parts(name)[1].lower()
    want = "woman" if re.search(r"\b(woman|lady|girl)\b", look) else "man" if re.search(r"\b(man|guy|gentleman|boy)\b", look) else ""
    same = [a for a in grown if want and re.search(rf"\b{want}\b", AUDIENCE[a["n"]][1].lower())]
    grown = same or grown
    a = grown[sum(ord(c) for c in key_of(name)) % len(grown)]
    return {"name": name, "mesh": a["mesh"], "mesh_span": stage_span(1.75), "span": stage_span(1.75),
            "motion": "none", "looks_like": "", "standin": True}


def meshy_prompt(name: str, context: str = "") -> str:
    """What Meshy is asked to make: the thing itself, true to life, alone, no words."""
    if is_person(name):
        return (f"{unlettered(person_parts(name)[1])}. A realistic full-body 3D figure of this one person, standing "
                "upright and relaxed with both arms at the sides, true human proportions, natural skin, hair and "
                "clothes. No ground, base, stand, background, props, text or logos.")[:800]
    p = (f"{name}. An accurate, realistic 3D model of this exact real-world thing: its true shape, "
         "proportions, materials and colours, every signature detail, standing upright on its own. "
         "No ground, base, stand, background, people, text or logos.")
    return p[:800]


def _meshy_http():
    import requests
    return requests


def _meshy_fail(resp, what: str) -> MeshyError:
    code = getattr(resp, "status_code", 0)
    try:
        body = resp.json()
    except Exception:  # noqa: BLE001
        body = {}
    msg = str((body or {}).get("message") or (body or {}).get("error") or "")[:200]
    plain = {401: "Meshy refused the key (401). Check the Meshy key in 🔑 API Keys.",
             402: "Meshy is out of credits (402). Top up at meshy.ai.",
             403: "Meshy's moderation blocked this request (403).",
             429: "Meshy is busy (429: too many tasks at once). Try again in a minute."}.get(code)
    return MeshyError(plain or f"Meshy {what} failed ({code}){': ' + msg if msg else ''}")


_QUOTED = re.compile(r'\s*(?:(?:with (?:the|a) (?:headline|title|words?|text|label)|titled|reading|labell?ed|showing|displaying|'
                     r'marked|that (?:says|reads)|saying)\s*)?["\u201c][^"\u201d]{0,60}["\u201d]'
                     r'(?:\s+in (?:large|big|bold|small|clear|red|black|white)[a-z ,]*?(?:digits|letters|type|text|print))?')


def unlettered(name: str) -> str:
    """The thing without the words it was asked to carry: the picture maker and Meshy cannot spell
    (user, 2026-12-04: "make sure no videos have incorrectly rendered letters"), so no model is ever
    made with lettering. The app typesets words itself (explainer_scenes3d.typeset)."""
    return re.sub(r"\s{2,}", " ", _QUOTED.sub("", name or "")).strip(" ,") or (name or "").strip()


# 🚗 Real products look like the real ones (user, 2026-12-19: "the cybercab and any tesla cars need to really look
# like them"). The picture maker was asked for "a single Tesla Cybercab" and nothing more, and a generic car came
# back as often as not. A thing named after a real product is asked for as that product, with the shapes that make
# it the one a viewer knows. The drawn cartoon uses the same notes (explainer_toondraw.shot_prompt).
REAL_THINGS = (
    (r"\bcyber\s?cab\b|\brobo\s?taxi\b", "Tesla Cybercab",
     "a low, sleek two-seat robotaxi coupe with two butterfly doors, a smooth matte champagne-gold body, a fastback "
     "tail with no rear window, a thin full-width light bar across the nose and across the tail, large flat "
     "disc-covered wheels, and no steering wheel or pedals inside"),
    (r"\bcyber\s?truck\b", "Tesla Cybertruck",
     "an angular pickup made of flat brushed stainless steel panels with sharp creases, one straight line from the "
     "nose up to a pointed roof peak and down to the tail, a thin full-width light bar across the flat nose, a "
     "covered sloping bed and large black wheel arches"),
    (r"\bmodel\s?y\b", "Tesla Model Y",
     "a compact electric crossover with a smooth nose that has no grille, slim headlights, a tall arched roofline "
     "that falls to a short tail, flush door handles, a black glass roof and a clean body with no chrome"),
    (r"\bmodel\s?3\b", "Tesla Model 3",
     "a low compact electric sedan with a smooth nose that has no grille, slim headlights, a curved glass roof, "
     "flush door handles and a short tail"),
    (r"\bmodel\s?s\b", "Tesla Model S",
     "a long, low electric liftback sedan with a smooth nose that has no grille, a sweeping fastback roofline and "
     "flush door handles"),
    (r"\bmodel\s?x\b", "Tesla Model X",
     "a large electric SUV with a smooth nose that has no grille, a huge windscreen that runs up into the roof, "
     "and two rear falcon-wing doors hinged at the roof"),
    (r"\btesla semi\b", "Tesla Semi",
     "an electric truck tractor with a tall smooth bullet-shaped cab, a central driving seat behind a big curved "
     "windscreen, and smooth covered sides"),
    (r"\boptimus\b", "Tesla Optimus",
     "a slim human-sized humanoid robot with a white and black body, visible joints, slender hands with five "
     "fingers, and a smooth glossy black visor for a face"),
    (r"\bstarship\b", "SpaceX Starship",
     "a very tall polished stainless steel rocket: a smooth cylinder with a rounded nose cone, two small flaps "
     "near the nose and two larger flaps near the base"),
    (r"\btesla\b.*\b(?:car|sedan|suv|vehicle|ev)\b|\b(?:car|sedan|suv|vehicle|ev)\b.*\btesla\b", "Tesla car",
     "a Tesla electric car as they really are: a smooth nose with no grille, slim headlights, an arched glass "
     "roof, flush door handles and a clean body with no chrome"),
)


def real_things(text: str) -> list:
    """[(the product's real name, the shapes that make it that product)] for the real products `text` names."""
    low, out = str(text or "").lower(), []
    for rx, name, look in REAL_THINGS:
        if re.search(rx, low) and not (name == "Tesla car" and out):
            out.append((name, look))
    return out


def reference_prompt(name: str, context: str = "") -> str:
    if is_person(name):                     # (a person is never asked for as "one object, no people")
        return person_prompt(name)
    if is_group(name):                      # 👥 (nor is a team of people)
        return group_prompt(name)
    real = real_things(name)
    if real:
        colour = re.search(r"\b(white|black|red|blue|silver|grey|gray|gold|yellow|green)\b", name.lower())
        return (f"The real {real[0][0]}, exactly as the production vehicle or machine looks, so that anyone who knows it "
                f"sees at once which one it is: {real[0][1]}"
                + (f", in {colour.group(1)}" if colour and real[0][0] != "Tesla Cybercab" else "") + ". "
                "Its true proportions and every signature shape, not a generic lookalike. Shown whole as a high-end 3D "
                "product render: the entire object centred in the frame with a little space around it, level on its "
                "wheels or standing upright, seen from the front at a slight three-quarter angle with the camera at "
                "the object's mid-height, never tilted or diagonal. A plain pure white background, soft even studio "
                "light. Only this one object: no ground, no stand, no people, no badge, no logos, no watermark. "
                "No text, letters, numbers or writing anywhere on it.")
    # Upright matters: Meshy keeps the pose of the picture (a Starship drawn on a diagonal came
    # out lying on its side, 2026-12-03).
    return (f"A single {unlettered(name)}, shown whole as a high-end 3D product render: the entire object centred in "
            "the frame with a little space around it, standing upright in its natural resting position "
            "(a rocket or a tower stands straight up and down, a vehicle sits level on its wheels, a building "
            "stands on its footprint), seen from the front at a slight three-quarter angle with the camera "
            "at the object's mid-height, never tilted or diagonal. A plain pure white background, soft even "
            "studio light, true-to-life shape, proportions, materials and colours, every signature detail "
            "sharp. Only this one object: no ground, no stand, no people, no logos, no watermark. "
            "No text, letters, numbers or writing anywhere on it: every page, screen, sign and label on it is blank.")


def reference_image(name: str, context: str = "", key: str = "", client=None, prompt: str = "") -> bytes:
    """Grok Imagine's reference picture of `name` (PNG or JPEG bytes) for image to 3D.
    `prompt`: the whole picture prompt, when the thing is not an object (a person)."""
    key = (key or xai_key() or "").strip()
    if client is None:
        if not key:
            raise MeshyError("No xAI key for the reference picture.")
        from xai_sdk import Client
        client = Client(api_key=key)
    last = None
    for model in dict.fromkeys([REF_IMAGE_MODEL, REF_IMAGE_FALLBACK]):
        try:
            resp = client.image.sample(prompt=prompt or reference_prompt(name, context), model=model,
                                       image_format="base64", aspect_ratio="1:1", resolution="2k")
            data = resp.image
            if isinstance(data, str):
                data = base64.b64decode(data.split(",", 1)[-1])
            if data:
                return data
        except Exception as e:  # noqa: BLE001
            last = e
            if "moderation" in str(e).lower():
                break
    raise MeshyError(f"Grok could not draw the reference picture: {str(last)[:160]}")


def _image_uri(raw: bytes, px: int = 1536) -> str:
    """A JPEG data URI of a picture (at most `px` on its longest side), for Meshy."""
    from PIL import Image
    im = Image.open(io.BytesIO(raw))
    im.load()
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    if max(im.size) > px:
        im.thumbnail((px, px), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def meshy_image_task(key: str, image_uri: str, http=None) -> str:
    """Start one image-to-3D task (mesh + PBR texture). Returns its id."""
    http = http or _meshy_http()
    body = {"image_url": image_uri, "ai_model": "latest", "should_remesh": True, "topology": "triangle",
            "target_polycount": MESHY_POLYCOUNT, "should_texture": True, "texture_model": "meshy-7",
            "enable_pbr": True, "texture_resolution": "2k", "target_formats": ["glb"]}
    r = http.post(f"{MESHY_API}/image-to-3d", json=body, timeout=90,
                  headers={"Authorization": f"Bearer {key}"})
    if r.status_code not in (200, 201, 202):
        raise _meshy_fail(r, "start")
    d = r.json() or {}
    tid = d.get("id") or d.get("result")
    if not tid:
        raise MeshyError("Meshy did not return a task id.")
    return str(tid)


def meshy_task(key: str, name: str, context: str = "", http=None) -> str:
    """Start one text-to-3D task (mesh + texture). Returns its id."""
    http = http or _meshy_http()
    body = {"prompt": meshy_prompt(name, context), "ai_model": "latest",
            "should_remesh": True, "topology": "triangle", "target_polycount": MESHY_POLYCOUNT,
            "should_texture": True, "texture_model": "meshy-7", "enable_pbr": False,
            "target_formats": ["glb"]}
    r = http.post(f"{MESHY_API}/text-to-3d", json=body, timeout=60,
                  headers={"Authorization": f"Bearer {key}"})
    if r.status_code not in (200, 201, 202):
        raise _meshy_fail(r, "start")
    d = r.json() or {}
    tid = d.get("id") or d.get("result")
    if not tid:
        raise MeshyError("Meshy did not return a task id.")
    return str(tid)


def meshy_wait(key: str, task_id: str, cancel=None, progress: Callable = lambda pct: None,
               http=None, sleep=time.sleep, wait: float = MESHY_WAIT) -> dict:
    """Poll the task until it succeeds (returns it) or fails (raises)."""
    http = http or _meshy_http()
    t_end = time.time() + wait
    while True:
        if cancel is not None and cancel.is_set():
            raise MeshyError("Stopped.")
        r = http.get(f"{MESHY_API}/tasks/{task_id}", timeout=60, headers={"Authorization": f"Bearer {key}"})
        if r.status_code == 429:
            d = {}
        elif r.status_code != 200:
            raise _meshy_fail(r, "status")
        else:
            d = r.json() or {}
        st = str(d.get("status") or "")
        if st == "SUCCEEDED":
            return d
        if st in ("FAILED", "CANCELED"):
            err = d.get("task_error") or {}
            raise MeshyError(f"Meshy could not make it: {str(err.get('message') or st)[:200]}")
        if d:
            try:
                progress(int(d.get("progress") or 0))
            except Exception:  # noqa: BLE001
                pass
        if time.time() > t_end:
            raise MeshyError(f"Meshy took longer than {int(wait // 60)} minutes.")
        try:
            pause = float((getattr(r, "headers", None) or {}).get("Retry-After") or 5)
        except (TypeError, ValueError):
            pause = 5.0
        sleep(max(2.0, min(30.0, pause)))


def meshy_make(name: str, context: str = "", key: str = "", cancel=None,
               progress: Callable = lambda pct: None, http=None, sleep=time.sleep,
               image: Optional[bytes] = None, mode: str = "") -> dict:
    """Meshy makes `name`; the GLB is downloaded, converted and saved to the library.
    mode "image": from a reference picture (`image`, else Grok draws one); "text": from
    the name; "" (default): image when there is an xAI key, else text. If the picture
    cannot be drawn, text. Returns the library record."""
    key = (key or meshy_key() or "").strip()
    if not key:
        raise MeshyError("No Meshy key. Add it in 🔑 API Keys.")
    http = http or _meshy_http()
    k = key_of(name)
    lib = library_dir()
    lib.mkdir(parents=True, exist_ok=True)
    how = mode or ("image" if (image is not None or xai_key()) else "text")
    ref_note = ""
    if how == "image" and image is None:
        try:
            image = reference_image(name, context)
        except Exception as e:  # noqa: BLE001 - text to 3D instead
            ref_note = str(e)[:160]
            how = "text"
    if how == "image":
        uri = _image_uri(image)
        (lib / f"{k}.ref.jpg").write_bytes(base64.b64decode(uri.split(",", 1)[1]))
        tid = meshy_image_task(key, uri, http)
    else:
        tid = meshy_task(key, name, context, http)
    task = meshy_wait(key, tid, cancel, progress, http, sleep)
    out = task.get("output") or task
    url = ((out.get("model_urls") or {}).get("glb") or "")
    if not url.startswith("https://"):
        raise MeshyError("Meshy's task has no GLB file.")
    r = http.get(url, timeout=180)
    if r.status_code != 200:
        raise MeshyError(f"Downloading the model failed ({r.status_code}).")
    glb = r.content
    if len(glb) > MAX_GLB:
        raise MeshyError("Meshy's model file is too large.")
    mesh = glb_to_mesh(glb)
    (lib / f"{k}.glb").write_bytes(glb)
    tmp = _mesh_path(k).with_suffix(".tmp")
    tmp.write_text(json.dumps(mesh, separators=(",", ":")), encoding="utf-8")
    tmp.replace(_mesh_path(k))
    old = _record(name) or {}
    rec = {"name": old.get("name") or name, "mesh": k, "mesh_span": mesh_span(mesh),
           "meshy": {"task": tid, "credits": task.get("consumed_credits"), "tris": mesh["tris"],
                     "verts": mesh["verts"], "bytes": len(glb), "from": how,
                     **({"ref_error": ref_note} if ref_note else {})},
           "meshy_error": "", "meshy_failed_at": 0,
           "person": bool(is_person(name))}            # (made with the person prompts: see person_ok)
    if not old.get("parts"):
        rec.update({"looks_like": "", "span": rec["mesh_span"], "motion": "none"})
    with _LOCK:
        save(name, rec)
    return _record(name) or rec


def mesh_span(mesh: dict) -> float:
    """How big a Meshy model stands when no part model says (its largest side, stage units):
    tall and thin (a rocket, a tower) 2.6; long and low (a vehicle) 2.0; else 1.6."""
    b = mesh.get("box") or [0, 0, 0, 1, 1, 1]
    w, h, d = (max(1e-6, b[3] - b[0]), max(1e-6, b[4] - b[1]), max(1e-6, b[5] - b[2]))
    if h > 2.2 * max(w, d):
        return 2.6
    if max(w, d) > 1.8 * h:
        return 2.0
    return 1.6


# --- GLB to the page's compact mesh -----------------------------------------------------------
# Plain Python (no numpy in the venv): the scene graph's transforms are baked in, positions are
# 16-bit over the model's box, normals 8-bit, UVs 16-bit over their own box, indices 16- or
# 32-bit; the base colour texture is re-encoded as a JPEG data URI.

_COMP = {5120: ("b", 1, 127.0), 5121: ("B", 1, 255.0), 5122: ("h", 2, 32767.0),
         5123: ("H", 2, 65535.0), 5125: ("I", 4, 0.0), 5126: ("f", 4, 0.0)}
_NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT2": 4, "MAT3": 9, "MAT4": 16}


def _glb_parts(data: bytes):
    if len(data) < 20:
        raise MeshyError("Not a GLB file.")
    magic, version, _ = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2:
        raise MeshyError("Not a glTF 2 binary (GLB) file.")
    off, js, binb = 12, None, b""
    while off + 8 <= len(data):
        clen, ctype = struct.unpack_from("<I4s", data, off)
        chunk = data[off + 8: off + 8 + clen]
        if ctype == b"JSON":
            js = json.loads(chunk.decode("utf-8"))
        elif ctype == b"BIN\x00" and not binb:
            binb = chunk
        off += 8 + clen                                  # chunk lengths include their padding
    if not isinstance(js, dict):
        raise MeshyError("The GLB file has no scene description.")
    return js, binb


def _view(g: dict, binb: bytes, idx: int) -> tuple:
    bv = g["bufferViews"][idx]
    if int(bv.get("buffer", 0)) != 0:
        raise MeshyError("The GLB file refers to outside data.")
    return bv, int(bv.get("byteOffset", 0))


def _accessor(g: dict, binb: bytes, idx: int) -> tuple:
    """(flat values, components per element, count) of accessor `idx`, normalized ints as floats."""
    a = g["accessors"][idx]
    if a.get("sparse"):
        raise MeshyError("Sparse accessors are not supported.")
    fmt, size, scale = _COMP[int(a["componentType"])]
    n, count = _NCOMP[a["type"]], int(a["count"])
    if a.get("bufferView") is None:
        return [0.0] * (n * count), n, count
    bv, base = _view(g, binb, int(a["bufferView"]))
    base += int(a.get("byteOffset", 0))
    stride = int(bv.get("byteStride") or 0) or size * n
    if stride == size * n:
        end = base + count * n * size
        if end > len(binb):
            raise MeshyError("The GLB file is cut short.")
        vals = list(struct.unpack_from(f"<{count * n}{fmt}", binb, base))
    else:
        if base + (count - 1) * stride + n * size > len(binb):
            raise MeshyError("The GLB file is cut short.")
        one = struct.Struct(f"<{n}{fmt}")
        vals = []
        for k in range(count):
            vals.extend(one.unpack_from(binb, base + k * stride))
    if a.get("normalized") and scale:
        vals = [max(-1.0, v / scale) for v in vals]
    return vals, n, count


def _mat_mul(a: list, b: list) -> list:
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def _node_matrix(node: dict) -> list:
    m = node.get("matrix")
    if isinstance(m, list) and len(m) == 16:           # column-major
        return [[float(m[c * 4 + r]) for c in range(4)] for r in range(4)]
    tx, ty, tz = (node.get("translation") or [0, 0, 0])[:3]
    qx, qy, qz, qw = (node.get("rotation") or [0, 0, 0, 1])[:4]
    sx, sy, sz = (node.get("scale") or [1, 1, 1])[:3]
    r = [[1 - 2 * (qy * qy + qz * qz), 2 * (qx * qy - qz * qw), 2 * (qx * qz + qy * qw)],
         [2 * (qx * qy + qz * qw), 1 - 2 * (qx * qx + qz * qz), 2 * (qy * qz - qx * qw)],
         [2 * (qx * qz - qy * qw), 2 * (qy * qz + qx * qw), 1 - 2 * (qx * qx + qy * qy)]]
    return [[r[0][0] * sx, r[0][1] * sy, r[0][2] * sz, tx],
            [r[1][0] * sx, r[1][1] * sy, r[1][2] * sz, ty],
            [r[2][0] * sx, r[2][1] * sy, r[2][2] * sz, tz],
            [0.0, 0.0, 0.0, 1.0]]


_ID4 = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def _mesh_nodes(g: dict) -> list:
    """[(mesh index, world matrix)] for every node with a mesh in the default scene."""
    nodes = g.get("nodes") or []
    scenes = g.get("scenes") or []
    if scenes:
        roots = scenes[int(g.get("scene", 0) or 0)].get("nodes") or []
    else:
        kids = {c for n in nodes for c in (n.get("children") or [])}
        roots = [i for i in range(len(nodes)) if i not in kids]
    out, seen = [], set()

    def walk(i, parent, depth):
        if i in seen or depth > 64 or not (0 <= i < len(nodes)):
            return
        seen.add(i)
        m = _mat_mul(parent, _node_matrix(nodes[i]))
        if nodes[i].get("mesh") is not None:
            out.append((int(nodes[i]["mesh"]), m))
        for c in nodes[i].get("children") or []:
            walk(int(c), m, depth + 1)
    for r0 in roots:
        walk(int(r0), _ID4, 0)
    if not out and g.get("meshes"):
        out = [(0, _ID4)]
    return out


def _image_bytes(g: dict, binb: bytes, tex_index) -> Optional[bytes]:
    try:
        t = (g.get("textures") or [])[int(tex_index)]
        src = t.get("source")
        if src is None:
            for ext in (t.get("extensions") or {}).values():
                if isinstance(ext, dict) and ext.get("source") is not None:
                    src = ext["source"]
                    break
        img = (g.get("images") or [])[int(src)]
        if img.get("bufferView") is None:
            return None                                   # an outside file: not followed
        bv, base = _view(g, binb, int(img["bufferView"]))
        return binb[base: base + int(bv["byteLength"])]
    except Exception:  # noqa: BLE001
        return None


def _jpeg_uri(raw: bytes, px: int) -> str:
    from PIL import Image
    im = Image.open(io.BytesIO(raw))
    im.load()
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (200, 200, 200))
        bg.paste(im, mask=im.split()[-1])
        im = bg
    else:
        im = im.convert("RGB")
    if max(im.size) > px:
        im.thumbnail((px, px), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=86, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def _b64(kind: str, values) -> str:
    a = array.array(kind, values)
    if sys.byteorder != "little":
        a.byteswap()
    return base64.b64encode(a.tobytes()).decode("ascii")


def _hex(rgb) -> str:
    def ch(v):          # linear factor -> sRGB byte
        v = max(0.0, min(1.0, float(v)))
        return int(round(255 * (v ** (1 / 2.2))))
    return "#%02x%02x%02x" % tuple(ch(v) for v in (list(rgb) + [1, 1, 1])[:3])


def glb_to_mesh(data: bytes, tex_px: int = MESHY_TEX_PX) -> dict:
    """A GLB as {"v", "box", "verts", "tris", "prims": [...]} for scene3d.js (buildMesh)."""
    g, binb = _glb_parts(data)
    used = set(g.get("extensionsRequired") or [])
    if used & {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_mesh_quantization"}:
        raise MeshyError("The model is compressed in a way this app does not read yet.")
    raw = []
    nverts = ntris = 0
    for mi, m in _mesh_nodes(g):
        mesh = (g.get("meshes") or [])[mi]
        n3 = [[m[r][c] for c in range(3)] for r in range(3)]
        for prim in mesh.get("primitives") or []:
            if int(prim.get("mode", 4)) != 4:
                continue
            at = prim.get("attributes") or {}
            if at.get("POSITION") is None:
                continue
            pos, _, count = _accessor(g, binb, int(at["POSITION"]))
            nverts += count
            if nverts > MAX_VERTS:
                raise MeshyError("The model is too detailed to put in a video page.")
            wp = []
            for k in range(count):
                x, y, z = pos[3 * k: 3 * k + 3]
                wp += [m[0][0] * x + m[0][1] * y + m[0][2] * z + m[0][3],
                       m[1][0] * x + m[1][1] * y + m[1][2] * z + m[1][3],
                       m[2][0] * x + m[2][1] * y + m[2][2] * z + m[2][3]]
            nrm = None
            if at.get("NORMAL") is not None:
                nv, _, _ = _accessor(g, binb, int(at["NORMAL"]))
                nrm = []
                for k in range(count):
                    x, y, z = nv[3 * k: 3 * k + 3]
                    a = n3[0][0] * x + n3[0][1] * y + n3[0][2] * z
                    b = n3[1][0] * x + n3[1][1] * y + n3[1][2] * z
                    c = n3[2][0] * x + n3[2][1] * y + n3[2][2] * z
                    ln = math.sqrt(a * a + b * b + c * c) or 1.0
                    nrm += [a / ln, b / ln, c / ln]
            uv = None
            if at.get("TEXCOORD_0") is not None:
                uv, _, _ = _accessor(g, binb, int(at["TEXCOORD_0"]))
            if prim.get("indices") is not None:
                idx, _, icount = _accessor(g, binb, int(prim["indices"]))
                idx = [int(i) for i in idx]
            else:
                idx, icount = list(range(count)), count
            icount -= icount % 3
            idx = idx[:icount]
            if idx and (max(idx) >= count or min(idx) < 0):
                raise MeshyError("The model's triangles point past its vertices.")
            ntris += icount // 3
            if ntris > MAX_TRIS:
                raise MeshyError("The model is too detailed to put in a video page.")
            mat = {}
            if prim.get("material") is not None:
                mat = (g.get("materials") or [])[int(prim["material"])] or {}
            pbr = mat.get("pbrMetallicRoughness") or {}
            tex = nmap = None
            if uv is not None and (pbr.get("baseColorTexture") or {}).get("index") is not None:
                rawimg = _image_bytes(g, binb, pbr["baseColorTexture"]["index"])
                if rawimg:
                    try:
                        tex = _jpeg_uri(rawimg, tex_px)
                    except Exception:  # noqa: BLE001 - an unreadable texture: the plain colour
                        tex = None
            if tex and (mat.get("normalTexture") or {}).get("index") is not None:
                rawn = _image_bytes(g, binb, mat["normalTexture"]["index"])
                if rawn:
                    try:
                        nmap = _jpeg_uri(rawn, min(tex_px, MESHY_NMAP_PX))
                    except Exception:  # noqa: BLE001
                        nmap = None
            raw.append({"pos": wp, "nrm": nrm, "uv": uv if tex else None, "idx": idx, "n": count,
                        "tex": tex, "nmap": nmap, "color": _hex(pbr.get("baseColorFactor") or [1, 1, 1]),
                        "metal": round(min(0.3, float(pbr.get("metallicFactor", 0) or 0)), 3),
                        "rough": round(max(0.45, float(pbr.get("roughnessFactor", 1) or 1)), 3),
                        "two": bool(mat.get("doubleSided"))})
    if not raw or not ntris:
        raise MeshyError("The model has no triangles.")
    lo = [min(min(p["pos"][i::3]) for p in raw) for i in range(3)]
    hi = [max(max(p["pos"][i::3]) for p in raw) for i in range(3)]
    ext = [max(1e-9, hi[i] - lo[i]) for i in range(3)]
    prims = []
    for p in raw:
        q = [int(round((p["pos"][k] - lo[k % 3]) / ext[k % 3] * 65534)) - 32767 for k in range(len(p["pos"]))]
        out = {"n": p["n"], "pos": _b64("h", q), "i32": p["n"] > 65535,
               "idx": _b64("I" if p["n"] > 65535 else "H", p["idx"]),
               "color": p["color"], "metal": p["metal"], "rough": p["rough"], "two": p["two"]}
        if p["nrm"] is not None:
            out["nrm"] = _b64("b", [max(-127, min(127, int(round(v * 127)))) for v in p["nrm"]])
        if p["uv"] is not None and p["tex"]:
            us, vs = p["uv"][0::2], p["uv"][1::2]
            ub = [min(us), min(vs), max(us), max(vs)]
            ue = [max(1e-9, ub[2] - ub[0]), max(1e-9, ub[3] - ub[1])]
            out["uv"] = _b64("H", [int(round((p["uv"][k] - ub[k % 2]) / ue[k % 2] * 65535)) for k in range(len(p["uv"]))])
            out["uvbox"] = [round(v, 6) for v in ub]
            out["tex"] = p["tex"]
            if p.get("nmap") and p["nrm"] is not None:
                out["nmap"] = p["nmap"]
        prims.append(out)
    return {"v": 1, "box": [round(v, 6) for v in lo + hi], "verts": nverts, "tris": ntris, "prims": prims}


def mesh_data(key: str) -> Optional[dict]:
    try:
        d = json.loads(_mesh_path(key).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("prims") else None
    except Exception:  # noqa: BLE001
        return None


def page_meshes(scenes: list) -> dict:
    """{key: mesh} for the Meshy models the page's 3D scenes stand (each once)."""
    out = {}
    for sc in scenes or []:
        for o in sc.get("objects") or []:
            k = ((o.get("model") or {}).get("mesh") or "") if isinstance(o.get("model"), dict) else ""
            if k and k not in out:
                m = mesh_data(k)
                if m:
                    out[k] = m
    return out


# ---- The people who watch the movie screen (user, 2026-12-04, of people built from simple
# shapes: "the people are still not realistic enough"; then: "use meshey to render the people as
# they don't look good"). Six people, made once by Meshy from a Grok picture each and kept in the
# channel's library: every video's movie screen has the same six stand at its sides. Their
# textures are packed smaller than a scene thing's: on screen a person is about 450 pixels tall.
AUDIENCE = (
    ("screen audience 1", "a woman in her thirties with shoulder-length auburn hair, wearing a cream knit sweater, "
                          "dark blue jeans and white sneakers, with a brown leather bag on a strap across her body"),
    ("screen audience 2", "a tall man in his fifties with short grey hair, wearing a navy bomber jacket, grey chinos "
                          "and brown leather shoes"),
    ("screen audience 3", "a young man wearing a dark blue beanie, a rust-orange hoodie, black jeans and black sneakers"),
    ("screen audience 4", "a ten-year-old girl with black hair in a ponytail, wearing a mustard-yellow sweater, "
                          "dark jeans and sneakers"),
    ("screen audience 5", "a man in his forties with short brown hair, wearing an olive-green overcoat, khaki trousers "
                          "and brown boots"),
    ("screen audience 6", "a young woman with her brown hair in a bun, wearing a burgundy t-shirt, blue jeans and "
                          "white sneakers, with a grey backpack on her back"),
)
AUDIENCE_TEX_PX = 1024
AUDIENCE_HEIGHTS = (1.68, 1.84, 1.76, 1.16, 1.78, 1.66)       # how tall each stands, in the screen scene's units


def audience_prompt(who: str) -> str:
    """The reference picture of one person: whole, upright, from the front, alone."""
    return (f"A photorealistic full-body picture of {who}. One real-looking person, standing upright and relaxed, "
            "both arms hanging down at the sides with the hands empty and open, feet a little apart, the head "
            "level, looking straight ahead with a calm, interested face. The whole person is in the frame from "
            "the top of the head to the soles of the shoes, centred, seen straight from the front at eye level, "
            "with space around them. True human proportions, natural skin, hair and fabric, everyday clothes. "
            "A plain pure white background, soft even studio light, no cast shadow. Only this one person: no "
            "ground, no props, nothing in the hands, no text, no logos, no watermark.")[:1400]


def audience() -> list:
    """The watchers that are in the library now: [{mesh, span, n}] in their own order (some or none)."""
    out = []
    for n, ((name, _who), tall) in enumerate(zip(AUDIENCE, AUDIENCE_HEIGHTS)):
        k = key_of(name)
        if _mesh_path(k).is_file():
            out.append({"mesh": k, "span": tall, "n": n})          # n: which of the six (their spot at the screen)
    return out


def audience_meshes() -> dict:
    """{key: mesh} of the watchers that are in the library."""
    out = {}
    for a in audience():
        m = mesh_data(a["mesh"])
        if m:
            out[a["mesh"]] = m
    return out


def _make_set(todo: list, mark: str, tex_px: int, log: Callable) -> list:
    """Meshy makes each (name, picture prompt) of `todo` from a Grok picture, a few at a time, and
    packs it for the page with a texture of `tex_px`. Returns [{name, ok, error}]."""
    from concurrent.futures import ThreadPoolExecutor

    def one(item):
        name, prompt = item
        try:
            log(f"{mark} {name}: Grok draws the reference picture")
            pic = reference_image(name, prompt=prompt)
            log(f"{mark} {name}: Meshy makes the model")
            rec = meshy_make(name, image=pic, mode="image")
            # Packed again with a smaller texture (the GLB stays in the library at full size).
            k = key_of(name)
            glb = library_dir() / f"{k}.glb"
            if glb.is_file():
                mesh = glb_to_mesh(glb.read_bytes(), tex_px=tex_px)
                tmp = _mesh_path(k).with_suffix(".tmp")
                tmp.write_text(json.dumps(mesh, separators=(",", ":")), encoding="utf-8")
                tmp.replace(_mesh_path(k))
            mi = rec.get("meshy") or {}
            log(f"{mark} {name}: done ({mi.get('tris')} triangles, {mi.get('credits')} credits)")
            return {"name": name, "ok": True, "error": ""}
        except Exception as e:  # noqa: BLE001 - the others still get made
            log(f"{mark} {name}: failed: {str(e)[:200]}")
            return {"name": name, "ok": False, "error": str(e)[:200]}
    if not todo:
        return []
    with ThreadPoolExecutor(max_workers=min(MESHY_THREADS, len(todo))) as ex:
        return list(ex.map(one, todo))


def make_audience(log: Callable = lambda msg: None, redo: bool = False, only: Optional[list] = None) -> list:
    """Meshy makes the watchers that are not in the library yet (all of them again with `redo`),
    a few at a time. A paid run (about MESHY_CREDITS credits and one Grok picture each): only on
    the user's word. Returns [{name, ok, error}]."""
    todo = [(n, audience_prompt(w)) for n, w in AUDIENCE
            if (redo or not _mesh_path(key_of(n)).is_file()) and (not only or n in only)]
    return _make_set(todo, "🧍", AUDIENCE_TEX_PX, log)


# ---- The living room's furniture (user, 2026-12-04, of the room built from simple shapes: "the TV
# should be a little farther away so you can see more furniture - the furniture should look
# realistic"). Four pieces, made once by Meshy from a Grok picture each and kept in the channel's
# library: every video's living room has the same sofa, lounge chair, coffee table and vase. `part` is the piece's place in the room (scene3d.js buildLiving); `span` its
# largest real dimension in metres, which is what the page scales it to.
FURNITURE = (
    ("living room sofa", "sofa", 2.0,
     "a modern three-seat sofa upholstered in cream white boucle fabric, with a low softly rounded back, rounded arms "
     "and three plump seat cushions, on short dark wooden legs"),
    ("living room lounge chair", "chair", 0.8,
     "a mid-century lounge chair with a tan leather sling seat and back stretched on a slim black steel frame, with "
     "tan leather armrest pads"),
    ("living room coffee table", "table", 0.86,
     "a low rectangular coffee table of dark walnut wood with a thick top and a solid plinth base"),
    ("living room vase", "vase", 0.8,
     "a matte cream ceramic vase holding a few tall, thin, bare dark brown branches"),
)
FURNITURE_DECOR = ("vase",)                    # small things that stand ON furniture: their picture shows nothing under them
FURNITURE_TEX_PX = 1024


def furniture_prompt(what: str, decor: bool = False) -> str:
    """The reference picture of one piece of furniture: whole, alone, from the front. `decor`: a small
    thing that stands on furniture (Grok drew the vase on a bench when it was called furniture): the
    picture shows the thing alone, with nothing under it."""
    if decor:
        return (f"A photorealistic product picture of {what}. Only this one small object, alone, floating on a plain "
                "pure white background: it stands on nothing. No table, no bench, no stool, no shelf, no plinth, no "
                "cloth and no floor under it or near it. The whole object is in the frame with space around it, "
                "centred, seen straight from the front at its own height. True proportions, real materials with "
                "fine texture. Soft even studio light, no cast shadow. No furniture, no people, no text, no logos, "
                "no watermark.")[:1400]
    return (f"A photorealistic product picture of {what}. One real piece of furniture as in an interior design "
            "catalogue, the whole piece in the frame with space around it, centred, seen straight from the front "
            "with the camera a little above it, so its top and its front both show. True proportions, real "
            "materials with fine texture (the weave of the fabric, the grain of the wood, the creases of the "
            "leather). A plain pure white background, soft even studio light, no cast shadow. Only this one "
            "piece: no floor, no rug, no wall, no other furniture, no people, no text, no logos, no watermark.")[:1400]


def furniture() -> list:
    """The living room's pieces that are in the library now: [{mesh, span, part}] (some or none)."""
    out = []
    for name, part, span, _what in FURNITURE:
        k = key_of(name)
        if _mesh_path(k).is_file():
            out.append({"mesh": k, "span": span, "part": part})
    return out


def furniture_meshes() -> dict:
    """{key: mesh} of the living room's pieces that are in the library."""
    out = {}
    for f in furniture():
        m = mesh_data(f["mesh"])
        if m:
            out[f["mesh"]] = m
    return out


def make_furniture(log: Callable = lambda msg: None, redo: bool = False, only: Optional[list] = None) -> list:
    """Meshy makes the living room's pieces that are not in the library yet (all again with `redo`).
    A paid run (about MESHY_CREDITS credits and one Grok picture each): only on the user's word.
    Returns [{name, ok, error}]."""
    todo = [(n, furniture_prompt(what, part in FURNITURE_DECOR)) for n, part, _span, what in FURNITURE
            if (redo or not _mesh_path(key_of(n)).is_file()) and (not only or n in only)]
    return _make_set(todo, "🛋️", FURNITURE_TEX_PX, log)


def meshy_balance(key: str = "", http=None) -> Optional[int]:
    """Meshy credits left, or None when they cannot be read."""
    key = (key or meshy_key() or "").strip()
    if not key:
        return None
    try:
        http = http or _meshy_http()
        r = http.get("https://api.meshy.ai/openapi/v1/balance", timeout=20,
                     headers={"Authorization": f"Bearer {key}"})
        return int((r.json() or {}).get("balance")) if r.status_code == 200 else None
    except Exception:  # noqa: BLE001
        return None


def _meshy_cooling(rec: Optional[dict]) -> bool:
    return bool(rec and rec.get("meshy_error") and time.time() - float(rec.get("meshy_failed_at") or 0) < MESHY_COOL)


def _meshy_failed(name: str, why: str) -> None:
    with _LOCK:
        old = _record(name)
        if old is not None:
            save(name, {"meshy_error": why[:200], "meshy_failed_at": time.time()})
        else:
            d = library_dir()
            d.mkdir(parents=True, exist_ok=True)
            _path(name).write_text(json.dumps({"name": name, "asked": name, "meshy_error": why[:200],
                                               "meshy_failed_at": time.time()}, indent=1), encoding="utf-8")


# Real sizes (user, 2026-12-03: a car brake pedal stood as tall as a building): one short Claude
# call gives each model's real largest dimension, squeezed onto the stage so small things stay
# readable beside signs and logos (a pedal or a clock 1.0, a person 1.35, a car 1.5, a building
# 2.15, a rocket 2.2 stage units); the scene's own size still makes the hero bigger.
SIZE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["things"],
               "properties": {"things": {"type": "array", "items": {
                   "type": "object", "additionalProperties": False, "required": ["name", "meters"],
                   "properties": {"name": {"type": "string"}, "meters": {"type": "number"}}}}}}


def stage_span(meters: float) -> float:
    return round(max(1.0, min(2.6, 1.25 + 0.45 * math.log10(max(0.05, float(meters or 1))))), 3)


def size_models(client, names: list, cancel=None) -> dict:
    """{name: meters} for these things (one Claude call); each record gets its stage span."""
    names = [n for n in dict.fromkeys(names) if n][:60]
    if not names or client is None:
        return {}
    import explainer_video as xv
    text = ("For each thing below, give its real largest dimension in meters (height for a person or "
            "a tower, length for a vehicle, width for a desk), as it is in the real world.\n"
            + "\n".join(f"- {n}" for n in names))
    res = xv.claude_call(client, [{"type": "text", "text": text}], max_tokens=4000, schema=SIZE_SCHEMA, cancel=cancel)
    got = {}
    for row in (json.loads(res["text"]).get("things") or []):
        name = str(row.get("name") or "").strip()
        k = key_of(name)
        match = next((n for n in names if key_of(n) == k), None)
        if match:
            got[match] = max(0.02, min(500.0, float(row.get("meters") or 1)))
    with _LOCK:
        for name in names:                       # asked once, whatever came back
            if _record(name) is not None:
                m = got.get(name)
                save(name, {"sized": True, **({"meters": m, "span": stage_span(m)} if m else {})})
    got["_usage"] = res.get("usage") or {}
    return got


def ensure_models(client, specs: list, status: Callable = lambda *a, **k: None,
                  log: Callable = lambda *a, **k: None, cancel=None, redo: Optional[set] = None) -> dict:
    """Make every model these specs use that the library does not have yet (or the keys in
    `redo`). With a Meshy key, Meshy makes them (up to MESHY_MAX_PER_BUILD new ones, 4 at a
    time); without one, or when Meshy fails on a thing, Claude designs it from parts (3 at a
    time). Returns {"made": [...], "failed": {...}, "usage": [...], "meshy": [...]}."""
    want = wanted(specs)
    made, failed, usage, meshy_made = [], {}, [], []
    key = ""
    try:
        # A build with no Claude client (an offline check with stubs) never spends Meshy credits.
        key = (meshy_key() or "").strip() if client is not None else ""
    except Exception:  # noqa: BLE001
        key = ""
    import concurrent.futures as _f
    if key:
        todo = []
        for k, (nm, ctx) in want.items():
            rec = _record(nm)
            has_mesh = bool(rec and rec.get("mesh") and _mesh_path(rec["mesh"]).is_file())
            if has_mesh and is_person(nm) and not rec.get("person"):
                has_mesh = False           # a person asked for as a thing (it came back as a building): made again, as a person
            if (redo and k in redo) or (not has_mesh and not _meshy_cooling(rec)):
                todo.append((k, nm, ctx))
        skipped = todo[MESHY_MAX_PER_BUILD:]
        todo = todo[:MESHY_MAX_PER_BUILD]
        if skipped:
            log(f"🧊 Meshy makes {MESHY_MAX_PER_BUILD} models per build; next build makes: "
                + ", ".join(nm for _, nm, _ in skipped)[:200])
        if todo:
            status("models3d", f"Meshy is making {len(todo)} 3D model(s) (~{MESHY_CREDITS} credits each): "
                   + ", ".join(nm for _, nm, _ in todo)[:160] + "…", 0.9)
            done_pct = {}

            def one(nm, ctx):
                def prog(pct, nm=nm):
                    done_pct[nm] = pct
                    status("models3d", f"Meshy is making {len(todo)} 3D model(s): "
                           + " · ".join(f"{n} {done_pct.get(n, 0)}%" for _, n, _ in todo)[:200], 0.9)
                return meshy_make(nm, ctx, key, cancel, prog)
            with _f.ThreadPoolExecutor(max_workers=MESHY_THREADS) as ex:
                futs = {ex.submit(one, nm, ctx): (k, nm) for k, nm, ctx in todo}
                for f in _f.as_completed(futs):
                    k, nm = futs[f]
                    try:
                        rec = f.result()
                        meshy_made.append(nm)
                        made.append(nm)
                        mi = rec.get("meshy") or {}
                        log(f"🧊 Meshy model made: {nm} ({mi.get('tris', 0):,} triangles, "
                            f"{mi.get('credits') if mi.get('credits') is not None else '~' + str(MESHY_CREDITS)} credits)")
                    except Exception as e:  # noqa: BLE001 - Claude's part model stands in
                        why = str(e)[:200]
                        account = any(c in why for c in ("(401)", "(402)", "(429)"))
                        if not account and not (cancel is not None and cancel.is_set()):
                            _meshy_failed(nm, why)          # this thing: not tried again for a day
                        log(f"⚠️ Meshy did not make {nm}: {why[:160]}", "warning")
            bal = meshy_balance(key)
            if bal is not None:
                log(f"🧊 Meshy credits left: {bal:,}")
    # Claude parts: things with no model at all (no Meshy key, or Meshy failed), or redone without a key.
    todo = [(k, nm, ctx) for k, (nm, ctx) in want.items()
            if load(nm) is None or (not key and redo and k in redo)]
    if todo and not (cancel is not None and cancel.is_set()):
        status("models3d", f"Claude is building {len(todo)} custom 3D model(s): " + ", ".join(nm for _, nm, _ in todo)[:160] + "…", 0.92)
        with _f.ThreadPoolExecutor(max_workers=MAX_DESIGN_THREADS) as ex:
            futs = {ex.submit(design_model, client, nm, ctx, cancel): (k, nm) for k, nm, ctx in todo}
            for f in _f.as_completed(futs):
                k, nm = futs[f]
                try:
                    m = f.result()
                    made.append(nm)
                    usage.append(m.get("usage") or {})
                    log(f"🧩 3D model made: {nm} ({len(m['parts'])} parts, {m['meshes']} pieces)")
                except Exception as e:  # noqa: BLE001 - the scene still shows, with a plain stand-in
                    failed[nm] = str(e)[:200]
                    log(f"⚠️ 3D model of {nm} not made: {str(e)[:160]}", "warning")
    # Every model of these scenes gets its real size once (a person's needs no asking).
    for _, (nm, _ctx) in want.items():
        if is_person(nm) and load(nm) is not None and not (_record(nm) or {}).get("sized"):
            with _LOCK:
                save(nm, {"sized": True, "meters": PERSON_METERS, "span": stage_span(PERSON_METERS)})
    unsized = [nm for _, (nm, _ctx) in want.items() if not (_record(nm) or {}).get("sized") and load(nm) is not None]
    if unsized and client is not None and not (cancel is not None and cancel.is_set()):
        try:
            sized = size_models(client, unsized, cancel)
            if sized.get("_usage"):
                usage.append(sized["_usage"])
            log(f"📏 Real sizes for {len(sized) - 1} 3D model(s)")
        except Exception as e:  # noqa: BLE001 - they keep the size their shape suggests
            log(f"⚠️ 3D model sizes not set: {str(e)[:160]}", "warning")
    return {"made": made, "failed": failed, "usage": usage, "meshy": meshy_made}


# 📦 A video's models travel with it (user, 2026-12-19: "some of the new 3D objects are not showing for the recent
# weekly episode e.g. cybercab, cat ... It used to be there?"). The library is one folder on the computer that made
# the models. The weekly pipeline made the cat, the cart and the cars on its own computer; the video then opened
# here, where the library had none of them, and its scenes showed nothing in their places. A copy of each model a
# video uses is kept in the video's own folder (models3d/), which is stored with the video; a computer that opens
# the video and has no model of a thing takes it from there.
PACK_DIR = "models3d"
_PACK_ENDS = (".json", ".mesh.json", ".ref.jpg")
_UNPACKED: dict = {}


def pack(project_dir, names) -> int:
    """Copy the library's files of the models `names` into the video's folder (only what is new). Returns how many
    files were copied."""
    import shutil
    lib, dest, n = library_dir(), Path(project_dir) / PACK_DIR, 0
    for key in sorted({key_of(x) for x in names or [] if key_of(x)}):
        rec = _record(key)
        keys = {key} | ({key_of(rec["mesh"])} if rec and rec.get("mesh") else set())
        for k in keys:
            for end in _PACK_ENDS:
                src, out = lib / f"{k}{end}", dest / f"{k}{end}"
                try:
                    if src.is_file() and not (out.is_file() and out.stat().st_size == src.stat().st_size):
                        dest.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, out)
                        n += 1
                except OSError:
                    pass
    return n


def unpack(project_dir) -> int:
    """Copy the models a video carries into the library, where the library has no file of that name. Looked at
    again only when the video's models folder changes. Returns how many files were copied."""
    import shutil
    src = Path(project_dir) / PACK_DIR
    try:
        stamp = src.stat().st_mtime_ns
    except OSError:
        return 0
    lib = library_dir()
    if _UNPACKED.get(str(src)) == (stamp, str(lib)):
        return 0
    n = 0
    for f in sorted(src.iterdir()):
        if not f.is_file() or not f.name.endswith(_PACK_ENDS) or f.name != Path(f.name).name:
            continue
        out = lib / f.name
        try:
            if not out.is_file():
                lib.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, out)
                n += 1
        except OSError:
            pass
    _UNPACKED[str(src)] = (stamp, str(lib))
    return n


def models_for(objs: list) -> dict:
    """{key: model} for the model objects in a payload's objects (only those in the library).
    A Meshy mesh is named by its key ("mesh"); the page carries the mesh itself once."""
    out = {}
    for o in objs or []:
        if o.get("kind") == "model" and o.get("text"):
            k = key_of(o["text"])
            if k not in out:
                m = load(o["text"])
                if m:
                    has_mesh = bool(m.get("mesh") and _mesh_path(m["mesh"]).is_file())
                    out[k] = {"name": m.get("name") or o["text"],
                              "span": m.get("span") or m.get("mesh_span") or 2.0,
                              "motion": m.get("motion") or "none",
                              "parts": m.get("parts") or [],
                              "mesh": m["mesh"] if has_mesh else "",
                              **({"person": True} if m.get("person") else {})}
    return out
