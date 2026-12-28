"""3D scenes: a video's scenes (and most of its slides) built as dioramas in the 3D looks.

The 3D looks (tilt-shift, island, tabletop, pop-up) lay a video's slides on a
surface in their world. A section with a 3D description is built instead: 3D
objects from the kit below (bots, people, buildings, laptops, clouds, charts,
coins ...) stand on the look's ground, come in on their spoken words, carry
their labels, and the camera flies down to them and moves between them.

Claude writes the descriptions in one call per video (make_scenes_3d), only
when the user asks. Every illustrated scene is built; each ordinary slide is
either built from its narration too (a story, people, tools, money, steps) or
kept on the board (a quote, a definition, a photo). Claude also picks the
props that stand around the board for the whole video, so the world fits the
topic. Each description is tied to its section's HTML by a hash: a section
that was revised later draws flat again until the descriptions are updated.
Nothing here changes the slides themselves.

The user can decide per slide (project.data["scenes3d_pick"]): "scene" always
builds it in 3D (Claude may not keep it a slide), "slide" keeps it on the
board, and no entry ("auto") lets Claude decide as above.
"""
from __future__ import annotations

import base64
import hashlib
import copy
import json
import re
import time
from typing import Optional

# The kit. Sizes are in stage units: a bot is 1 tall.
KINDS = {
    "bot": "a friendly robot: ONLY for an AI agent or a bot (software that does a job for someone), never for "
           "AI in general, a model, compute, a company or data (shape: circle, squircle, blob or drop; color: its body colour)",
    "person": "a simple standing figure (color: its shirt)",
    "crowd": "five small figures in a cluster (an audience, customers, a team)",
    "house": "a small house (color: its roof)",
    "building": "an office tower with lit windows, 2.5 tall",
    "city": "a block of five buildings of different heights",
    "shop": "a store front with a striped awning (text: its sign)",
    "bank": "a bank with columns",
    "factory": "a factory with a sawtooth roof and a chimney",
    "car": "a car (color: its paint)",
    "truck": "a delivery truck",
    "tree": "a tree",
    "phone": "a phone standing upright, 1.2 tall",
    "laptop": "an open laptop (text: what its screen shows, as a title)",
    "monitor": "a desktop screen on a stand (text: its title)",
    "browser": "a floating browser window, 2.2 wide (text: the address or page title)",
    "server": "a server rack with blinking lights",
    "datacenter": "a row of three server racks",
    "chip": "an AI chip, flat, with a glowing core",
    "chart": "a bar chart whose bars grow (color: the bars; text: its data as 'name value' pairs separated by commas, 2 to 6 of them, e.g. 'GPT-5 61%, Claude 72%, Gemini 68%': the bars are drawn to scale with the numbers on them; only real numbers from the narration or the script, never invented ones; empty text gives plain bars with no numbers)",
    "coins": "stacks of gold coins",
    "cash": "a stack of bank notes",
    "cloud": "a cloud, floats (lift about 2)",
    "rocket": "a rocket standing on its fins",
    "box": "a shipping box",
    "document": "a stack of papers (text: its title)",
    "sheet": "a large printed page standing up, typeset sharp by the app: a report, a paper, an essay, a cheat sheet "
             "(text: 'TITLE | the one line to highlight', e.g. 'AI 2027 | assuming no substantial deliberate slowdown'; "
             "the title alone when no line is quoted). The app draws the page as what it is, read from its title: "
             "a post on X or social media as a post card (title 'Elon Musk's post'), a news article as a news page "
             "(title 'Reuters article', label the outlet), a blog post as a web page (title 'Anthropic blog'). So "
             "the title always says post, article or blog when it is one, with the name of who wrote it",
    "newspaper": "a newspaper front page standing up, typeset sharp by the app (text: its headline, 1 to 3 words, e.g. 'DELAYED')",
    "whiteboard": "a whiteboard on legs (text: what is written, a complete phrase of up to 8 words)",
    "sign": "a signpost (text: its words, a complete phrase of up to 6 words)",
    "bubble": "a speech bubble, floats (text: 1 to 3 words, or empty for dots)",
    "gear": "a gear that turns",
    "lightbulb": "a light bulb (an idea)",
    "magnifier": "a magnifying glass (research, search)",
    "clock": "a clock (time)",
    "calendar": "a desk calendar, typeset sharp by the app (text: the date or the year it shows: '2027', 'NOV 10', 'NOV 10 2026')",
    "flag": "a flag on a pole (color: the flag; a goal, a finish)",
    "trophy": "a gold trophy (a win; text: an engraving on its plate, 1 or 2 words, or empty)",
    "shield": "a shield (security, safety)",
    "network": "a neural network: glowing nodes in layers joined by lines (an AI model, training, 'the AI'; not a bot)",
    "weights": "an AI model's weights: a dark panel of rows of numbers with a small neural network on it (model weights, "
               "parameters, a trained model's file, what a lab guards or a rival would copy; text: empty)",
    "podium": "a winners' podium, 2-1-3 (a ranking; text: the names first to third, separated by commas)",
    "scoreboard": "a leaderboard on legs (text: 'name score' pairs best first, separated by commas, 2 to 5; only real numbers)",
    "gauge": "a dial with a needle (speed, a level, a score out of 100; text: the reading, e.g. '78%')",
    "scale": "a balance scale (a trade-off, weighing two things; text: 'left', 'right' or 'even' for the heavier side)",
    "target": "a bullseye with an arrow in it (accuracy, hitting the mark, a goal)",
    "ladder": "a ladder (climbing the ranks, levels, progress; text: a word on the top sign, e.g. '#1')",
    "mountain": "a peak with snow and a flag on top (a hard goal, the summit, the hardest test)",
    "medal": "a medal on its ribbon (an award; color: gold #f5b83d, silver #cbd5e1 or bronze #d08a4e; text: on its face)",
    "pin": "a map pin (a place)",
    "model": "a custom 3D model of ONE specific, concrete thing: the thing the narration names (a named product, "
             "vehicle, machine, building, device or site) or, when it names none, a real-world object that shows the "
             "line's point precisely (text: what it is, precisely and visually, 3 to 10 "
             "words, e.g. 'SpaceX Starship on its launch mount', 'Starbase launch tower with chopstick arms', 'Tesla "
             "Optimus humanoid robot', 'Tesla Cybertruck', 'Nvidia H100 GPU', 'xAI Colossus data center building'; the "
             "app builds it in 3D, the same model every time the same text is used; size 1 is its natural size; color: \"\")",
    "plate": "a dark stat plate on two short legs: a big number over a small caption (text: 'number | caption', e.g. "
             "'125,000 | ACRES' or '10 | PLANNED PADS'; only real numbers from the narration or the script)",
    "arrow_up": "a thick arrow pointing up (growth; color)",
    "arrow_down": "a thick arrow pointing down (a drop; color)",
    "star": "a round gold star badge (where a city is, floating over its country's map)",
    "check": "a round green check badge",
    "cross": "a round red cross badge",
    "question": "a round question-mark badge",
    "brand": "a brand's logo on a coin (logo: the brand key; never draw a logo yourself)",
    "picture": "the user's own picture (a screenshot or photo) on a big framed board on an easel; only in a section marked picture",
}
ENTERS = ("pop", "drop", "rise", "slide", "grow")
LOOPS = ("none", "float", "spin", "bob")
SHAPES = ("", "circle", "squircle", "blob", "drop")
# Story scenes (user, 2026-12-03: "I want the whole scene to shift and move like it is telling a
# story"): objects move on spoken words, leave to make room, the camera changes shot each beat,
# and each scene has its own set.
SETTINGS = ("site", "studio", "lab", "city", "night", "desk", "notebook", "map")
SHOTS = ("wide", "hero", "close", "top", "track", "orbit")
LEAVES = ("shrink", "drop", "slide", "rise")
MAX_MOVES = 4
# In Model world every physical thing is a Meshy model (user, 2026-12-03: "you shouldn't have one
# true high fidelity object alongside a plain 3D object"). A kit object of these kinds becomes a
# model with a plain, reusable name (made once, used in every video); graphics stay kit.
KIT_MODEL = {
    "bot": "a friendly humanoid service robot", "person": "a person in business casual clothes",
    "crowd": "a small group of people standing together", "house": "a suburban family house",
    "building": "a modern glass office tower", "city": "a cluster of city skyscrapers",
    "shop": "a small storefront shop", "bank": "a classical bank building with columns",
    "factory": "a factory building with smokestacks", "car": "a modern sedan car", "truck": "a delivery truck",
    "tree": "a leafy green tree", "phone": "a modern smartphone", "laptop": "an open laptop computer",
    "monitor": "a desktop computer monitor", "server": "a server rack with blinking lights",
    "datacenter": "a data center building", "chip": "an AI computer chip", "coins": "a stack of gold coins",
    "cash": "a stack of dollar bills", "rocket": "a rocket on its launch pad", "box": "a cardboard shipping box",
    "gear": "a metal gear", "lightbulb": "a glowing light bulb",
    "magnifier": "a magnifying glass", "clock": "a wall clock",
    "flag": "a flag on a pole", "trophy": "a gold trophy cup", "shield": "a metal shield",
    "scale": "a brass balance scale", "target": "an archery target", "ladder": "a wooden ladder",
    "mountain": "a rocky mountain", "medal": "a gold medal on a ribbon",
}
MODEL_WORLD = "model-world"
# ✏️ Revise with Claude on a 3D scene (user, 2026-12-04: "make sure the 'revise with claude' allows me to
# make adjustments to 3D scenes without having to recode things"). In Model world the app lays the things
# out and moves the camera by its own rules, so a note such as "closer on the report" needs a field of
# its own that those rules obey: closeup (1 = as the app frames the section; above 1 the camera goes
# nearer, slowly; below 1 it shows more) and look_at (the one thing the camera centres on, "" = the group).
CLOSEUP_MIN, CLOSEUP_MAX = 0.75, 1.6
# 📊 Corner graphics (user, 2026-12-04: "I want to be able to see graphics overlays on the corner that
# show counters, meters, numbers, bars, timelines, dollars, etc ... a solid graphic on top of the 3D
# scene"). A flat card the app draws in a corner of the frame over the 3D scene, for a figure the
# narration states. Each kind's `value` is the figure as a person writes it; the app reads it
# (gfx_data) and animates it (a count runs up, a dial and a bar fill, bars grow, dates come one by one).
GFX_KINDS = {
    "counter": 'a number that counts up. value: "40%", "1,200,000", "3x", or "12 -> 40%" (from -> to)',
    "money": 'an amount of money that counts up. value: "$2.5M", "$120,000", or "$1B -> $4B"',
    "number": 'one fixed figure or short word, shown large. value: "2027", "#1", "10x"',
    "meter": 'a dial filled to a level. value: "72%", or "72 / 100" (level / full)',
    "progress": 'one bar filled to a level. value: "64%", or "3 / 5"',
    "bars": 'two to five bars set against each other. value: "Claude 72, GPT 61, Gemini 68" (name figure, ...)',
    "timeline": 'two to five dated steps, in order. value: "2024: Chatbots | 2025: Agents | 2027: AGI?"',
}
GFX_CORNERS = ("auto", "top-left", "top-right", "bottom-left", "bottom-right")
# 🌍 The world acts (user, 2026-12-20: "The background or the actual environment that hosts the 3D objects needs to be
# a little bit more relevant animated. Because all it is a bunch of objects on the path that get highlighted as the
# talking happens. So we need to have some action or animation in the 3D that gives the environment more life and more
# applicability and context based on what's being read and not just objects popping up"). A world action is something
# the PLACE does on the spoken words: the ground cracks, lights switch on across it, buildings rise out of it, a storm
# rolls over it. The app builds each one itself (no model to make) around the thing it is `on` ("" = the whole place).
# Lasting ones stay until `until` (words) or the end of the place; quick ones play once.
WORLD_FX = {
    "power_on": "rows of lights switch on across the ground, spreading out from the thing (compute coming online, a "
                "data center starting up, a network or adoption spreading, a city waking up)",
    "build_up": "white model buildings and blocks rise out of the ground around the place (growth, scale, a build-out, "
                "a factory or a city going up, an empire getting bigger)",
    "crack": "glowing cracks split the ground, running out from the thing (something breaks: trust, a plan, a market, "
             "a promise, a system that fails, a flaw found)",
    "flood": "a tide of small glowing cards pours in and covers the ground (a flood of content, AI slop, spam, too much "
             "data, a deluge of copies)",
    "flow": "streams of light run along the path into the thing (data, money, power, users or talent flowing in). Its `on` is the real thing that receives it (a building, a machine, a pile of coins, a person), never a sign, a whiteboard or an arrow: nothing flows into words",
    "storm": "the sky goes dark, clouds roll in and lightning flashes (a threat, a risk, a warning, trouble ahead, a fight)",
    "dawn": "the light warms and a sun rises behind the place (hope, a breakthrough, the future, a fresh start)",
    "spotlight": "the place dims and one pool of light falls on the thing (a reveal, the one thing that matters)",
    "quake": "the ground shakes and the things wobble (a shock, a disruption, a crash, news that rocks an industry)",
    "launch": "the thing lifts straight up off the ground on a trail of smoke (a launch, a takeoff, a breakout, a stock "
              "that soars); only for a thing that can fly or is being launched",
    "pulse": "a ring of light sweeps out across the ground from the thing (an announcement, a release, an impact, "
             "a moment that changes things)",
    "spread": "a colour spreads over the ground from the thing (influence, market share, misinformation, a takeover)",
    "wall": "a wall rises out of the ground in front of the thing (a ban, a block, export controls, a regulation, a "
            "moat, a barrier)",
    "shower": "things rain down onto the place: gold coins by default (money pouring in, funding, investment, a windfall)",
}
WORLD_QUICK = ("quake", "pulse")          # play once and are done; the others last
MAX_WORLD = 2              # world actions in one section
MAX_GFX = 2                # cards on screen in one section
EDIT_BATCH = 10            # 3D scenes edited per Claude call (one reply cannot hold a whole video's)
MAX_NOTES = 5              # a section's earlier notes that are kept, and given to a later rebuild
MAX_OBJECTS = 16
MAX_LINKS = 12
MAX_CAMERA = 6
MAX_PROPS = 6
# Props stand around the board all video long: things, not people or badges.
PROP_KINDS = tuple(k for k in KINDS if k not in ("person", "crowd", "check", "cross", "question", "star", "bubble", "plate",
                                                 "arrow_up", "arrow_down", "sign", "whiteboard", "picture"))

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["scenes", "props"],
    "properties": {"scenes": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["id", "keep_slide", "kicker", "title", "place", "setting", "closeup", "look_at",
                     "objects", "links", "camera", "overlays"],
        "properties": {
            "id": {"type": "string"},
            "keep_slide": {"type": "boolean"},
            "place": {"type": "string"},
            "closeup": {"type": "number"},
            "look_at": {"type": "string"},
            "overlays": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["key", "kind", "corner", "at", "title", "value", "note", "color"],
                "properties": {"key": {"type": "string"}, "kind": {"type": "string", "enum": list(GFX_KINDS)},
                               "corner": {"type": "string", "enum": list(GFX_CORNERS)},
                               "at": {"type": "string"}, "title": {"type": "string"}, "value": {"type": "string"},
                               "note": {"type": "string"}, "color": {"type": "string"}}}},
            "setting": {"type": "string", "enum": list(SETTINGS)},
            "kicker": {"type": "string"},
            "title": {"type": "string"},
            "objects": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["key", "kind", "x", "z", "lift", "size", "turn", "color", "label", "text", "screen",
                             "logo", "shape", "at", "enter", "loop", "moves", "leave", "leave_how"],
                "properties": {
                    "key": {"type": "string"},
                    "kind": {"type": "string", "enum": sorted(KINDS)},
                    "x": {"type": "number"}, "z": {"type": "number"}, "lift": {"type": "number"},
                    "size": {"type": "number"}, "turn": {"type": "number"},
                    "color": {"type": "string"}, "label": {"type": "string"}, "text": {"type": "string"},
                    "screen": {"type": "string"},
                    "logo": {"type": "string"},
                    "shape": {"type": "string", "enum": list(SHAPES)},
                    "at": {"type": "string"},
                    "enter": {"type": "string", "enum": list(ENTERS)},
                    "loop": {"type": "string", "enum": list(LOOPS)},
                    "moves": {"type": "array", "items": {
                        "type": "object", "additionalProperties": False,
                        "required": ["at", "x", "z", "lift", "size", "turn"],
                        "properties": {"at": {"type": "string"}, "x": {"type": "number"}, "z": {"type": "number"},
                                       "lift": {"type": "number"}, "size": {"type": "number"},
                                       "turn": {"type": "number"}}}},
                    "leave": {"type": "string"},
                    "leave_how": {"type": "string", "enum": list(LEAVES)},
                }}},
            "links": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["from", "to", "at", "style"],
                "properties": {"from": {"type": "string"}, "to": {"type": "string"}, "at": {"type": "string"},
                               "style": {"type": "string", "enum": ["dots", "arc"]}}}},
            "camera": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["at", "focus", "zoom", "orbit", "shot"],
                "properties": {"at": {"type": "string"}, "focus": {"type": "string"},
                               "zoom": {"type": "number"}, "orbit": {"type": "number"},
                               "shot": {"type": "string", "enum": list(SHOTS)}}}},
        }}},
        "props": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["kind", "color", "text", "logo", "shape"],
            "properties": {"kind": {"type": "string", "enum": sorted(PROP_KINDS)},
                           "color": {"type": "string"}, "text": {"type": "string"},
                           "logo": {"type": "string"},
                           "shape": {"type": "string", "enum": list(SHAPES)}}}},
    },
}



# The API compiles the schema into a grammar and refuses one that is too large ("The compiled grammar is too
# large", a 400). SCHEMA is close to that limit: with the `world` list added to it, every 3D build of a Model
# world video failed (user, 2026-12-20, the Elon weekly video). So Model world has its own schema: the `world`
# list is in, and what that look does not use is out or lighter (a thing never leaves there, the camera is the
# app's, links are dotted, and a prop is one string). Probed against the API on 2026-12-20: this one compiles,
# with room for one more field. Before adding a field to either schema, take one out (see SCHEMA_FIELDS).
def _world_schema() -> dict:
    s = copy.deepcopy(SCHEMA)
    scene = s["properties"]["scenes"]["items"]
    scene["properties"]["world"] = {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["fx", "at", "on", "until", "color"],
        "properties": {"fx": {"type": "string", "enum": list(WORLD_FX)}, "at": {"type": "string"},
                       "on": {"type": "string"}, "until": {"type": "string"}, "color": {"type": "string"}}}}
    scene["required"].append("world")
    for holder, name in ((scene["properties"]["objects"]["items"], "leave_how"),
                         (scene["properties"]["links"]["items"], "style"),
                         (scene["properties"]["camera"]["items"], "orbit")):
        holder["properties"].pop(name)
        holder["required"].remove(name)
    s["properties"]["props"] = {"type": "array", "items": {"type": "string"}}
    return s


def schema_fields(schema) -> int:
    """How many fields a schema names, at every depth (the size the API's grammar grows with)."""
    if isinstance(schema, dict):
        return len(schema.get("properties") or {}) + sum(schema_fields(v) for v in schema.values())
    if isinstance(schema, list):
        return sum(schema_fields(v) for v in schema)
    return 0


_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _xv():
    import sys
    mod = sys.modules.get("explainer_video")
    if mod is None:
        import explainer_video as mod
    return mod


def _num(v, lo: float, hi: float, default: float) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    if f != f:
        return default
    return round(min(hi, max(lo, f)), 3)


def _text(v, n: int) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


PICKS = ("auto", "scene", "slide")
# On Auto, 3D scenes come in pairs with slides around them (user, 2026-11-28:
# "slide, 3D, 3D, slide"; three or more 3D scenes in a row, or 3D scenes dotted
# about one at a time, looked scattered). PAIR_GAP slides at least between two
# pairs. A built scene that does not fit the pattern rests as a slide ("rest");
# the user's pick (3D scene / Slide) always wins.
PAIR_GAP = 1
BUILD_BATCH = 18         # sections per Claude call when building 3D scenes (about 2,500 tokens of JSON each)


def _photo_ids(project) -> set:
    """Slides that hold the user's own photo in a photo spot. (A picture the
    user added does not keep a slide flat: a 3D scene shows it on a board.)"""
    return {str(key).rpartition(":")[0] for key in (project.data.get("photos") or {})}


def _article_ids(project) -> set:
    """Slides that show an article page. Claude does not turn one into a 3D scene on its own
    outside Model world; where it is one, the page stands in the scene (stand_articles)."""
    raw = project.data.get("articles") or []
    if isinstance(raw, dict):
        raw = raw.get("items") or []
    return {str(item["slide"]) for item in raw if isinstance(item, dict) and item.get("slide")}


def picks_of(project) -> dict:
    """{slide id: "scene" | "slide"}: the slides the user decided for."""
    raw = project.data.get("scenes3d_pick") or {}
    return {str(k): v for k, v in raw.items() if v in ("scene", "slide")} if isinstance(raw, dict) else {}


def set_pick(project, slide_id: str, pick: str) -> None:
    """Save the user's choice for one slide: "scene", "slide" or "auto"."""
    slide_id = (slide_id or "").strip()
    if pick not in PICKS:
        raise ValueError("Pick 3D scene, Slide or Auto.")
    if slide_id not in choosable(project):
        raise ValueError("That slide cannot be a 3D scene (a presenter, an article page, or not in this version).")
    with project.lock:
        picks = dict(project.data.get("scenes3d_pick") or {})
        if pick == "auto":
            picks.pop(slide_id, None)
        else:
            picks[slide_id] = pick
        project.data["scenes3d_pick"] = picks
        variety = dict(project.data.get("scenes3d_variety") or {})
        if variety.pop(slide_id, None) is not None:
            project.data["scenes3d_variety"] = variety
    project.save()


# ---- Mix the forms (user, 2026-12-11: "the default scene type is still 3D -- use best judgement on which
# scene make more sense as a 2D or slide style instead of 3D e.g. if the 3D scene is nearly identical to the
# scene before, after or earlier/later in the video mix it up by using either a 2D scene or slide").
VARIETY_SAME = 0.8          # share of a scene's things that an earlier scene already showed = nearly the same
VARIETY_RUN = 4             # this many 3D scenes in a row in one place: one of them plays flat
VARIETY_MIN_S = 4.0         # a quick cut (the hook's cards) is left alone
_VARIETY_MARKS = {"check", "cross", "question", "bubble", "arrow_up", "arrow_down", "pin", "star"}


def _thing_ids(spec: dict) -> set:
    """What a 3D scene shows, as comparable names: each thing by what it is, each graphic by its words."""
    out = set()
    for o in (spec or {}).get("objects") or []:
        if not isinstance(o, dict) or o.get("kind") in _VARIETY_MARKS:
            continue
        name = re.sub(r"[^a-z0-9]+", " ", str(o.get("text") or o.get("label") or "").lower()).strip()
        out.add(f'{o.get("kind")}:{name[:60]}')
    return out


def variety_picks(project) -> dict:
    """{slide id: why} for the built 3D scenes whose slide or 2D scene plays instead, so the video mixes
    its forms:
    - a scene that shows nearly the same things as the 3D scene before it (at most one new thing) or as
      an earlier one;
    - in a run of VARIETY_RUN or more 3D scenes in one place, the one in the middle with the fewest new
      things.
    Only a section whose flat form is a slide. Never two flat in a row, never the first scene of a place, never a quick cut (under VARIETY_MIN_S
    seconds: the hook's cards), never a scene the user decided for. Reads the built scenes only: no model
    call."""
    picks = picks_of(project)
    variety = dict(project.data.get("scenes3d_variety") or {})
    store = project.data.get("scenes3d") or {}
    try:
        secs = {m["id"]: float(m.get("t1") or 0) - float(m.get("t0") or 0) for m in project.compile().get("slides") or []}
    except Exception:  # noqa: BLE001
        secs = {}
    rows = []                                  # every section in order: 3D ones with what they show
    for s, _kind, _auto in _section_rows(project):
        sid = s["id"]
        rec = store.get(sid)
        mine = picks.get(sid) if sid not in variety else None      # a pick this rule made earlier is judged again
        is3d = isinstance(rec, dict) and bool(rec.get("spec")) and not rec.get("keep") and mine != "slide"
        rows.append({"id": sid, "3d": is3d, "user": mine == "scene", "slide": _kind == "slide",
                     "things": _thing_ids(rec["spec"]) if is3d else set(),
                     "place": str((rec.get("spec") or {}).get("place") or sid) if is3d else "",
                     "quick": secs.get(sid, 99.0) < VARIETY_MIN_S})
    out = {}

    def free(i: int) -> bool:                  # may this one go flat: both neighbours stay as they are and 3D
        r = rows[i]
        if not r["3d"] or r["user"] or r["quick"] or r["id"] in out or not r["things"]:
            return False
        if not r["slide"]:
            return False                       # only where a designed slide is ready to play (an old 2D drawing can be thin)
        before = rows[i - 1] if i else None
        after = rows[i + 1] if i + 1 < len(rows) else None
        if before is None or not before["3d"] or before["id"] in out or before["place"] != r["place"]:
            return False                       # the first scene of a place, or right after a flat one
        return after is None or (after["3d"] and after["id"] not in out)

    # 1. Nearly the same as the one before, or as an earlier one.
    last, seen = None, []
    for i, r in enumerate(rows):
        if not r["3d"]:
            continue
        why = ""
        if free(i):
            fresh = len(r["things"] - last["things"]) if last else len(r["things"])
            if last and (fresh <= 1 or len(r["things"] & last["things"]) / len(r["things"]) >= VARIETY_SAME):
                why = f"nearly the same as {last['id']} before it"
            else:
                for e in seen[:-1]:
                    if len(r["things"] & e["things"]) / max(1, len(r["things"] | e["things"])) >= VARIETY_SAME:
                        why = f"nearly the same as {e['id']} earlier"
                        break
        if why:
            out[r["id"]] = why
            continue                           # (a flat one is not what the next scene is compared with)
        last = r
        seen.append(r)
    # 2. A long run of 3D scenes in one place: the middle one with the fewest new things goes flat.
    while True:
        run, pick = [], None
        for i, r in enumerate(rows + [{"3d": False, "id": "", "place": ""}]):
            if r["3d"] and r["id"] not in out and (not run or rows[run[-1]]["place"] == r["place"]):
                run.append(i)
                continue
            if len(run) >= VARIETY_RUN:
                inner = [k for k in run[1:-1] if free(k)]
                if inner:
                    pick = min(inner, key=lambda k: (len(rows[k]["things"] - rows[k - 1]["things"]), abs(k - run[len(run) // 2])))
                    break
            run = [i] if r["3d"] and r["id"] not in out else []
        if pick is None:
            break
        out[rows[pick]["id"]] = f"one of {len(run)} 3D scenes in a row in the same place"
    return out


def apply_variety(project) -> dict:
    """Set the scenes variety_picks names to Slide (their slide or 2D scene plays). The user's own picks are
    never touched; a pick this rule made earlier and no longer holds goes back to Auto. One undo step.
    Returns {"flat": {id: why}, "back": [ids]}."""
    want = variety_picks(project)
    with project.lock:
        picks = dict(project.data.get("scenes3d_pick") or {})
        before = dict(project.data.get("scenes3d_variety") or {})
        back = [sid for sid in before if sid not in want and picks.get(sid) == "slide"]
        for sid in back:
            picks.pop(sid, None)
        for sid in want:
            picks[sid] = "slide"
        changed = picks != (project.data.get("scenes3d_pick") or {}) or want != before
        project.data["scenes3d_pick"] = picks
        project.data["scenes3d_variety"] = want
    if changed:
        project.save()
    return {"flat": want, "back": back}


LOGO_LEAD = 0.12            # a logo starts to come in this long before its name, so it lands on the word


def spoken_forms(*names) -> list:
    """How a logo's name may be heard in the narration: as written ("Fox News"), as its letters
    ("xAI" -> "x a i", "GPT" -> "g p t"), and with a spoken "AI" apart ("OpenAI" -> "open ai")."""
    out = []
    for name in names:
        name = re.sub(r"[^A-Za-z0-9 ]+", " ", str(name or "")).strip()
        if not name:
            continue
        forms = [name]
        tight = name.replace(" ", "")
        if 2 <= len(tight) <= 5 and " " not in name:
            forms.append(" ".join(tight))
        low = tight.lower()
        if low.endswith("ai") and len(low) > 3:
            forms.append(tight[:-2] + " ai")
            forms.append(tight[:-2] + " a i")
        if low.startswith("x") and low.endswith("ai") and len(low) == 3:
            forms.append("x ai")
        for f in forms:
            if f.lower() not in [x.lower() for x in out]:
                out.append(f)
    return out


def keep_flat(project, ids: list) -> list:
    """Slides the user just revised as slides or 2D scenes stay that way (user, 2026-12-05: "when I make a small
    edit with 'revise with claude' and the scene is 2D don't render the 3D unless I ask it to re-render any scene
    from the scene card"; a slide they had redrawn as a 2D scene was built in 3D in the same job). Each of `ids`
    that the 3D build would take on its own, and that the user has not decided for, gets the pick "slide": no
    later build turns it into a 3D scene, and its card shows Slide / 2D scene, where "3D scene" asks for it.
    Returns the slides marked."""
    picks = picks_of(project)
    srcs = scene_sources(project)
    mark = [sid for sid in ids if sid in srcs and sid not in picks]
    if not mark:
        return []
    with project.lock:
        saved = dict(project.data.get("scenes3d_pick") or {})
        for sid in mark:
            saved[sid] = "slide"
        project.data["scenes3d_pick"] = saved
    project.save()
    return mark


def insert_sections(project) -> list:
    """The new slides the user added (📝 New slide after ...) that have their voice and a slide made:
    their sections, as split_sections gives them, with the new slide's own id. They are 3D by default
    like every other section (user, 2026-12-04, of one added after the opening video: "creating the
    scene only creates the slide style and not 3D"). Not the subscribe slide or the credibility
    line: those are made as they are."""
    xv = _xv()
    out = []
    for rec in xv.inserts_of(project.data):
        if rec.get("kind") != "slide" or rec.get("role") or not str(rec.get("html") or "").strip():
            continue
        if not xv._talk_ready(project, rec):
            continue
        secs = xv.split_sections(rec["html"])
        if secs:
            out.append({**secs[0], "id": rec["id"], "insert": True})
    return out


def _section_rows(project, n: Optional[int] = None) -> list:
    """(section, kind, auto) for every section the user can pick 3D or Slide
    for: an illustrated scene, a slide, a hook card, a chapter card or an asset,
    with or without a presenter or an article page. `auto` is whether Claude may
    build it without being told: a plain slide or an illustrated scene with no
    presenter or article, not a demo-video slide (unless set to No clip) or one
    with the user's photo."""
    xv = _xv()
    photos, articles = _photo_ids(project), _article_ids(project)
    no_clip = xv.no_clip_ids(project.data)
    model_world = xv.project_look(project) == MODEL_WORLD
    rows = []
    for s in xv.split_sections(project.composition(n)):
        a = s["attrs"]
        kind = (a.get("data-kind") or "").strip().lower()
        # Any scene can be 3D when the user picks it (user, 2026-12-03: the hook cards could not
        # pivot to 3D): a hook card, a chapter card, an asset, one with the presenter or an
        # article on it. Claude builds only plain slides and illustrated scenes on its own.
        if kind not in ("scene", "slide", "hook-card", "chapter", "asset"):
            continue
        hosted = bool((a.get("data-host") or "").strip()) or s["id"] in articles
        demo = (a.get("data-demo") or "").strip() and s["id"] not in no_clip
        quote = "quote-split" in s["raw"]       # a quote slide: the words on a card, a clip beside them
        auto = not hosted and (kind == "scene" or (kind == "slide" and not (demo or quote or s["id"] in photos)))
        if model_world:
            # Model world is 3D throughout (user, 2026-12-03: "assume all scenes will be 3D unless a few
            # scenes don't make sense"): hook cards, chapter cards and presenter slides too; a demo
            # clip, a quote beside its clip and the user's photo stay flat unless picked.
            auto = not (demo or quote or s["id"] in photos)
        rows.append((s, "scene" if kind == "scene" else "slide", auto))
    for s in insert_sections(project):
        kind = (s["attrs"].get("data-kind") or "").strip().lower()
        # Claude builds it on its own in Model world (3D throughout); in another 3D look when the user picks it.
        rows.append((s, "scene" if kind == "scene" else "slide", model_world))
    return rows


def choosable(project, n: Optional[int] = None) -> dict:
    """{id: kind} of the sections whose row offers 3D scene / Slide."""
    return {s["id"]: kind for s, kind, _auto in _section_rows(project, n)}


def scene_kinds(project, n: Optional[int] = None) -> dict:
    """{id: "scene" | "slide"} of every section in a version (the current one
    by default) that is built in 3D: an illustrated scene, or an ordinary
    slide with no presenter, demo clip, photo or article on it. A demo slide
    the user set to No clip is an ordinary slide. The user's pick wins: Slide
    keeps any of them flat, 3D scene builds a demo or photo slide too."""
    picks = picks_of(project)
    out = {}
    for s, kind, auto in _section_rows(project, n):
        pick = picks.get(s["id"], "auto")
        if pick == "slide" or (pick == "auto" and not auto):
            continue
        out[s["id"]] = kind
    return out


def scene_sources(project, n: Optional[int] = None) -> dict:
    """{id: hash} of every section that can be built in 3D (see scene_kinds)."""
    xv = _xv()
    kinds = scene_kinds(project, n)
    return {s["id"]: hashlib.sha1(s["raw"].strip().encode("utf-8")).hexdigest()[:16]
            for s, _kind, _auto in _section_rows(project, n) if s["id"] in kinds}


def source_hashes(project, n: Optional[int] = None) -> dict:
    """{id: hash} of every section's flat source, whatever the user picked for it."""
    return {s["id"]: hashlib.sha1(s["raw"].strip().encode("utf-8")).hexdigest()[:16]
            for s, _kind, _auto in _section_rows(project, n)}


def fresh_ids(project) -> set:
    """The slides whose 3D scene was built from the section as it is now."""
    now = source_hashes(project)
    store = project.data.get("scenes3d") or {}
    return {sid for sid, rec in store.items() if isinstance(rec, dict) and rec.get("src") and rec.get("src") == now.get(sid)}


def keep_built(project, ids) -> list:
    """A section Claude redrew flat (as a slide, a 2D scene or a cartoon scene) keeps the 3D scene that
    was built for it: the scene now counts as built from the new section, so picking 3D scene again
    plays it with no new build (user, 2026-12-16: "when I switch back to 3D style if that was
    originally rendered it should NOT have to render again"). `ids` are the slides whose 3D scene
    was up to date before the redraw. Returns the ones kept."""
    now = source_hashes(project)
    kept = []
    with project.lock:
        store = dict(project.data.get("scenes3d") or {})
        for sid in ids or []:
            rec = store.get(sid)
            if isinstance(rec, dict) and rec.get("src") and now.get(sid) and rec["src"] != now[sid]:
                store[sid] = {**rec, "src": now[sid]}
                kept.append(sid)
        if kept:
            project.data["scenes3d"] = store
    if kept:
        project.save()
    return kept


ARTICLE_KIND = "article"


def stand_articles(scenes: list, articles: list, model_world: bool = True) -> tuple:
    """An article page on a slide that plays as a 3D scene (user, 2026-12-04: "the article is not on
    the desk, there is no highlighting and just floats there"). The slide board is away in the
    world then, so the page cannot lie on it.

    Model world, no spot picked: the page is a THING in the scene. It stands on the place like a
    printed sheet (kit kind "article": the real page, its own shape), stays there through the
    place's next beats, its lines are highlighted on it at their times and the camera stays on it
    until it has been read (`read1`). Its article is marked "in3d": the page draws no flat sheet.

    In a spot (📐 Arrange), or in another 3D look: it lies flat in the frame, in its spot, in front
    of the 3D picture ("free"), with its highlights, like a picture or a clip in a spot.

    Returns (scenes, articles), both new lists; `scenes` are the scenes that play (page_html's)."""
    scenes = [dict(sc) for sc in scenes or []]
    by_id = {sc.get("id"): i for i, sc in enumerate(scenes)}
    out = []
    for a in articles or []:
        i = by_id.get(a.get("slide"))
        if i is None:
            out.append(a)
            continue
        # (✂️ excerpt strips and a post on black fill the frame themselves: flat, in front of the 3D picture)
        if a.get("box") or not model_world or a.get("style") in ("clips", "post", "peek"):
            out.append({**a, "free": True})
            continue
        sc = scenes[i]
        objs = [dict(o) for o in sc.get("objects") or []]
        t0 = float(sc.get("t0") or 0)
        # After the scene's own things in the line (they share its start in a short scene).
        x = max([float(o.get("x") or 0) for o in objs] or [0.0]) + 2.0
        thing = {"key": f"article:{a.get('id')}", "kind": ARTICLE_KIND, "art": a.get("id"), "x": round(x, 2), "z": 0,
                 "lift": 0, "size": 1, "turn": 0, "color": "", "label": "", "text": "", "logo": "", "shape": "",
                 "enter": "", "loop": "", "t": round(t0, 3)}
        objs.append(thing)
        scenes[i] = {**sc, "objects": objs}
        # It stays where it stands through the place's next beats (a thing the next beat does not
        # keep shrinks away as that beat starts).
        j, end = i, float(sc.get("t1") or 0)
        while j + 1 < len(scenes):
            nxt = scenes[j + 1]
            if not _back_to_back({**scenes[j], "t1": end}, nxt) or (nxt.get("place") or nxt.get("id")) != (sc.get("place") or sc.get("id")):
                break
            more = [dict(o) for o in nxt.get("objects") or []]
            more.append({**thing, "t": round(float(nxt.get("t0") or 0), 3), "carry": len(scenes[j]["objects"]) - 1})
            scenes[j + 1] = {**nxt, "objects": more}
            j, end = j + 1, float(nxt.get("t1") or 0)
        # Read while its place is on screen: the camera cannot stay on it into the next place.
        t1 = round(min(float(a.get("t1") or 0), end), 3)
        stroke = float(a.get("stroke") or 1.15)
        first = float(a.get("t0") or 0) + 0.9
        # Its highlights fit the time it has here: the last one is drawn, and a pause after it, before its place
        # ends (user, 2026-12-04: "the highlighting of the second line barely finishes and the next scene is moving").
        import explainer_articles as _xa
        old = a.get("lines") or []
        fitted = _xa.fit_cues([float(ln.get("t") or 0) for ln in old], first, t1, stroke)
        lines = [{**ln, "t": t} for ln, t in zip(old, fitted)]
        out.append({**a, "in3d": True, "t1": t1, "read1": round(min(float(a.get("read1") or t1), t1), 3), "lines": lines})
    return scenes, out


def _order(project, n: Optional[int] = None, compiled: Optional[dict] = None) -> list:
    """Every slide id in play order: the compiled slides, or a version's
    sections with the video / new slides after the slides they follow."""
    if compiled is not None:
        return [s.get("id") for s in compiled.get("slides") or []]
    xv = _xv()
    after: dict = {}
    for v in xv.inserts_of(project.data):
        after.setdefault(v.get("after"), []).append(v["id"])
    out = list(after.get(xv.INSERT_START, []))          # what plays before the first slide
    for s in xv.split_sections(project.composition(n)):
        out.append(s["id"])
        out.extend(after.get(s["id"], []))
    return out


def pair_pattern(order: list, built: set, forced: set, gap: int = PAIR_GAP) -> set:
    """Of the slides in `order`, the ones shown as 3D scenes: every one the user
    picked (`forced`), and on Auto pairs of neighbouring `built` scenes with at
    least `gap` other slides before each pair, never three 3D scenes in a row.
    Left to right, so the first pair of a stretch is the one kept."""
    shown, last, i, n = set(forced), -10 ** 9, 0, len(order)
    while i < n:
        sid = order[i]
        if sid in forced:
            last, i = i, i + 1
            continue
        if (sid in built and i + 1 < n and order[i + 1] in built and i - last > gap
                and not (i + 2 < n and order[i + 2] in forced)):
            shown.update((sid, order[i + 1]))
            last, i = i + 1, i + 2
            continue
        i += 1
    return shown


def shown_scenes(project, n: Optional[int] = None, compiled: Optional[dict] = None,
                 raw: Optional[dict] = None) -> set:
    """The built 3D scenes the video shows (see pair_pattern)."""
    raw = raw if raw is not None else _raw_status(project, n)
    picks = picks_of(project)
    # A slide its free scene (or the hook's film) plays on is that program's: the captions and labels of a scene
    # built there before stood over the film (2026-12-27).
    import explainer_freescene as _free
    built = {k for k, v in raw.items() if v == "built"} - _free.on_slides(project.data)
    forced = {k for k in built if picks.get(k) == "scene"}
    # Model world is a 3D-first look (user, 2026-12-03: built scenes rested as slides): every built
    # scene shows, not pairs.
    if _xv().project_look(project) == MODEL_WORLD:
        return {k for k in built if picks.get(k) != "slide"}
    return pair_pattern(_order(project, n, compiled), built - set(picks), forced)


def slide_status(project, n: Optional[int] = None) -> dict:
    """{id: status} for every section the user can pick for: built (a 3D
    scene), rest (built, but a slide on Auto to keep 3D scenes in pairs),
    kept (Claude kept it a slide), stale (changed since; flat until updated),
    missing (no decision yet, or the user asked for 3D on a slide Claude had
    kept) or off (it stays a slide: the user's pick, or a demo or photo slide
    left on Auto)."""
    raw = _raw_status(project, n)
    compiled = None
    if n is None or n == project.data.get("current"):
        try:            # the order the video plays them in (intro and video slides between)
            compiled = project.compile()
        except Exception:
            compiled = None
    shown = shown_scenes(project, n, compiled, raw=raw)
    picks = picks_of(project)
    able = set(scene_sources(project, n)) - {k for k, v in picks.items() if v == "slide"}
    lone = lone_slides(_order(project, n, compiled), [k for k, v in raw.items() if v in ("missing", "stale")],
                       able, picks)
    return {k: ("rest" if (v == "built" and k not in shown) or k in lone else v) for k, v in raw.items()}


def lone_slides(order: list, ids, able: set, picks: dict) -> set:
    """Of `ids`, the slides on Auto with no 3D-able slide next to them. On Auto
    3D scenes come in pairs, so such a slide would only rest as a slide: it is
    not built, and it does not count as waiting to be built (user, 2026-11-29:
    the panel said "1 not built yet" while Update said up to date). The user's
    "3D scene" pick always builds."""
    pos = {sid: i for i, sid in enumerate(order)}
    out = set()
    for k in ids:
        if picks.get(k) == "scene" or k not in pos:
            continue
        if not any(0 <= pos[k] + d < len(order) and order[pos[k] + d] in able for d in (-1, 1)):
            out.add(k)
    return out


def _raw_status(project, n: Optional[int] = None) -> dict:
    """slide_status before the pairing (built for every built scene)."""
    picks = picks_of(project)
    srcs = scene_sources(project, n)
    store = project.data.get("scenes3d") or {}
    out = {}
    for sid in choosable(project, n):
        rec = store.get(sid)
        if sid not in srcs:
            out[sid] = "off"
        elif not rec:
            out[sid] = "missing"
        elif rec.get("src") != srcs[sid]:
            out[sid] = "stale"
        elif rec.get("keep"):
            out[sid] = "missing" if picks.get(sid) == "scene" else "kept"
        else:
            out[sid] = "built"
    return out


def summary(project, n: Optional[int] = None) -> dict:
    """How many of a version's sections have an up-to-date 3D decision:
    built (a 3D scene) or kept (it stays a slide on the board); per slide
    under "ids", and the user's picks."""
    try:
        status = slide_status(project, n)
        kinds = scene_kinds(project, n)
    except Exception:
        status, kinds = {}, {}
    on = [k for k, v in status.items() if v != "off"]
    return {"total": len(on), "ready": sum(1 for k in on if status[k] in ("built", "kept", "rest")),
            "stale": [k for k in on if status[k] == "stale"],
            "missing": [k for k in on if status[k] == "missing"],
            "built": sum(1 for k in on if status[k] == "built"),
            "kept": sum(1 for k in on if status[k] == "kept"),
            "rest": sum(1 for k in on if status[k] == "rest"),
            "scenes": sum(1 for v in kinds.values() if v == "scene"),
            "props": len(project.data.get("scenes3d_props") or []),
            "ids": status, "picks": {k: v for k, v in picks_of(project).items() if k in status},
            # ↺ Undo 3D edit: the scenes the last Revise with Claude changed, while it can still be put back.
            "undo": undo_info(project),
            # The people in the built scenes whose own model is not made yet (a stand-in shows).
            "people_missing": people_missing(project),
            # 🖼 The things the 2D scenes show as model pictures that the library has no model of yet.
            "things_missing": things_missing(project),
            # When a description last changed (an edit keeps the counts): the preview reloads on it.
            "stamp": round(max([float((project.data.get("scenes3d") or {}).get(k, {}).get("made") or 0)
                                for k in status] + [float(project.data.get("scenes3d_models_at") or 0)]), 3)}


def people_missing(project) -> list:
    """The people in this video's built 3D scenes whose own model is not made yet (a stand-in shows):
    their names, each once."""
    if _xv().project_look(project) != MODEL_WORLD:
        return []
    out, seen = [], set()
    for rec in (project.data.get("scenes3d") or {}).values():
        spec = (rec or {}).get("spec") if isinstance(rec, dict) else None
        for o in (typeset(spec).get("objects") if spec else None) or []:
            name = o.get("text") or ""
            if o.get("kind") != "model" or not _m3d().is_person(name) or name in seen:
                continue
            seen.add(name)
            got = _m3d().models_for([o]).get(_m3d().key_of(name))
            if not _m3d().person_ok(got):
                out.append(_m3d().person_parts(name)[0] or name)
    return out


def set_thing(project, sid: str, key: str, fields: Optional[dict] = None, add: Optional[list] = None) -> dict:
    """Change one thing of a built 3D scene by hand, with no Claude call (user, 2026-12-14, of a hard
    drive that should be the model's weights and a clipboard that should be a check or a cross):
    `fields` (kind, text, label, color, size) go on the thing `key`; each of `add` is one more thing
    ({key, kind, ...}; a place left out is beside `key`). One undo step (↺ Undo 3D edit)."""
    allowed = ("kind", "text", "label", "color", "size", "logo", "screen")
    with project.lock:
        store = project.data.get("scenes3d") or {}
        old = store.get(sid)
        if not isinstance(old, dict) or not isinstance(old.get("spec"), dict):
            raise ValueError("That scene has no 3D scene.")
        spec = copy.deepcopy(old["spec"])
        objs = spec.get("objects") or []
        o = next((x for x in objs if x.get("key") == key), None)
        if o is None:
            raise ValueError("That scene has no such thing.")
        for k, v in (fields or {}).items():
            if k in allowed:
                o[k] = v
        for i, extra in enumerate(add or []):
            if not isinstance(extra, dict) or len(objs) >= MAX_OBJECTS:
                continue
            new = {**o, "moves": [], **{k: v for k, v in extra.items() if k in allowed + ("key", "x", "z", "lift", "turn")}}
            new.setdefault("key", f"{key}{i + 2}")
            if "x" not in extra:
                new["x"] = float(o.get("x") or 0) + 0.95 * (i + 1)
            objs.append(new)
        spec["objects"] = objs
        spec = clean_spec(spec)
        if o.get("kind") not in KINDS:
            raise ValueError("Unknown kind of thing.")
        stamp = time.time()
        store[sid] = {**old, "spec": spec, "made": stamp, "edit": stamp, "edited": "by hand"}
        project.data["scenes3d"] = store
        project.data["scenes3d_undo"] = {"at": stamp, "notes": f"{sid}: {key} changed by hand", "was": {sid: old}}
    project.save()
    return {"scene": sid, "things": [x.get("key") for x in spec["objects"]]}


def model_names(project) -> list:
    """The models this video's built 3D scenes name, each once."""
    out = []
    for rec in (project.data.get("scenes3d") or {}).values():
        spec = (rec or {}).get("spec") if isinstance(rec, dict) else None
        for o in ((spec or {}).get("objects") or []):
            name = str((o or {}).get("text") or "").strip() if isinstance(o, dict) and o.get("kind") == "model" else ""
            if name and name not in out:
                out.append(name)
    return out


def things_missing(project) -> list:
    """The models this video's scenes ask for that the library has none of: their names, each once. The things
    of the built 3D scenes (nothing shows in their place: a video made on another computer came without its
    models, 2026-12-19) and the model pictures of the 2D scenes (an outline shows). Meshy makes each one."""
    _m3d().unpack(project.dir)                  # (the models the video carries come first)
    out = [n for n in model_names(project) if not _m3d().is_person(n) and not _m3d().load(n)]
    try:
        models = (project.compile().get("models") or {}) if project.data.get("current") else {}
    except Exception:  # noqa: BLE001
        return out
    return out + [m["name"] for m in models.values() if not m.get("has") and m["name"] not in out]


def swap_model(project, old: str, new: str, ids: Optional[list] = None) -> dict:
    """Another model for a thing in the built 3D scenes (user, 2026-12-08: "change the 3D graphic for Patch ...
    it should look like a bandaid or clothing patch not a red suitcase"). Every model thing described as `old`
    in the scenes `ids` (all scenes when none are given) is described as `new` from now on; its place, size,
    label and words stay. Nothing is made here: make_models makes the new model (Meshy) when the library has
    none. One undo step. Returns {"changed": [[scene, key], ...], "new": the text kept}."""
    old_key = _m3d().key_of(old or "")
    new = re.sub(r"\s+", " ", str(new or "")).strip()[:160]
    if not old_key or not new:
        raise ValueError("Say which model to change and what it becomes.")
    if _m3d().key_of(new) == old_key:
        raise ValueError("That is the model it already is.")
    want = {str(i) for i in ids or []}
    changed = []
    with project.lock:
        store = project.data.get("scenes3d") or {}
        for sid, rec in store.items():
            if (want and sid not in want) or not isinstance(rec, dict) or not isinstance(rec.get("spec"), dict):
                continue
            for o in rec["spec"].get("objects") or []:
                if isinstance(o, dict) and o.get("kind") == "model" and _m3d().key_of(o.get("text") or "") == old_key:
                    o["text"] = new
                    changed.append([sid, o.get("key")])
        if not changed:
            raise ValueError("No thing in those 3D scenes is that model.")
        project.data["scenes3d_models_at"] = time.time()
    project.save()
    return {"changed": changed, "new": new}


def make_models(project, client, cancel=None, status: Callable = lambda *a, **k: None,
                log: Callable = lambda *a, **k: None) -> dict:
    """Make the models the built 3D scenes use that the library does not have (a named person whose
    own figure is not made yet). No scene is written again: Meshy makes each model once."""
    mw = _xv().project_look(project) == MODEL_WORLD
    specs = [typeset(rec["spec"]) if mw else rec["spec"]
             for rec in (project.data.get("scenes3d") or {}).values() if isinstance(rec, dict) and rec.get("spec")]
    # 🖼 and the things the 2D scenes show as model pictures
    flat = things_missing(project)
    if flat:
        specs = specs + [{"kicker": "", "title": "", "objects": [{"kind": "model", "text": n} for n in flat]}]
    res = _build_models(project, client, specs, status, log, cancel)
    with project.lock:
        project.data["scenes3d_models_at"] = time.time()          # (the preview reloads: see summary()["stamp"])
    project._compiled = None                                       # (the 2D scenes take their new pictures)
    project.save()
    left = people_missing(project)
    msg = (f"{len(res.get('made') or [])} 3D model(s) made: {', '.join(res.get('made') or [])[:200]}." if res.get("made")
           else "No new 3D model was made.")
    if res.get("failed"):
        msg += f" Not made: {', '.join(res['failed'])[:160]}."
    if left:
        msg += f" Still a stand-in: {', '.join(left)[:160]}."
    return {**summary(project), "message": msg}


SCHEMA_WORLD = _world_schema()
SCHEMA_FIELDS = {"scenes": schema_fields(SCHEMA), "world": schema_fields(SCHEMA_WORLD)}


def schema_for(look: str) -> dict:
    """The schema of a 3D build or edit in this look."""
    return SCHEMA_WORLD if look == MODEL_WORLD else SCHEMA


def clean_props(props) -> list:
    """The world's props, clamped to what the engine draws. A prop is a dict, or (Model world) one string:
    its kind, or "kind: a word or two"."""
    out = []
    for o in (props or [])[:MAX_PROPS]:
        if isinstance(o, str):
            kind, _, text = o.partition(":")
            o = {"kind": re.sub(r"[^a-z_]", "", kind.strip().lower().replace(" ", "_")), "text": text.strip()}
        if not isinstance(o, dict) or o.get("kind") not in PROP_KINDS:
            continue
        color = str(o.get("color") or "").strip()
        out.append({"kind": o["kind"], "color": color if _HEX.match(color) else "",
                    "text": _text(o.get("text"), 24),
                    "logo": re.sub(r"[^a-z0-9_-]", "", str(o.get("logo") or "").lower())[:30],
                    "shape": o.get("shape") if o.get("shape") in SHAPES else ""})
    return out


def world_props(project) -> list:
    """The props Claude picked for this video's 3D worlds ([] before a build)."""
    return clean_props(project.data.get("scenes3d_props"))


_GFX_NUM = re.compile(r"-?\d[\d,]*(?:\.\d+)?|-?\.\d+")
_GFX_ARROW = re.compile(r"\s*(?:->|→|=>|\bto\b)\s*")


def _gfx_figure(text: str) -> Optional[dict]:
    """A figure as a person writes it: "$2.5M" is prefix "$", 2.5 with one decimal, suffix "M"."""
    text = (text or "").strip()
    m = _GFX_NUM.search(text)
    if not m:
        return None
    raw = m.group(0).replace(",", "")
    try:
        num = float(raw)
    except ValueError:
        return None
    return {"num": num, "prefix": text[:m.start()].strip()[:6], "suffix": text[m.end():].strip()[:14],
            "dec": min(3, len(raw.split(".")[1]) if "." in raw else 0),
            # thousands are set apart when the figure was written so, or is long (a year is not: "2027")
            "group": "," in m.group(0) or abs(num) >= 10000}


# 💬 A quote that is read out, on the 3D scene (user, 2026-12-22: "if you are reading a tweet on a 3D scene with the
# post on screen or slightly off of it make sure to put the quote somewhere over the 3D scene and highlight along
# with the script instead of just reading it as the scene will just pause" ... "The viewer will get bored just
# listening"). The app finds the quoted words in the scene's narration itself (no Claude request, so every 3D
# scene has it, old and new): a card over the scene with the quote, each word lit as it is spoken.
READ_MIN_WORDS = 6          # a shorter quote ("Yes.") is a thing in the scene, not a card to read
READ_MIN_WORDS_X = 2        # ... but a short line from a post on X is that post: it is shown (its card stays READ_SHORT_SECS)
READ_SHORT_SECS = 2.6
READ_MAX_WORDS = 90
_READ_RE = re.compile(r'[“"]([^“”"]{12,})[”"]')
_READ_WHO_RE = re.compile(r"((?:[A-Z@][\w@.'’-]*)(?: [A-Z][\w.'’-]*){0,3})(?:'s| ’s)? (?:own words|wrote|writes|said|says|posted|replied|answered|added)\b")
_READ_FROM_RE = re.compile(r"\b(?:from|by) (?:the account |an account called |Senator |Sen\. )?(@?[A-Z][\w@.-]*(?: [A-Z][\w.-]*){0,2})")
_READ_NOT_NAMES = {"he", "she", "they", "it", "that", "this", "that account", "the account", "the post", "the", "then", "and",
                   "also", "on", "one", "later", "the same day", "his", "her"}


_READ_OWN_RE = re.compile(r"\b((?:[A-Z@][\w@.'’-]*)(?: [A-Z][\w.'’-]*){0,2}) (?:shared|quoted|reposted|posted|answered|replied to) "
                          r"(?:it|that|this|them|the post|that post)\b[^.!?]{0,40}\b(?:his|her|their) own words\b")


_READ_REL_RE = re.compile(r"\b(?:to|from|by|of|answer(?:ed|ing)|quot(?:ed|ing)) (?:the account |an account called |a post (?:from|by) )?"
                          r"(@?[A-Za-z][\w@.-]*(?: [A-Z][\w.-]*){0,2}),? who (?:wrote|writes|said|posted|asked)[,: ]*$")


def read_who(before: str) -> str:
    """Who wrote the quote, from the words before it; "" when the words do not name them (no label beats a wrong one)."""
    before = (before or "")[-260:]
    # "Elon shared it with his own words:" — the words are the sharer's, not the account named a sentence before
    # (the card over an added scene said the quoted account wrote Elon's line).
    own = _READ_OWN_RE.search(re.split(r"(?<=[.!?”\"])\s+", before)[-1])
    if own:
        who = own.group(1).strip()
        return "Elon Musk" if who.lower() in ("elon", "musk") else who[:40]
    # "Elon replied to saprmarks, who wrote," — the one who wrote is the one named just before "who", not Elon.
    rel = _READ_REL_RE.search(before)
    if rel and rel.group(1).strip().lower() not in _READ_NOT_NAMES:
        return rel.group(1).strip()[:40]
    hits = [m.group(1).strip() for m in _READ_WHO_RE.finditer(before)]
    who = hits[-1] if hits else ""
    if who.lower() in _READ_NOT_NAMES or not who:
        # "... a post from the account C_3C_3. That account wrote:" names them one sentence back.
        back = [m.group(1).strip() for m in _READ_FROM_RE.finditer(before)]
        who = re.split(r"[.!?] ", back[-1])[0] if back and re.search(r"\b(?:that|the) account\b[^.!?]{0,30}$", before, re.I) else ""
    who = re.split(r"[.!?] ", who)[-1]            # (a name never runs over a sentence's end)
    who = re.sub(r"['’]s$", "", who).strip(" .,:;")
    return "" if who.lower() in _READ_NOT_NAMES else who[:40]


_READ_X_RE = re.compile(r"\b(?:posts?|posted|reposted|tweet(?:ed|s)?|repl(?:y|ied)|answered|shared|quoted|on X|account)\b", re.I)


def read_cards(spoken: str, tl, floor: float, limit: float, shift: float, t0: float, t1: float) -> list:
    """The quotes read out in this scene: [{"who", "t", "t1", "words": [[word, time], ...]}], each word at the
    time it is spoken (the scene's clock). A quote the timed words do not have gets no card."""
    out = []
    if tl is None or not getattr(tl, "toks", None):
        return out
    import bisect
    tok = __import__("explainer_video").tokens
    for m in _READ_RE.finditer(spoken or ""):
        shown = [w for w in m.group(1).split() if w]
        # A short line from a post on X ("Try it out! @Bot") gets its card too: with no card the post was only spoken
        # (user, 2026-12-23: "the newly added 3D scene here has an Elon post that is only spoken and not shown").
        on_x = bool(_READ_X_RE.search((spoken or "")[:m.start()][-420:]))
        least = READ_MIN_WORDS_X if on_x else READ_MIN_WORDS
        if not (least <= len(shown) <= READ_MAX_WORDS):
            continue
        said = [w for w in shown if tok(w)]
        if len(said) < least:
            continue
        hit = tl.find(" ".join(said[:5]), floor=floor, limit=limit)
        if not hit or hit[2] != "exact":
            continue
        i = bisect.bisect_left(tl.starts, hit[0] - 0.001)
        words, last = [], hit[0]
        for w in shown:
            n = len(tok(w))
            if n and i < len(tl.toks):
                last = tl.toks[i][1]
                i += n
            words.append([w, round(min(t1, max(t0, last + shift)), 3)])
        end = tl.toks[min(i, len(tl.toks)) - 1][2] + shift
        start = words[0][1]
        if len(said) < READ_MIN_WORDS:
            end = max(end, start + READ_SHORT_SECS)             # (long enough to read; the scene's end still cuts it)
        if end - start < 1.0 or start >= t1 - 0.5:
            continue
        # (a quote from a post on X carries the X logo: user, 2026-12-23, "this graphic needs to have the X logo on it")
        out.append({"who": read_who((spoken or "")[:m.start()]), "t": round(start, 3), "t1": round(min(t1, end), 3), "words": words,
                    "x": on_x})
        floor = hit[1]
    return out


def flat_reads(compiled: dict, skip=()) -> list:
    """The quotes read out on the flat scenes added later (a new slide with its own voice): [{"id", "t0", "t1",
    "reads"}], for the page to show the same card as over a 3D scene (user, 2026-12-23, of a post scene added later
    and switched to a slide: it must "get the post screenshot and quote like the others"). `skip`: the scenes that
    play in 3D (they have the card already)."""
    out = []
    skip = {str(x) for x in skip or ()}
    for sl in compiled.get("slides") or []:
        if not sl.get("new_slide") or str(sl.get("id")) in skip or sl.get("role"):
            continue
        spoken = str(sl.get("spoken") or "")
        if not _READ_RE.search(spoken):
            continue
        try:
            t0, t1 = float(sl["t0"]), float(sl["t1"])
            lead = float(sl.get("lead") or 0)
            secs = max(0.5, (t1 - t0) - lead - float(sl.get("trail") or 0))
            vt = _xv().voice_timeline(_xv().talk_timeline(spoken, secs, sl.get("talk_words")).words, t0 + lead)
            reads = read_cards(spoken, vt, max(0.0, t0 - 0.6), t1 + 1.0, 0.0, t0, t1)
        except Exception:  # noqa: BLE001 - the slide plays without the card
            continue
        if reads:
            out.append({"id": str(sl["id"]), "t0": round(t0, 3), "t1": round(t1, 3), "reads": reads})
    return out


def gfx_data(kind: str, value: str) -> Optional[dict]:
    """What a corner graphic shows, read from its value; None when the value does not fit the kind."""
    value = _text(value, 160)
    if kind == "number":
        return {"text": value[:16]} if value else None
    if kind in ("counter", "money"):
        parts = [x for x in _GFX_ARROW.split(value) if x.strip()]
        to = _gfx_figure(parts[-1]) if parts else None
        if not to:
            return None
        start = _gfx_figure(parts[0]) if len(parts) > 1 else None
        if kind == "money" and not to["prefix"] and not re.search(r"[$€£¥]|dollar|usd|eur", to["suffix"], re.I):
            to["prefix"] = "$"
        return {"from": start["num"] if start else 0.0, "to": to["num"], "prefix": to["prefix"], "suffix": to["suffix"],
                "dec": max(to["dec"], start["dec"] if start else 0), "group": to["group"], "set": bool(start)}
    if kind in ("meter", "progress"):
        parts = [x for x in re.split(r"\s*(?:/|\bof\b|\bout of\b)\s*", value) if x.strip()]
        lvl = _gfx_figure(parts[0]) if parts else None
        if not lvl:
            return None
        full = _gfx_figure(parts[1]) if len(parts) > 1 else None
        top = full["num"] if full and full["num"] > 0 else (100.0 if lvl["suffix"].startswith("%") or lvl["num"] > 1 else 1.0)
        suffix = lvl["suffix"] if not full else f" / {parts[1].strip()[:10]}"
        return {"value": lvl["num"], "max": max(top, lvl["num"]) if lvl["num"] > 0 else top, "prefix": lvl["prefix"],
                "suffix": suffix, "dec": lvl["dec"], "group": lvl["group"]}
    if kind == "bars":
        rows = []
        for part in re.split(r"\s*[|;\n]\s*|,\s+(?=\D)", value):
            nums = list(_GFX_NUM.finditer(part))
            if not nums:
                continue
            m = nums[-1]
            label, shown = part[:m.start()].strip(" :-–"), part[m.start():].strip()
            money = re.search(r"[$€£¥]$", label)
            if money:                                   # "2024 $1.2B": the sign is the figure's
                label, shown = label[:-1].strip(" :-–"), money.group(0) + shown
            try:
                num = float(m.group(0).replace(",", ""))
            except ValueError:
                continue
            if label:
                rows.append({"label": label[:22], "value": num, "text": shown[:12]})
        return {"rows": rows[:5]} if len(rows) >= 2 else None
    if kind == "timeline":
        stops = []
        for part in re.split(r"\s*[|;\n]\s*", value):
            part = part.strip()
            if not part:
                continue
            when, _, what = part.partition(":")
            stops.append({"when": when.strip()[:14], "what": what.strip()[:34]})
        return {"stops": stops[:5]} if len(stops) >= 2 else None
    return None


def clean_overlays(overlays) -> list:
    """A section's corner graphics, clamped to what the page draws; one that does not read is dropped."""
    out, keys = [], set()
    for g in overlays if isinstance(overlays, list) else []:
        if not isinstance(g, dict) or g.get("kind") not in GFX_KINDS or len(out) >= MAX_GFX:
            continue
        value = _text(g.get("value"), 160)
        if gfx_data(g["kind"], value) is None:
            continue
        key = re.sub(r"[^A-Za-z0-9_-]", "", str(g.get("key") or ""))[:20] or f"g{len(out) + 1}"
        while key in keys:
            key += "x"
        keys.add(key)
        color = str(g.get("color") or "").strip()
        out.append({"key": key, "kind": g["kind"], "corner": g.get("corner") if g.get("corner") in GFX_CORNERS else "auto",
                    "at": _text(g.get("at"), 80), "title": _text(g.get("title"), 32), "value": value,
                    "note": _text(g.get("note"), 44), "color": color if _HEX.match(color) else ""})
    return out


def clean_spec(spec: dict) -> dict:
    """Clamp a description to what the engine draws."""
    objs, keys = [], set()
    for o in (spec.get("objects") or [])[:MAX_OBJECTS]:
        kind = o.get("kind") if o.get("kind") in KINDS else ""
        if not kind:
            continue
        key = re.sub(r"[^A-Za-z0-9_-]", "", str(o.get("key") or ""))[:20] or f"o{len(objs) + 1}"
        while key in keys:
            key += "x"
        keys.add(key)
        color = str(o.get("color") or "").strip()
        objs.append({
            "key": key, "kind": kind,
            "x": _num(o.get("x"), -5, 5, 0), "z": _num(o.get("z"), -3, 3, 0),
            "lift": _num(o.get("lift"), 0, 3, 0), "size": _num(o.get("size"), 0.4, 2.2, 1),
            "turn": _num(o.get("turn"), -180, 180, 0),
            "color": color if _HEX.match(color) else "",
            "label": _text(o.get("label"), 28),
            "text": _text(o.get("text"), 90 if kind in ("chart", "scoreboard", "sheet") else 80 if kind == "model"
                          else 60 if kind in ("podium", "whiteboard", "sign") else 40),
            "screen": _text(o.get("screen"), 140) if kind in ("model", "laptop", "monitor", "phone") else "",
            "logo": re.sub(r"[^a-z0-9_-]", "", str(o.get("logo") or "").lower())[:30],
            "shape": o.get("shape") if o.get("shape") in SHAPES else "",
            "at": _text(o.get("at"), 80),
            "enter": o.get("enter") if o.get("enter") in ENTERS else "pop",
            "loop": o.get("loop") if o.get("loop") in LOOPS else "none",
            "moves": [{"at": _text(m.get("at"), 80), "x": _num(m.get("x"), -5, 5, 0), "z": _num(m.get("z"), -3, 3, 0),
                       "lift": _num(m.get("lift"), 0, 3, 0), "size": _num(m.get("size"), 0.4, 2.2, 1),
                       "turn": _num(m.get("turn"), -180, 180, 0)}
                      for m in (o.get("moves") or [])[:MAX_MOVES] if isinstance(m, dict) and _text(m.get("at"), 80)],
            "leave": _text(o.get("leave"), 80),
            "leave_how": o.get("leave_how") if o.get("leave_how") in LEAVES else "shrink",
        })
    links = []
    for ln in (spec.get("links") or [])[:MAX_LINKS]:
        a, b = str(ln.get("from") or ""), str(ln.get("to") or "")
        if a in keys and b in keys and a != b:
            links.append({"from": a, "to": b, "at": _text(ln.get("at"), 80),
                          "style": "arc" if ln.get("style") == "arc" else "dots"})
    cams = []
    for c in (spec.get("camera") or [])[:MAX_CAMERA]:
        focus = str(c.get("focus") or "all")
        cams.append({"at": _text(c.get("at"), 80) or "start",
                     "focus": focus if focus in keys else "all",
                     "zoom": _num(c.get("zoom"), 1, 2.6, 1), "orbit": _num(c.get("orbit"), -50, 50, 0),
                     "shot": c.get("shot") if c.get("shot") in SHOTS else "wide"})
    look_at = str(spec.get("look_at") or "")
    strip = __import__("explainer_video").strip_chapter_prefix      # no chapter label on screen
    return {"kicker": strip(_text(spec.get("kicker"), 30)), "title": strip(_text(spec.get("title"), 60)),
            "setting": spec.get("setting") if spec.get("setting") in SETTINGS else "site",
            "place": re.sub(r"[^A-Za-z0-9_-]", "", str(spec.get("place") or ""))[:24],
            # What the user may ask of a section's camera (see CLOSEUP_MIN): how near, and on which one thing.
            "closeup": _num(spec.get("closeup"), CLOSEUP_MIN, CLOSEUP_MAX, 1),
            "look_at": look_at if look_at in keys else "",
            "objects": objs, "links": links, "camera": cams,
            "overlays": clean_overlays(spec.get("overlays")),
            "world": clean_world(spec.get("world"), keys)}


def clean_world(world, keys=None) -> list:
    """A section's world actions (WORLD_FX), at most MAX_WORLD, each once. `on` is a thing's key in this section
    or an earlier one of its place, which the page looks up; with `keys` given, a key no object has is kept only
    when it looks like a key (the thing may stand from an earlier beat)."""
    out, seen = [], set()
    for w in (world or []) if isinstance(world, list) else []:
        if not isinstance(w, dict) or w.get("fx") not in WORLD_FX or w["fx"] in seen:
            continue
        seen.add(w["fx"])
        color = str(w.get("color") or "").strip()
        out.append({"fx": w["fx"], "at": _text(w.get("at"), 80),
                    "on": re.sub(r"[^A-Za-z0-9_-]", "", str(w.get("on") or ""))[:20],
                    "until": "" if w["fx"] in WORLD_QUICK else _text(w.get("until"), 80),
                    "color": color if _HEX.match(color) else ""})
        if len(out) >= MAX_WORLD:
            break
    return out


def world_cue(w: dict, t: float, when) -> dict:
    """One world action for the page: its start `t`, and `until` (None: it lasts to the end of its place; the
    words of `until` are looked up in the same section, from `when`)."""
    end = None
    if w.get("until"):
        end = round(max(t + 0.6, when(w["until"], t + 0.6)), 3)
    return {"fx": w["fx"], "on": w.get("on") or "", "color": w.get("color") or "", "t": round(t, 3), "until": end}


def _world_text() -> str:
    return "\n".join(f"  {k}: {v}" for k, v in WORLD_FX.items())


def _m3d():
    import explainer_models3d as m3d
    return m3d


def _build_models(project, client, specs: list, status, log, cancel) -> dict:
    """The custom 3D models these scenes use that the library does not have yet (one Claude
    call each); their cost is added to the project's. Never fails the 3D build."""
    try:
        res = _m3d().ensure_models(client, specs, status, log, cancel)
    except Exception as e:  # noqa: BLE001
        log(f"⚠️ Custom 3D models skipped: {str(e)[:160]}", "warning")
        return {"made": [], "failed": {}, "usage": []}
    for u in res.get("usage") or []:
        if u:
            project.add_usage(u)
    return res


def _back_to_back(prev: dict, cur: dict) -> bool:
    """Two 3D scenes that play one after the other: on the video's clock, or on the narration's when only a hold
    (a video slide, a new slide that is not a 3D scene) plays between them (user, 2026-12-08: "after I added a
    video after scene ... it changed the rendered 3D scene and now it does not look good": the things the two
    scenes share were no longer the same things, so the place's line of things was laid out again)."""
    if abs(float(cur.get("t0") or 0) - float(prev.get("t1") or 0)) < 0.25:
        return True
    a, b = prev.get("n1"), cur.get("n0")
    return a is not None and b is not None and abs(float(b) - float(a)) < 0.25


def _shift_of(slide: dict, compiled: dict) -> float:
    """Seconds the intro and the video slides before it moved this slide."""
    clock = (compiled or {}).get("clock") or {}
    if clock.get("gaps") is None:
        intro = clock.get("intro") or {}
        clock = {"gaps": [intro] if intro else []}
    try:
        t0 = float(slide.get("t0") or 0)
        return sum(float(g.get("dur") or 0) for g in clock["gaps"]
                   if t0 >= float(g.get("next0", g.get("wall1")) or 0) - 1e-3)
    except (TypeError, ValueError):
        return 0.0


def _kit_text() -> str:
    return "\n".join(f"- {k}: {v}" for k, v in KINDS.items())


def _gfx_text() -> str:
    return "\n".join(f"  - {k}: {v}" for k, v in GFX_KINDS.items())


# What a model shows on its own face (user, 2026-12-08: "when you use a laptop make sure to put the symbol, icon,
# logo, or text on the screen to represent that thing"; "for code shows the code icon </> on the paper or on
# screen not blank paper or blank screen"; "for code assistant use the Claude Code Logo"). The scene's writer
# sets `screen`; for scenes written before that, the app reads it from the thing's name and label.
_DEVICE = re.compile(r"\b(laptop|notebook computer|monitor|computer screen|desktop computer|smartphone|phone|tablet)\b", re.I)
_PAPER = re.compile(r"\b(paper|papers|pages?|sheets?|printout|documents?|notepad|clipboard)\b", re.I)
_CODE_WORD = re.compile(r"\b(code|coding|source code|software|program)\b", re.I)


_PIC_SCREEN = re.compile(r"\b(laptop|notebook computer|macbook|monitor|computer screen|desktop computer|computer|imac|"
                         r"television|tv|tablet|ipad|smartphone|phone|iphone)\b", re.I)
_PIC_DEVICE_NAMES = (("laptop|notebook computer|macbook", "laptop"), ("tablet|ipad", "tablet"),
                     ("smartphone|phone|iphone", "phone"), ("television|tv", "TV"),
                     ("monitor|computer screen|desktop computer|computer|imac", "computer"))


def devices_of(objects: list) -> list:
    """The things in a scene whose screen can show a picture: [{"key", "name", "label"}] in the scene's own
    order. name is laptop, tablet, phone, TV or computer."""
    out = []
    for o in objects or []:
        text = str(o.get("text") or "")
        if o.get("kind") != "model" or not o.get("key") or not _PIC_SCREEN.search(text) or _m3d().is_person(text):
            continue
        name = next((n for pat, n in _PIC_DEVICE_NAMES if re.search(rf"\b({pat})\b", text, re.I)), "screen")
        out.append({"key": str(o["key"]), "name": name, "label": str(o.get("label") or "")})
    return out


def scene_devices(project) -> dict:
    """{slide id: devices_of(its 3D scene)} for every scene that has a device: what the picture's
    "In 3D" menu offers."""
    out = {}
    for sid, rec in (project.data.get("scenes3d") or {}).items():
        devs = devices_of(((rec or {}).get("spec") or {}).get("objects") or []) if isinstance(rec, dict) else []
        if devs:
            out[str(sid)] = devs
    return out


def picture_on_screen(objects: list, pic: Optional[dict]) -> tuple:
    """(the scene's objects, the key of the thing whose screen shows the user's picture or "").

    A picture the user set to a screen (user, 2026-12-15: "if I add a picture to a scene I want to be able to
    put it on the screen of the laptop or computers in the 3D animations"; 2026-12-16: "I want to be able to
    add a picture to a device on the 3D scene anytime I need") is shown by a device of the scene: a laptop,
    a computer, a TV, a tablet or a phone. in3d is "screen" (the scene's first device) or "screen:<key>" (the
    one the user picked; when the scene no longer has it, the first). The easel that held the picture is
    left out. A scene with no device gets a laptop where the easel stood. Any other picture stays on its easel."""
    objects = list(objects or [])
    where = str((pic or {}).get("in3d") or "")
    if not pic or not where.startswith("screen"):
        return objects, ""
    devs = devices_of(objects)
    want = where.split(":", 1)[1] if ":" in where else ""
    dev = next((d for d in devs if d["key"] == want), None) or (devs[0] if devs else None)
    if dev is not None:
        return [o for o in objects if o.get("kind") != "picture"], dev["key"]
    easel = next((o for o in objects if o.get("kind") == "picture"), None)
    if easel is None:
        return objects, ""
    laptop = {**easel, "kind": "model", "text": "laptop", "label": "", "color": "", "screen": "picture",
              "size": max(1.3, float(easel.get("size") or 1.3))}
    return [laptop if o is easel else o for o in objects], str(laptop.get("key") or "")


def face_of(o: dict, logos: Optional[dict] = None) -> tuple:
    """(what a model shows on its face, True when the face is paper). ("", False): nothing is drawn on it."""
    if not isinstance(o, dict) or o.get("kind") != "model":
        return "", False
    name, label = str(o.get("text") or ""), str(o.get("label") or "")
    if _m3d().is_person(name):
        return "", False
    device, paper = bool(_DEVICE.search(name)), bool(_PAPER.search(name)) and not _DEVICE.search(name)
    shows = str(o.get("screen") or "").strip()
    if device:
        import explainer_brands as _xb
        kind = next((k for k, rx in _xb._KIND_RX.items() if rx.search(label)), "")
        # The user's own logo for the product wins over the code symbol the writer put there (user,
        # 2026-12-09: "for code assistant please let me upload a logo e.g. claude code and put that in the
        # center of the screen"); steps or a checklist the writer wrote stay.
        if kind and ((logos or {}).get(kind) or {}).get("file") and not re.match(r"(?i)\s*(steps|checklist)\s*:", shows):
            shows = f"logo: {kind}"
    if not shows and device:
        if kind:
            shows = "</>"
        elif _CODE_WORD.search(label):
            shows = "</>"
        elif label:
            shows = label
    if not shows and paper and (_CODE_WORD.search(name) or _CODE_WORD.search(label)):
        shows = "</>"
    if not shows or not (device or paper):
        return "", False
    return shows[:140], paper


def modelize(spec: dict) -> dict:
    """Model world: every physical kit object becomes a Meshy model with a plain, reusable name
    (its drawn words go on its label). Graphics (plates, signs, charts, arrows, logos) and printed
    things (sheets, newspapers, calendars) stay kit: the app typesets them."""
    objs = []
    for o in spec.get("objects") or []:
        base = KIT_MODEL.get(o.get("kind"))
        if base:
            label = o.get("label") or (o.get("text") or "")[:28]
            # (a device keeps what its screen shows: the app draws it on the model's screen)
            shows = (o.get("screen") or o.get("text") or "") if o.get("kind") in ("laptop", "monitor", "phone") else ""
            o = {**o, "kind": "model", "text": base, "label": label, "color": "", "screen": str(shows)[:140]}
        elif o.get("kind") == "model":
            # A named person the writer described ("Full Name: how they look"): the channel keeps that look,
            # so the same person is the same figure in every scene and every video.
            who, look = _m3d().person_parts(o.get("text") or "")
            if who:
                _m3d().save_person(who, look)
                kept = _m3d().person_text(who)
                if kept:
                    o = {**o, "text": kept, "label": o.get("label") or who}
        objs.append(o)
    return typeset({**spec, "objects": objs})


# Printed matter a model was asked for (user, 2026-12-03: a Meshy newspaper read "DELAYE?", a modelled
# forecast report was "terrible - why can't we do a large forecast sheet or chart?"): the app typesets
# these itself, large and sharp. Meshy and the picture maker cannot spell.
_QUOTED = re.compile(r'["\u201c]([^"\u201d]{1,60})["\u201d]')
_IS_NEWS = re.compile(r"\b(newspaper|front page|tabloid|broadsheet)\b", re.I)
_IS_CALENDAR = re.compile(r"\bcalendar\b", re.I)
_IS_SHEET = re.compile(r"\b(report|essay|memo|document|documents|cheat sheet|checklist|printout|research papers?|"
                       r"white ?paper|printed (?:paper|papers|page|pages|sheet|sheets|post|article|study|brief|forecast)|"
                       r"contract|transcript|manuscript|briefing|leaflet|flyer|poster|press release)\b", re.I)
_NOT_PRINT = re.compile(r"\b(laptop|monitor|screen|tablet|phone|printer|shredder|folder|binder|cabinet|desk|"
                        r"clipboard|envelope|box|shelf|rack|robot|person|man|woman)\b", re.I)
_ON_SCREEN = re.compile(r"\b(laptop|monitor|screen|tablet|phone|app|website)\b", re.I)     # shown on a device: the device is the thing
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_PLAIN_SHEETS = {"report", "paper", "papers", "essay", "document", "documents", "memo", "page", "pages", "sheet",
                 "research report", "research paper", "research papers", "printout", "post", "article", "study", "brief"}


def _calendar_text(name: str, label: str) -> str:
    """What a calendar shows: its quoted words, else the date in its label, else the date in its name."""
    for src in ([m.strip() for m in _QUOTED.findall(name)] + [label, name]):
        src = (src or "").strip()
        if not src:
            continue
        year = re.search(r"\b(19|20)\d\d\b", src)
        mon = re.search(r"\b(" + "|".join(_MONTHS) + r")[a-z]*\b", src, re.I)
        day = re.search(r"\b([0-3]?\d)(?:st|nd|rd|th)?\b(?!\d)", re.sub(r"\b(19|20)\d\d\b", " ", src))
        if mon:
            return " ".join(x for x in (mon.group(1)[:3].upper(), day.group(1) if day else "", year.group(0) if year else "") if x)
        if year:
            return year.group(0)
    return ""


def _sheet_title(name: str, label: str) -> str:
    quoted = [m.strip() for m in _QUOTED.findall(name) if m.strip()]
    if quoted:
        return " | ".join(quoted[:2])
    core = re.sub(r"^(a|an|the)\s+", "", name.strip(), flags=re.I)
    core = re.sub(r"\b(printed|stack of|folded|stapled|thick|thin)\b\s*", "", core, flags=re.I)
    core = re.split(r"\b(with|showing|titled|that|open to|on)\b", core, maxsplit=1, flags=re.I)[0].strip(" ,")
    # Capitals for plain words only: "AI" stays "AI". A name that says nothing ("report") takes the label.
    if not core or core.lower() in _PLAIN_SHEETS:
        return (label or "").strip() or (core.capitalize() if core else "Report")
    return " ".join(w if any(c.isupper() for c in w) else w.capitalize() for w in core[:40].split())


def typeset(spec: dict) -> dict:
    """A model that is really a printed thing becomes the typeset kit kind for it (sheet, newspaper,
    calendar), with its words as text. Other objects are untouched; applied twice it changes nothing."""
    objs = []
    for o in spec.get("objects") or []:
        kind, name, label = o.get("kind"), str(o.get("text") or ""), str(o.get("label") or "")
        if kind == "document":
            o = {**o, "kind": "sheet", "text": (name or label or "Report")[:90]}
        elif kind == "model" and name and _m3d().is_person(name):
            # A person stays a person (never a printed thing). One with a generic name whose label names
            # someone the channel has a look for is that person's own model ("a lab leader in a dark suit"
            # labelled "Dario Amodei" was a grey office block, user 2026-12-04).
            if not _m3d().person_parts(name)[0]:
                # (its key names them where it has no label: the writer labels a person once, then carries the key)
                own = _m3d().person_text(label) or _m3d().person_text(str(o.get("key") or ""))
                if own:
                    o = {**o, "text": own}
        elif kind == "model" and name and not _ON_SCREEN.search(name):
            quoted = [m.strip() for m in _QUOTED.findall(name) if m.strip()]
            if _IS_NEWS.search(name):
                o = {**o, "kind": "newspaper", "text": (quoted[0] if quoted else label or "NEWS")[:40], "color": ""}
            elif _IS_CALENDAR.search(name):
                o = {**o, "kind": "calendar", "text": _calendar_text(name, label)[:40], "color": ""}
            elif _IS_SHEET.search(name) and not _NOT_PRINT.search(name):
                o = {**o, "kind": "sheet", "text": _sheet_title(name, label)[:90], "color": ""}
            elif quoted:
                # Any other thing asked to carry words: the thing is made without them (a model never
                # carries letters) and the words go on its label, which the app prints.
                o = {**o, "text": _m3d().unlettered(name)[:80], "label": (label or " ".join(quoted))[:28]}
        objs.append(o)
    return {**spec, "objects": objs}


_STORY = """TELL IT AS A STORY (user, 2026-12-03: "I want the whole scene to shift and move like it is telling a story")
- A scene is 2 to 4 beats on the narration's words, not a still life. Each beat changes the picture:
  - moves: an object goes somewhere new on the words that say so (at = those words; x, z, lift, size, turn = where it ends up). Things walk toward each other, line up, stack (lift), grow (size), turn to face something, cross the stage. A scene longer than 4 seconds has at least two moves; nothing important stands still from start to end.
  - leave: an object leaves on the words that end its part (leave = those words, leave_how shrink, drop, slide or rise), so later objects take the stage. Not everything stays to the end.
  - camera: one move per beat, a different shot each time: wide (the whole set), hero (low and close on the focus, looking up), close (tight on the focus), top (from above, for a layout or a race), track (glides sideways past the focus), orbit (circles the focus). Start wide, end on the point.
- Keep the shot clear: never move an object between the camera (the front, z 3) and what the camera is on; things cross behind or beside it. Leave room: two objects are never on the same spot at the same time.
- Prefer movement to links: one link at most, only for something that really flows.
- setting: the set the scene plays on, picked by what the narration is about: desk (a walnut desktop with a sheet of paper, a ruler and a pencil: documents, money, deals, reading), notebook (a gridded notebook page: a plan, a list, a sketch, a timeline), map (green terrain with rivers: land, routes, regions, where things are), site (sand with a marked site: building, a launch site, a factory going up), studio (a clean grey cyclorama: a product, one object on show), lab (a dark tech floor with light strips: AI, compute, research), city (white model buildings: companies, markets), night (a dark ground under stars: the future, risk, deadlines).

ONE WORLD (user, 2026-12-03: "these are all part of the same video with different scene setups and animations that connect")
- The 3D scenes are places in one world. When two 3D scenes follow each other, the camera travels from the first place to the next over the ground between them. Plan them as a journey: the setting changes when the topic changes (the desk for the lease papers, then the map for the land, then the site where it is built).
- A thing that matters in both scenes (the truck, the rocket, the robot) uses exactly the same kind and text in both: it drives over from the last place into the next instead of appearing again. Give it a spot near the front of the new scene and let it move on from there.
"""

_FOLLOW = ("Sections that follow each other are played one after another at the same spot: the camera stays down, "
           "the objects of one leave as the next ones come in. So each must stand on its own: never rely on objects "
           "from the section before.")
_FOLLOW_MODEL_WORLD = ("Sections that follow each other in the same place are beats of one continuous scene: the things "
                       "stay on stage from beat to beat (see PLAN THE WORLD FIRST). A new place stands right beside the "
                       "last one.")

_MODEL_WORLD = """MODEL WORLD (this video's look): EVERY PHYSICAL THING IS A MODEL
- Every object that is a thing (a device, a vehicle, a building, furniture, a person, a robot, money, a document) is kind model, with text naming exactly that thing. No kit stand-ins next to them: kit kinds are only for graphics (plate for a number, sign, chart, scoreboard, gauge, arrow_up, arrow_down, check, cross, question, star, bubble, brand, picture, network, weights, cloud, pin).
- AN OUTCOME IS A MARK, NOT AN OBJECT (user, 2026-12-14, of "Pass or fail?" shown as a clipboard: "this 3D object should be a green check or red X graphic"). Pass or fail, yes or no, allowed or blocked, true or false, kept or broken, approved or refused: kind check (green) for the good outcome and kind cross (red) for the bad one, large; an open question between the two is a check and a cross side by side (label on one, "" on the other). Never a clipboard, a form, a stamp or a box for an outcome.
- SOFTWARE AND DATA ARE NOT HARDWARE (user, 2026-12-14, of "Model weights" shown as a hard drive: "model weights should be something like AI and numbers"). Model weights, parameters, a trained model, a checkpoint or "the model's file" is kind weights (the panel of numbers), never a hard drive, a USB stick, a disk, a server or a box. An AI model or "the AI" is kind network. Code is a laptop or a monitor whose screen shows </>.
- A THING MUST MAKE SENSE WITHOUT ITS LABEL (user, 2026-12-11, of a blank white box that stood for "who qualifies" and for "your verdict": "this object does not make sense"). A model is a thing the narration names, or the plain everyday object a viewer links to that idea at once: a rule or who qualifies = a clipboard with a checklist or a rule book; a verdict or a judgement = a balance scale or a gavel; a question with no thing = only the sign and the question mark, no model. No loose symbol for an abstract idea (a ballot box when nobody votes, a box, a crate, a parcel, a pedestal). Never a clear, glass, acrylic, transparent or plain white thing: it is made as a blank white block. Say the thing's real colours and material in its text (wood, brass, steel, red, blue).
- Each model is ONE compact object, as a prop maker would sell it: "a server rack with blinking blue lights", not "a server room"; "a desk calendar", not "an office". Build a bigger place from several models (three server racks in a row is a data center aisle).
- People are models too. A person with no name is generic ("a researcher in a white lab coat", "a man in a suit at a podium"). A real person the narration names (a CEO, a researcher, an author) is a model of THAT person: text = "Full Name: how they look", with the features people know them by (hair, glasses, beard, build, what they usually wear), for example "Dario Amodei: a man in his forties with short curly dark brown hair and round glasses, in a navy cardigan over a white T-shirt"; label = their name. Use exactly the same text every time that person appears. Never a building, a logo, a desk or a generic suit for a named person.
- Reuse plain names for common things ("a desk calendar", "a gold trophy cup", "a modern smartphone") so the same model serves every video; name the script's specific things precisely ("SpaceX Starship rocket").

PLAN THE WORLD FIRST (user, 2026-12-03: "The 3D world needs to be better planned and assume all scenes will be 3D", "they need to tell a story like a connected timeline", the opening was "very jumpy, too many screen switches")
- 3D BY DEFAULT (user, 2026-12-04: "all scenes by default 3D unless it's truly clear that it should be a slide or potentially a 2D scene"). Every section below is a 3D scene (keep_slide false). Keep a slide ONLY when it is plainly the right form: a long quote read word for word, a list of five or more items, a dense table. When in doubt, build it in 3D. MIX THE FORMS (user, 2026-12-11: "use best judgement on which scene make more sense as a 2D or slide style instead of 3D e.g. if the 3D scene is nearly identical to the scene before, after or earlier/later in the video mix it up"): 3D is the default, not a rule. When this section's 3D scene would look nearly the same as the scene before or after it, or as an earlier or later one (the same place and the same things, with nothing new to pop up), set keep_slide true so its slide or 2D scene plays instead. Never keep two sections in a row flat for this reason, and never the first scene of a place. Flat material does not make a section a slide: a figure goes on a plate or a chart, a line of text on a sheet, a sign or a whiteboard, and the user's clip, picture, article or presenter sits in its own spot or on the movie screen while the scene plays.
- PLACES. Before writing any scene, split the sections, in order, into a few places (place = a short id: "desk", "lab", "map2"). A place is one set where 3 to 8 sections in a row play as beats of ONE continuous scene: the camera never cuts and the things stay on stage. The whole opening before the first chapter card is one place. Start a new place only when the topic moves on (a new chapter, a new subject): the camera then travels there. All sections of a place have the same place id and the same setting.
- BEATS. Inside a place each section is the next beat, not a new stage: repeat the things that stay (the same key, kind and text; the same x, z to stay put, or new ones to glide there), add one or two new things for this section's point, and leave out what is done (it shrinks away). Never rebuild the stage from nothing inside a place; never show the same thing twice in one beat.
- THE CAST. Plan 12 to 20 models for the whole video and reuse them with exactly the same text: the report, the calendar, the lab's rack come back whenever they are spoken about, also in a later place. Do not invent a new object for every sentence.
- A FULL PLACE (user, 2026-12-03: the objects were "small, hard to read details, barren"; "each scene should be rich, tell the story"). A place is a model base plate about 8 wide and 5 deep: keep everything within x -4 to 4 and z -2.6 to 2.6. 4 to 7 things on it at any time, in two rows (some at the back, z -2 to -0.8; the newest and most important at the front, z 0.4 to 2), 1.6 to 2.2 apart, not one line across. Never one object alone on an empty plate.
- THE PATH (user, same day: "move to next scene right off of camera, almost peeking so you can see the journey the story is taking"). The places stand side by side along one path; the place after the one on screen already shows at the edge of the frame. So a place's FIRST beat brings its two or three key models in at once (at "+0.1" to "+1.2"), and they tell at a glance what that place is about. The place before stays standing as its last beat left it.
- A SCREEN SHOWS THE THING, NEVER NOTHING (user, 2026-12-08: a laptop labelled "Your step" for "the step at the end of this video" was "too generic ... you should have a dialog box on the screen of the laptop with check boxes or numbered steps"). A laptop, monitor, phone or tablet model has screen = what its screen shows, and the app draws that sharp on the model's own screen. Write it from the script's own words, one of: "steps: First thing | Second thing | Third thing" (numbered steps, 2 to 4, each 2 to 5 words); "checklist: One | x Two | Three" (tick boxes; "x " ticks one); "</>" (code); "logo: key" (a brand or product logo, the brand key); or a short title ("Status page | All systems normal"). The label over a device then names it only when that adds something; never a bare generic label with a blank screen. Things that are not a device or paper have screen "".
- CODE SHOWS THE CODE SYMBOL (user, same day: "for code shows the code icon </> on the paper or on screen not blank paper or blank screen"). Whatever stands for code, written code or a program carries "</>": a laptop or monitor with screen "</>", or printed code as a model of paper ("a tall stack of printed code pages") with screen "</>", which the app prints on its top sheet. An AI coding assistant is a laptop with screen "logo: code-assistant" (the app shows the logo of the product the user picked, or "</>" until there is one).
- COUNTRIES AND CITIES ARE MAPS (user, same day: "for cities or countries render those geographically ... a map object in shape of the country and you can use a star where the city is"). A country the narration names is a model of its map: text = "a thick flat cut-out map in the true outline shape of <Country>, one plain colour, standing upright facing forward, no text, no flag". The app colours the map, never white (user, 2026-12-10): set color to red "#e5484d" for a rival or hostile state in the story (China, Russia, North Korea, Iran), green "#3cc878" or blue "#4c8dff" for a European country (neighbours get different ones), blue for the United States, and another clear colour for any other country. A city is its country's map with a star ON the map: kind star at the map's x and z, size 0.5, with the city's name as its label. The app sets the star on the map's face where the city lies, so always put the country's map in the same scene as the star (or earlier in the same place). Several countries in one place: one map each, side by side. Never a generic skyline, pin or building for a named country or city.
- PRINTED THINGS ARE TYPESET, NOT MODELLED (user, 2026-12-03: a modelled newspaper read "DELAYE?", a modelled report was "terrible - why can't we do a large forecast sheet or chart?"). Anything whose point is its words or its numbers is one of these kinds, which the app prints large and sharp: sheet (a report, a paper, an essay: text "TITLE | the one line to highlight", the script's exact words), newspaper (text: its headline, 1 to 3 words), calendar (text: the date or year it shows), chart (its numbers), plate (a number and its caption), sign and whiteboard (a complete phrase: never cut a sentence short). Never ask for a model of a report, a paper, a newspaper, a calendar or a poster, and never put words in a model's text: models cannot spell. Never ask for a blank or empty thing.
- A section shorter than 3 seconds is one quick beat: one new thing (or one move), no camera change beyond a small glide.
- THE WORLD ACTS (user, 2026-12-20: "all it is a bunch of objects on the path that get highlighted as the talking happens ... we need to have some action or animation in the 3D that gives the environment more life and more applicability and context based on what's being read and not just objects popping up"). The place is not a shelf for the things: it reacts to the story. world lists what the PLACE does on the narration's words, built by the app around a thing. Kinds:
{world_kinds}
  Fields: fx (a kind above); at (the exact spoken words that make it happen, 3 to 6 copied from this section's narration, or "+seconds"); on (the key of the thing it starts from or happens to, in this section or an earlier beat of the place; "" = the whole place; launch, spotlight and wall need a thing); until (the words in this section on which a lasting one ends, "" = it lasts to the end of the place; quake and pulse play once, so ""); color ("#rrggbb" for crack, flood, flow, spread, shower and power_on when the story has a colour: red #e5484d for danger or a bad turn, green #3cc878 for growth, gold #f5b83d for money, blue #4c8dff for data and AI; "" = the app's own).
  ACT OUT THE LINE, LITERALLY. Pick the action a viewer would read as the sentence itself, from its verb: "came online", "switched on", "is spreading" = power_on or spread; "built", "expanded", "scaled to" = build_up; "broke", "failed", "fell apart", "cracked" = crack; "flooding", "drowning in", "everywhere" = flood; "poured into", "flows to", "feeds" = flow or shower; "warned", "threat", "risk", "under fire" = storm; "breakthrough", "the future", "finally" = dawn; "the one thing", "here is the catch" = spotlight; "shocked", "crashed", "rocked" = quake; "launched", "took off", "soared" = launch; "announced", "released", "dropped" = pulse; "banned", "blocked", "restricted", "a moat" = wall. Examples: "xAI built Colossus in one hundred twenty two days" = build_up on the data center, then power_on on it at "the cluster came online"; "Starship exploded over the Gulf" = quake on Starship with a pulse; "AI slop is flooding every feed" = flood, red; "investors poured six billion dollars into xAI" = shower on the xAI logo, gold; "Washington blocked chip exports" = wall on the chip.
  ACT OUT THE SUBJECT, NEVER A VERDICT (the creator, 2026-12-20, of the weekly Elon update: it reports what he posted about AI on X this week, topic by topic, and takes no side). An action shows what the narration says happened or what a post is about; it never judges a claim or a person. storm, crack, quake and dawn only when the narration itself says that thing (a warning was issued, something broke, a crash, a breakthrough was announced), not to make a post look good or bad. A post that is read out or quoted (a sheet titled as a post on X) gets a pulse on its sheet on the words that introduce it, at most once a chapter; its subject gets the action that fits it (Grok training on a new cluster = power_on on the data center; Optimus shown working in a factory = build_up; a Starship flight = launch).
  HOW MANY. About two of every three sections get one world action, on the words that carry their point (MAX two in a section). A place's first beat gets one that says at a glance what the place is about. Do not put the same kind on two sections in a row, and do not use a kind that undoes the mood of the line (no dawn on bad news). A lasting action changes the place for the beats that follow, so plan it as part of the place's story: storm over the risk, then dawn when the fix arrives (until ends the storm); cracks that stay while the story is about the damage.
- THE CAMERA IS THE APP'S (user, 2026-12-04: "the camera is still moving too much and too fast -- we need less distractions so the viewer can focus"). In this look the app moves the camera itself: it holds on a group of about three neighbouring things and pushes in slowly, then makes one slow move to the next group. The camera list is not used: return one entry (at "start", focus "all", zoom 1, orbit 0, shot wide). Two fields steer it for a section: closeup (1 = as the app frames it; use 1 unless the user's notes ask for something else; 1.2 to 1.5 = nearer, slowly, so words on a thing can be read; 0.8 = more of the place) and look_at (the key of the one object the camera centres on in this section, "" = the group).
"""
_MODEL_WORLD = _MODEL_WORLD.replace("{world_kinds}", _world_text())


def _reference(look: str = "") -> str:
    """The stage, the kit, the fields and how to compose a scene (both prompts)."""
    return f"""THE STAGE
A flat ground seen from the front and a little above. x runs from -5 (left) to 5 (right); z from -3 (back, far) to 3 (front, near). A bot is 1 tall, a person 0.9, a house 1.5, a building 2.5, a car 2 long, a tree 1.6, a laptop 1.2 wide, a browser window 2.2 wide. Objects stand on the ground (lift 0); clouds, browser windows, speech bubbles and badges float (lift 1 to 2.5).

THE KIT (kind: what it is)
{_kit_text()}

FIELDS
- key: a short id (b1, hub, cloud). kind: from the kit. x, z: where it stands. lift: height above the ground. size: 0.6 to 1.8 (1 is normal). turn: degrees it turns to the left (positive) or right; 0 faces the camera.
- color: "#rrggbb" or "". Use the scene's own colours (the HTML), the design colours (#f5b83d gold, #f05252 red, #3cc878 green, #4c8dff blue, #a78bfa purple, #5dbea3 teal) or a brand colour.
- label: a pill over the object, 1 to 3 words, the scene's own names ("Research Bot", "You"); "" for none. text: words drawn on the object itself (sign, whiteboard, laptop, monitor, browser, document, shop, bubble, calendar); "" otherwise. logo: the brand key for kind brand; "" otherwise. shape: a bot's shape; "" otherwise.
- at: the spoken words that bring it in, copied exactly from this scene's narration (3 to 6 words), or "+seconds" after the object before it (after the scene starts, for the first). enter: pop, drop (falls in), rise (grows from the ground), slide (moves in from the left), grow (bars and stacks). loop: none, float, spin (gears, coins), bob.
- links: dotted connectors for something that flows (tasks, data, money, messages) from one object to another; style dots on the ground or arc through the air; at = the words that start it, or "+seconds" after the scene starts.
- camera: 1 to 4 moves; at = spoken words, "start", or "+seconds" after the scene starts. The first is "start" on "all" at zoom 1. Then move in on the object being talked about (focus = its key, zoom 1.4 to 2.2) on its words, and back out to "all" for a summing-up line. orbit: -35 to 35 degrees around the scene, for variety between moves.
- kicker and title: the scene's caption, 2 to 6 words each, from its own text ("" when it has none). A kicker is a short label in capitals (STEP 4, THE CLAIM); a title is the point in plain words. Never the word "Chapter", a chapter number, or the script's chapter heading: the viewer never sees the script's chapters. Never "Roz's verdict", "The verdict", "Roz's call", "Roz's recommendation" or "Roz's take" either (the creator, 2026-12-11: stop calling it Roz's verdict and tell the story): the kicker names what the scene shows.
- place: the id of the place this section plays in ("" for a scene on its own).
- closeup and look_at: used in the Model world look only (see there); in every other look return closeup 1 and look_at "".
- overlays: the section's corner graphics (see CORNER GRAPHICS); [] for none.
- AN EMOJI ANSWER (a person answered a post with only an emoji: a laughing face, a one hundred): show the exact emoji CHARACTER, in a bubble's or a screen's text (for example text "😂"), on the words that say what the person did. Never its name in words ("laughing emoji") and never a second label that says what it means.
- A ONE-WORD ANSWER (a person answered a post with a word or two: "Yes", "True"): show that exact reply text in a bubble's or a screen's text, on the words that say what the person did ("agreed"). No second label that says what it means.
- A QUOTE THAT IS READ OUT: the app itself puts the quoted words on a card over the scene and lights each word as it is spoken. Do not add a thing, a sign or a card with the same quote; keep the scene moving behind it (a thing comes in or moves on the quote's own words about every 3 to 5 seconds), so the picture never just sits while a post is read.
- world: what the place itself does on the narration's words, used in the Model world look only (see THE WORLD ACTS); [] in every other look.
- moves: [{{at, x, z, lift, size, turn}}] where the object goes and on which words ([] when it stays put). leave: the words it leaves on ("" when it stays); leave_how: shrink, drop, slide or rise. setting: studio, lab, city, night or site. camera shot: wide, hero, close, top, track or orbit.

COMPOSITION
- Keep the scene's idea, metaphor and labels; build it from kit objects. Leave out words and drawings the kit cannot show.
- Act it out: when something moves from one place to another (work, data, money, customers), show it with a link on the words that say so; when a number grows, use a chart with enter grow or an arrow_up. When the narration compares numbers (scores, prices, shares), give the chart those numbers in its text so they show on the bars.
- 3 to 10 objects. One clear hero near the front middle, the others around it. Keep about 1.4 apart; tall things further back. Use the whole stage width.
- Bring the hero in first, on the section's first few words, so the stage is never empty for long; cue each other object on the first words that name it. Anything not named comes in with the one before it ("+0.4" after).
- Never draw or describe a brand logo: kind brand with the logo key. Never a real person's likeness: person figures are generic.

CORNER GRAPHICS (user, 2026-12-04: "graphics overlays on the corner that show counters, meters, numbers, bars, timelines, dollars ... a solid graphic on top of the 3D scene")
- An overlay is a flat, solid card the app draws in a corner of the frame, on top of the 3D scene, for a figure the narration states. The app animates it: a count runs up, a dial or a bar fills, bars grow, dates come one by one. Kinds:
{_gfx_text()}
- Fields: key (a short id; give the next section the same key and kind to keep the card up while its figure moves on, e.g. a count that goes from 12 to 40 to 90); kind; corner (auto lets the app pick a free corner; or top-left, top-right, bottom-left, bottom-right); at (the exact spoken words that state the figure, 3 to 6 of them, or "+seconds"); title (what the figure is, 1 to 4 words: "TOKENS PER DAY"); value (as its kind says, the script's exact figures); note (a few words under it: a source, a date, "up from 12%"; "" for none); color ("#rrggbb" accent, or "").
- Use one when the narration states a figure that matters: an amount of money, a percentage, a count, two to five figures set against each other, a run of dates. One card at a time (two only when the narration sets two figures against each other); [] in a section that states no figure. Never invent a figure or round it differently from the script.
- A corner graphic is for a figure that runs, fills or is compared. A figure that names a thing in the scene (a date on a calendar, a headline, a plate standing by the thing it counts) stays on that thing; do not show the same figure in both.

THE SCRIPT'S OWN THINGS (user, 2026-12-02: "I want more customized 3D objects being rendered through each scene")
- When the narration names a specific product, vehicle, machine, building, device or site (Starship, the launch tower, Optimus, a Cybertruck, an H100 chip, the Colossus data center, a named factory), show THAT thing with kind model and its precise name in text, not a generic kit stand-in (not rocket for Starship, not bot for Optimus, not car for a Cybertruck, not datacenter for Colossus). The app builds each one as a custom 3D model and reuses it whenever the same text comes back, so name the same thing the same way in every scene.
- EVERY 3D scene has one model as its hero (user, 2026-12-03: "Where are the custom objects?"): the thing the scene is about, front middle, large. When the line names no thing, pick the most concrete real-world object that shows its point and describe it precisely, like a prop maker would: "a stack of printed AI research papers with red ink notes", "a glass-walled AI lab server aisle with blue lights", "a brass countdown clock on a desk", "a 2027 desk calendar with one date circled in red", "a humanoid robot researcher at a lab bench", "a government hearing room podium with microphones". Never a kit kind as the hero; never an abstract idea ("AI progress") as the text.
- Kit objects only support the hero (people, coins, a chart, a sign, a stat plate, labels). At most one model per scene unless the narration names two things.
- Use the same text for the same thing across the video ("SpaceX Starship" every time, not "Starship" in one scene and "the SpaceX rocket" in the next).

THE RIGHT THINGS (user, 2026-11-30: too many bots, be more creative)
- A bot stands only for an AI agent or a bot: software that does a job for someone, or the video's own named bot. Never use a bot for AI in general, a model, compute, chips, data, a company, a benchmark or a person. If the slide's drawing has bots for something else, replace them with the thing itself.
- Show the thing itself, in a fitting kit object: an AI model or "the AI" is a network (or a chip, a lightbulb for an idea); model weights or parameters are weights (never a hard drive or a box); compute, GPUs and training are chip, server and datacenter; a score, a test or a benchmark is a chart with its numbers, a scoreboard, a document (the test paper) or a gauge; a ranking is a podium, a ladder or a scoreboard; winning is a trophy or a medal; accuracy is a target; a trade-off is a scale; a hard goal is a mountain or a flag; speed is a gauge or a clock; money is coins, cash or a bank; users and teams are person and crowd; research is magnifier and document; a launch is a rocket; growth or a drop is a chart or an arrow.
- Be inventive with the kit: build a small metaphor from several objects (a race of cars for a leaderboard, a ladder with people on its rungs, a scale with coins on one side and a clock on the other, a mountain with a flag and a crowd at its foot). Vary: do not give two scenes in a row the same hero kind, and use many different kinds across the video.

{_STORY}
{_MODEL_WORLD if look == MODEL_WORLD else ""}"""


def world_so_far(project, skip: Optional[set] = None, order: Optional[list] = None) -> str:
    """The 3D scenes already built, in playing order, and the models the channel already has: a
    build of a few sections joins them (the same places, the same things) instead of starting a
    world of its own and paying for near copies of models that exist (2026-12-03: one scene
    switched to 3D made four new models beside three it could have used)."""
    store = project.data.get("scenes3d") or {}
    skip = skip or set()
    ids = [k for k in (order or list(store)) if k in store and k not in skip and (store[k] or {}).get("spec")]
    rows, cast = [], []
    for sid in ids:
        spec = store[sid]["spec"]
        things = []
        for o in spec.get("objects") or []:
            text = (o.get("text") or "").strip()
            if o.get("kind") == "model" and text and text not in cast:
                cast.append(text)
            things.append(f'{o.get("key")}: {o.get("kind")}' + (f' "{text}"' if text else "")
                          + f' at x {float(o.get("x") or 0):.1f}, z {float(o.get("z") or 0):.1f}')
        rows.append(f'<built id="{sid}" place="{spec.get("place") or sid}" setting="{spec.get("setting") or ""}">'
                    + "; ".join(things) + "</built>")
    try:
        have = [m["name"] for m in _m3d().library() if m.get("mesh") and m.get("name")]
    except Exception:  # noqa: BLE001 - no library is no cast
        have = []
    # A thing asked for blank or empty is not offered again (it told nothing; see WORDS ON THINGS).
    dull = re.compile(r"\b(blank|empty)\b", re.I)
    # Nor a printed thing: the app typesets those itself now (see typeset).
    is_model = lambda n: typeset({"objects": [{"kind": "model", "text": n}]})["objects"][0]["kind"] == "model"   # noqa: E731
    cast = [n for n in cast if not dull.search(n) and is_model(n)]
    extra = [n for n in have if n not in cast and not dull.search(n) and is_model(n)][:60]
    if not rows and not extra:
        return ""
    out = ["THE WORLD SO FAR"]
    if rows:
        out.append("These sections are already built as 3D scenes (in playing order, with the sections below between them). "
                   "Fit the new ones in: a new section next to a built one on the same subject takes that scene's place id and "
                   "setting and repeats the things that stay (the same key, kind and text, the same x and z); otherwise it "
                   "opens a place of its own.\n" + "\n".join(rows))
    if cast or extra:
        out.append("THE CAST. These models exist already. When one of them is the thing you need, use its text EXACTLY, "
                   "letter for letter (a new wording makes and pays for a new model):\n"
                   + "\n".join(f"- {n}" for n in cast + extra))
    return "\n".join(out) + "\n"


def _task(items: list, props: bool = True, look: str = "", world: str = "", notes: str = "") -> str:
    rows = []
    for it in items:
        mark = ' user="3d"' if it.get("user3d") else ""
        if it.get("picture"):
            mark += f' picture="{it["picture"][0]}x{it["picture"][1]}"'
        asked = "".join(f"\nUSER NOTE: {n}" for n in it.get("notes") or [])
        rows.append(f"<section id=\"{it['id']}\" kind=\"{it.get('kind') or 'scene'}\" from=\"{it['n0']:.1f}\" "
                    f"to=\"{it['n1']:.1f}\"{mark}>\n"
                    f"NARRATION: {it['spoken']}{asked}\nHTML:\n{it['raw']}\n</section>")
    n_notes = sum(1 for it in items if it.get("notes"))
    notes = (notes or "").strip()
    notes_rule = ""
    if notes or n_notes:
        notes_rule = "\nTHE USER'S NOTES\n"
        if notes:
            notes_rule += ("The user asked for this across the video. Follow it in every section it applies to:\n"
                           f"{notes[:2000]}\n")
        if n_notes:
            notes_rule += (f"{n_notes} section(s) below carry USER NOTE lines: what the user asked for when they changed that "
                           "section's 3D scene before. The section is built again now; keep honouring each note that still applies.\n")
    n_slides = sum(1 for it in items if it.get("kind") == "slide")
    n_user = sum(1 for it in items if it.get("user3d"))
    n_pic = sum(1 for it in items if it.get("picture"))
    pic_rule = f"""
PICTURES
{n_pic} section(s) below are marked picture="WxH": the user added a picture to that slide (a screenshot of a post, a chart, a photo). If you build it as a scene, put exactly one object of kind picture in it as the hero: front middle (x near 0, z 0.5 to 1.2), size 1.4 to 1.8, turn 0, coming in on the section's first words, with the camera focusing on it (zoom 1.4 to 1.7) while it is talked about. Arrange the other objects around and behind it so none hides it. Do not copy the picture's words onto other objects.
""" if n_pic else ""
    user_rule = f"""
THE USER'S PICKS
{n_user} section(s) below are marked user="3d": the user asked for them as 3D scenes. Build every one of them (keep_slide false), even a quote or a definition: put its exact words on a sign, whiteboard, document or screen object and act out the rest.
""" if n_user else ""
    slide_rule = f"""
SLIDES INTO SCENES
{n_slides} of the sections below are ordinary slides (kind="slide"). In the 3D look a slide is a flat card on a board, which looks like a business deck in a frame. The user wants the 3D look to act the script out instead. Turn a slide into a 3D scene (keep_slide false) when its narration can be acted out by objects: a story or example, people and tools, a team versus a bot, money coming in or going out, growth or a drop, a process or a count of steps, a comparison of two sides, a claim and who made it. Most slides can. Keep it as a slide (keep_slide true, empty objects, links and camera, kicker and title "") only when its point is exact words that objects cannot carry: a quote, a definition, a source citation, a long table. Aim to build at least two out of three slides; when in doubt, build the scene.
A slide built as a scene keeps the slide's message: its headline becomes the kicker and title; its names, numbers and step names go on labels and on the text of signs, whiteboards, screens and documents. Keep every figure exactly as the slide shows it.
""" if n_slides else ""
    props_rule = """
PROPS
Also pick 3 to 6 props: kit objects that stand around the board for the whole video, in place of generic houses, so the world fits the topic (its product, the tools, money, a rocket for a launch, a trophy for a contest; a bot only when the video is about an agent or a bot). Things only: no people, badges, arrows or signs. color: the video's own colours. text: a word or two on a screen, document or shop, else "". logo: a brand key from the context for kind brand, else "". Use a different kind for each prop.
""" if props else "\nPROPS\nReturn an empty props list.\n"
    if props and look == MODEL_WORLD:
        props_rule += ("In this look each prop is ONE string: its kind, or \"kind: a word or two\" for the text on a "
                       "screen, document or shop (for example \"laptop: Grok\"). No colour, logo or shape.\n")
    return f"""TASK: 3D SCENES
The user picked a 3D look. In it, a section can be built as a small 3D diorama instead of the flat drawing: 3D objects stand on the look's ground (a toy town, a night island, a desk, a pop-up book), come in on the spoken words, carry short labels, and the camera flies down to them. Describe each section as objects from the 3D kit. Every illustrated scene (kind="scene") is built: keep_slide false. Return JSON matching the schema, one entry per section, with the section's id.
{_FOLLOW_MODEL_WORLD if look == MODEL_WORLD else _FOLLOW}
{slide_rule}{user_rule}{pic_rule}{notes_rule}{props_rule}
{world}
{_reference(look)}

SECTIONS
""" + "\n\n".join(rows)


def make_scenes_3d(project, client, cancel, status, log, *, ids: Optional[list] = None,
                   force: bool = False, notes: str = "") -> dict:
    """One Claude call: 3D descriptions for the scenes that have none or an old
    one (or only `ids`). `force` builds `ids` again even when they are built
    (🔁 Rebuild all: the newest rules and kit). `notes`: what the user asked for
    across the video (a whole-video revise). A section's own earlier notes (see
    revise_scenes_3d) go with it. Saves them on the project. Returns the summary."""
    xv = _xv()
    srcs = scene_sources(project)
    kinds = scene_kinds(project)
    picks = picks_of(project)
    pics = _xv().pictures_of(project.data)
    # On Auto 3D scenes come in pairs: slide_status already rests a slide with
    # no 3D-able neighbour (see lone_slides), so Claude is not asked to build it.
    # Asked for by id, a slide is built either way.
    if ids is None:
        now = slide_status(project)
        todo = [k for k in srcs if now.get(k) in ("missing", "stale")]
    else:
        now = _raw_status(project)
        todo = [k for k in srcs if k in ids and (force or now.get(k) in ("missing", "stale"))]
    want_props = force or not project.data.get("scenes3d_props")      # a rebuild picks the props again too
    if not todo:
        return {**summary(project), "message": "The 3D scenes are up to date."}
    compiled = project.compile()
    timeline = project.timeline()
    by_id = {s["id"]: s for s in xv.split_sections(project.composition())}
    by_id.update({s["id"]: s for s in insert_sections(project)})        # (the user's new slides)
    slides = {s.get("id"): s for s in compiled.get("slides") or []}
    import explainer_clipscene as _xc
    voiced = _xc.voices(project)
    before = project.data.get("scenes3d") or {}
    items = []
    for sid in todo:
        sl = slides.get(sid)
        if not sl:
            continue
        shift = _shift_of(sl, compiled)
        n0, n1 = float(sl["t0"]) - shift, float(sl["t1"]) - shift
        # 🎙️ A scene made from its clip's words: those words, not the narration's.
        spoken = timeline.window_text(n0, n1)[:1600]
        if sl.get("voice") == "clip" and voiced.get(sid):
            spoken = " ".join(w["text"] for w in voiced[sid])[:1600]
        if sl.get("new_slide"):                    # a new slide speaks its own words, not the narration's
            spoken = str(sl.get("spoken") or "")[:1600]
        items.append({"id": sid, "kind": kinds.get(sid, "scene"), "n0": n0, "n1": n1,
                      "user3d": picks.get(sid) == "scene",
                      "picture": (int(pics[sid].get("w") or 1), int(pics[sid].get("h") or 1)) if sid in pics else None,
                      "notes": _notes_of(before.get(sid)),
                      "spoken": spoken, "raw": by_id[sid]["raw"].strip()[:9000]})
    if not items:
        return {**summary(project), "message": "No scenes to describe."}
    status("scenes3d", f"{xv.model_label()} is building {len(items)} section(s) as 3D scenes…", 0.1)
    look = xv.project_look(project)
    order = _order(project, None, compiled)
    # A long video is built a stretch at a time (one reply cannot hold a hundred scenes); each
    # stretch is given the world built so far, so the places and the cast carry on.
    chunks = [items[i:i + BUILD_BATCH] for i in range(0, len(items), BUILD_BATCH)]
    made, kept, done = [], [], 0
    for ci, chunk in enumerate(chunks):
        def prog(text, base=done, part=len(chunk)):
            if text.startswith("__retry__"):
                status(message=f"{xv.model_label()}: {text[10:]}")
                return
            n = base + min(part, len(re.findall(r'"kicker"\s*:', text)))
            status(message=f"{xv.model_label()} is building the 3D scenes… {n} of {len(items)}",
                   progress=0.1 + 0.8 * min(1.0, n / max(1, len(items))))

        waiting = {it["id"] for later in chunks[ci:] for it in later}        # not built yet in this run
        world = world_so_far(project, skip=waiting, order=order) if look == MODEL_WORLD else ""
        blocks = xv._context_blocks(project, timeline) + [
            {"type": "text", "text": _task(chunk, props=want_props and ci == 0, look=look, world=world, notes=notes)}]
        res = xv.claude_call(client, blocks, max_tokens=min(64000, 8000 + 2600 * len(chunk)), schema=schema_for(look),
                             progress=prog, cancel=cancel)
        project.add_usage(res["usage"])
        if res["stop_reason"] == "max_tokens":
            raise RuntimeError("Claude's 3D scenes were cut off at the token limit. Try again.")
        answer = json.loads(res["text"])
        got = {sc.get("id"): sc for sc in (answer.get("scenes") or []) if isinstance(sc, dict)}
        with project.lock:
            store = dict(project.data.get("scenes3d") or {})
            for it in chunk:
                sc = got.get(it["id"])
                if not sc:
                    continue
                spec = clean_spec(sc)
                if look == MODEL_WORLD:
                    spec = modelize(spec)
                if it["kind"] in ("slide", "scene") and not it["user3d"] and (sc.get("keep_slide") or not spec["objects"]) \
                        and (it["kind"] == "slide" or sc.get("keep_slide")):
                    # Claude kept it a slide: decided, so it is not asked again until it changes.
                    store[it["id"]] = {"src": srcs[it["id"]], "keep": True, "made": time.time(),
                                       **({"notes": it["notes"]} if it["notes"] else {})}
                    kept.append(it["id"])
                    continue
                if not spec["objects"]:
                    continue
                if it["picture"] and not any(o["kind"] == "picture" for o in spec["objects"]):
                    # The user's picture is the point of the slide: it always stands in its scene.
                    spec["objects"] = [{"key": "userpic", "kind": "picture", "x": 0.0, "z": 0.8, "lift": 0.0, "size": 1.5,
                                        "turn": 0.0, "color": "", "label": "", "text": "", "logo": "", "shape": "",
                                        "at": "", "enter": "rise", "loop": "none"}] + spec["objects"][:MAX_OBJECTS - 1]
                store[it["id"]] = {"src": srcs[it["id"]], "spec": spec, "made": time.time(),
                                   **({"notes": it["notes"]} if it["notes"] else {})}
                made.append(it["id"])
            project.data["scenes3d"] = store
            props = clean_props(answer.get("props"))
            if want_props and ci == 0 and props:
                project.data["scenes3d_props"] = props
        project.save()
        done += len(chunk)
    store = dict(project.data.get("scenes3d") or {})
    log(f"\U0001F9CA 3D scenes: {', '.join(made) or 'none'}" + (f"; kept as slides: {', '.join(kept)}" if kept else ""))
    models = _build_models(project, client, [store[i]["spec"] for i in made], status, log, cancel)
    out = summary(project)
    msg = (f"{out['built']} sections are now 3D scenes" + (f", {out['kept']} stay slides" if out["kept"] else "") + "."
           if made or kept else "Claude returned no 3D scenes.")
    if models["made"]:
        msg += f" {len(models['made'])} custom 3D model(s) built: {', '.join(models['made'])[:200]}."
    if models["failed"]:
        msg += f" Not built (a plain stand-in shows): {', '.join(models['failed'])[:160]}."
    if ids is None:
        # Mix the forms: after a whole build, a 3D scene that repeats its neighbours plays as its slide.
        try:
            mixed = apply_variety(project)
            if mixed["flat"]:
                msg += f" {len(mixed['flat'])} play as slides so the video mixes its forms: {', '.join(sorted(mixed['flat']))}."
                log(f"\U0001F500 Scene types mixed: {', '.join(sorted(mixed['flat']))} play as slides")
        except Exception as e:  # noqa: BLE001
            log(f"Scene types were not mixed: {e}")
    return {**out, "made": made, "kept_ids": kept, "message": msg, "models": models}


def editable(project, ids: list) -> list:
    """Of `ids`, the slides that are built 3D scenes now (Revise with Claude edits their 3D description)."""
    status = slide_status(project)
    return [sid for sid in ids if status.get(sid) == "built"]


def _notes_of(rec) -> list:
    """What the user asked of a section's 3D scene before, in their own words, newest last."""
    return [_text(n, 300) for n in ((rec or {}).get("notes") or []) if _text(n, 300)][-MAX_NOTES:]


def _full(spec) -> dict:
    """A stored description with the fields that came later at their plain values (to tell a change from none)."""
    return {"closeup": 1, "look_at": "", "overlays": [], "world": [], **(spec or {})}


def _place_mates(store: dict, chunk: list, order: list) -> list:
    """Model world: the other built 3D scenes that play in one unbroken place with these scenes, in
    playing order. A place is one continuous scene: a thing changed in one section is the same thing
    in the sections around it, so Claude sees them and may change them too."""
    place = lambda k: ((store.get(k) or {}).get("spec") or {}).get("place") or k        # noqa: E731
    built = [k for k in order if (store.get(k) or {}).get("spec")]
    out = []
    for sid in chunk:
        if sid not in built:
            continue
        at = built.index(sid)
        for step in (-1, 1):
            j = at + step
            while 0 <= j < len(built) and place(built[j]) == place(sid):
                if built[j] not in chunk and built[j] not in out:
                    out.append(built[j])
                j += step
    return [k for k in built if k in out][:14]


# What each field does on screen, for an edit. Model world lays things out and moves the camera by
# its own rules (one path, one spot and one life for each thing, holds on groups): an edit that
# moved x and z or the camera list there changed nothing the user could see.
_EDIT_PLAIN = """HOW TO GET WHAT THE USER ASKS
- To see something whole or zoom out: lower the camera zoom (1 shows the whole stage) or move the camera's focus to "all". To go nearer: a camera move on the words, focus = the object's key, zoom 1.4 to 2.2.
- To bring something into view: move it toward the middle (x toward 0, z toward 0) or lower its lift. A speech bubble floats over its object, so keep its x and z the same as that object's.
- Bigger, smaller: size (0.4 to 2.2). Other words: text (on the object) or label (the pill over it). Sooner, later: at (the exact spoken words, 3 to 6 of them from the scene's NARRATION, or "+seconds").
- A new thing: one more object with a new key. A thing gone: leave it out of objects, links and the camera.
- A CORNER GRAPHIC (overlays): a flat card in a corner of the frame, on top of the scene: counter, money, number, meter, progress, bars, timeline. "Add a counter top right that goes to 40% when I say forty percent" = one more entry in overlays (kind counter, corner top-right, value "40%", at those words, a title). Another corner = corner. Off = leave it out of overlays."""
_EDIT_MODEL_WORLD = """HOW A MODEL WORLD SCENE PLAYS (change these fields to get what the user asks; other changes do not show)
- WHERE a thing stands. The app stands the things of a place along one path, left to right, in the order the narration first names them. x and z do not place a thing. To put a thing earlier or later on the path, change its at (the words that bring it in). A thing has one spot and one life in its place: it pops up on its words and stays; it does not travel, and leave is not used.
- WHEN it shows: at = the exact spoken words on which it pops up (3 to 6 words copied from that scene's NARRATION), or "+seconds" after the object before it. "Only when I say X" = at is those words. "From the start" = at "+0.2" on the place's first section.
- HOW BIG: size, 0.4 to 2.2 (1 is normal). "Bigger", "hard to read" = raise the thing's size by 0.3 to 0.6; for words on a sheet, a newspaper, a calendar, a sign or a plate also raise closeup.
- WHAT it is and what it says: kind and text (a model's text names the thing exactly, as a prop maker would: a new wording makes a new model, so keep a text unless the thing itself must change; a sheet's text is "TITLE | the one line to highlight"; a newspaper's is its headline; a calendar's its date; a plate's or a sign's the number or the words on it). label = the pill over it ("" = none). color = "#rrggbb" for kit kinds.
- MARKS (plate, check, cross, question, arrow_up, arrow_down, bubble, brand, pin and the other graphics). A mark is ON a thing when its x and z equal that thing's and its lift is 0; it floats OVER the nearest thing when its lift is 1 or more; a graphic far from every thing with lift 0 stands on the path as a thing of its own. A mark pops on its own words (at). The user wants pops for major emphasis only: to calm a section, take marks out; to stress a point, add one mark on the thing it is about, on the exact words.
- A NEW THING: one more object with a new key (kind model with a precise text for a physical thing; a kit kind for a graphic). A THING GONE: leave it out of objects (and out of links). A thing that came in an earlier section of the place is still standing in the later ones: to take it out of the video, leave it out of every section that has it.
- THE SAME THING IN SEVERAL SECTIONS. In one place the same key and kind is ONE thing on screen through all its sections. When the user wants it bigger, renamed, recoloured or gone, change it the same way in every section that has it (you are given the rest of the place for this).
- THE CAMERA. The app holds on a group of about three neighbouring things and pushes in slowly; the camera list is not used. For a section: closeup = how near (1 = as the app frames it; 1.2 to 1.5 = nearer, slowly, for reading; 1.6 at most; 0.8 = more of the place), look_at = the key of the one thing to centre on ("" = the group). "Closer on the report" = closeup 1.35 and look_at the report's key, in the sections where it is talked about. "Too close", "show more" = closeup 0.8 to 0.9.
- THE SET. setting = the surface the place stands on (desk, notebook, map, site, studio, lab, city, night); the place's first section decides it. place = which sections play as one continuous scene (the same id on sections that follow each other); a new id starts a new place beside the last one.
- moves: a thing may turn or grow a little in its spot on later words (size, turn); it does not go anywhere. links: one at most.
- WHAT THE PLACE DOES (world; see THE WORLD ACTS): the ground cracks, lights switch on, buildings rise, a storm rolls in, a pulse sweeps out, a thing launches. "Make the background do something here", "more life", "show it breaking", "have it light up when I say X" = one entry in world (fx, at = those words, on = the thing's key). "Too much going on" = take world entries out. "Stop the storm when I say X" = until = those words. A lasting one stays for the rest of the place unless until ends it.
- A CORNER GRAPHIC (overlays): a flat, solid card in a corner of the frame, on top of the scene: counter, money, number, meter, progress, bars, timeline (see CORNER GRAPHICS). "Add a counter top right that goes to 40% when I say forty percent" = one more entry in overlays (kind counter, corner top-right, value "40%", at those words, a title). Another corner = corner. A card that stays up over several sections while its figure moves on = the same key and kind in each. Off = leave it out of overlays."""


def revise_scenes_3d(project, client, cancel, status, log, *, ids: list, feedback: str,
                     stills: Optional[dict] = None) -> dict:
    """Claude edits built 3D scenes from the user's notes: what shows, when, how large, what it says,
    which marks, how near the camera; everything else stays. The slide itself is unchanged, so the
    scene stays tied to it. Model world: Claude also sees the rest of each scene's place and may
    change a shared thing there too. The descriptions from before are kept for one ↺ Undo
    (undo_edit), and the notes stay with each section for a later rebuild (make_scenes_3d)."""
    xv = _xv()
    look = xv.project_look(project)
    mw = look == MODEL_WORLD
    srcs = scene_sources(project)
    store = dict(project.data.get("scenes3d") or {})
    targets = [sid for sid in editable(project, ids) if (store.get(sid) or {}).get("spec")]
    if not targets:
        raise RuntimeError("None of those slides is a 3D scene yet.")
    feedback = (feedback or "").strip()
    compiled = project.compile()
    timeline = project.timeline()
    slides = {s.get("id"): s for s in compiled.get("slides") or []}
    order = _order(project, None, compiled)
    pics = xv.pictures_of(project.data)
    import explainer_clipscene as _xc
    voiced = _xc.voices(project)

    def row(sid: str, spec: dict) -> str:
        sl = slides.get(sid) or {}
        shift = _shift_of(sl, compiled)
        n0, n1 = float(sl.get("t0") or 0) - shift, float(sl.get("t1") or 0) - shift
        spoken = timeline.window_text(n0, n1)[:1600]
        if sl.get("voice") == "clip" and voiced.get(sid):          # a scene from its clip's words
            spoken = " ".join(w["text"] for w in voiced[sid])[:1600]
        if sl.get("new_slide"):                                    # a new slide's own words
            spoken = str(sl.get("spoken") or "")[:1600]
        return (f"<scene id=\"{sid}\" from=\"{n0:.1f}\" to=\"{n1:.1f}\">\n"
                f"NARRATION: {spoken}\n"
                f"CURRENT DESCRIPTION: {json.dumps(_full(spec), ensure_ascii=False)}\n</scene>")

    stamp = round(time.time(), 3)
    was, changed, also, cost = {}, [], [], 0.0
    chunks = [targets[i:i + EDIT_BATCH] for i in range(0, len(targets), EDIT_BATCH)]
    for ci, chunk in enumerate(chunks):
        store = dict(project.data.get("scenes3d") or {})
        mates = _place_mates(store, chunk, order) if mw else []
        mates = editable(project, mates)             # (only scenes that play now: not one waiting to be built again)
        mates_rule = (", and an entry for a scene under THE REST OF THEIR PLACE only when the notes need a change "
                      "there too (leave the others out)") if mates else ""
        task = f"""TASK: EDIT 3D SCENES
The user watched these 3D scenes in the preview (stills attached where given, near each scene's end) and asks for the changes below. Change only what the notes ask for and what it takes to do it well; keep every other object, label, text and cue as it is. Keep each object's key. Return JSON matching the schema: one entry per scene under SCENES TO CHANGE (its id as given, keep_slide false){mates_rule}; props [].

THE USER'S NOTES
{feedback or "(none: make sure everything shows whole on screen)"}

{_EDIT_MODEL_WORLD if mw else _EDIT_PLAIN}

{_reference(look)}

SCENES TO CHANGE
""" + "\n\n".join(row(sid, store[sid]["spec"]) for sid in chunk)
        if mates:
            task += ("\n\nTHE REST OF THEIR PLACE (the sections that play in the same continuous scene, in playing order)\n"
                     + "\n\n".join(row(sid, store[sid]["spec"]) for sid in mates))
        content = []
        for sid, png in (stills or {}).items():
            if sid in chunk:
                content.append({"type": "text", "text": f"Still of {sid} near its end:"})
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                            "data": base64.b64encode(png).decode("ascii")}})
        content.append({"type": "text", "text": task})
        status("scenes3d", f"{xv.model_label()} is editing {len(targets)} 3D scene(s)…"
               + (f" {ci * EDIT_BATCH} of {len(targets)} done" if ci else ""), 0.2 + 0.7 * ci / len(chunks))

        def prog(text):
            if text.startswith("__retry__"):
                status(message=f"{xv.model_label()}: {text[10:]}")

        blocks = xv._context_blocks(project, timeline)
        res = xv.claude_call(client, blocks + content, max_tokens=min(64000, 8000 + 3000 * (len(chunk) + len(mates))),
                             schema=schema_for(look), progress=prog, cancel=cancel)
        project.add_usage(res["usage"])
        cost += xv.usage_cost(res["usage"])
        if res["stop_reason"] == "max_tokens":
            raise RuntimeError("Claude's 3D scene edit was cut off at the token limit. Try again.")
        got = {sc.get("id"): sc for sc in (json.loads(res["text"]).get("scenes") or []) if isinstance(sc, dict)}
        with project.lock:
            store = dict(project.data.get("scenes3d") or {})
            for sid in chunk + mates:
                old = store.get(sid) or {}
                spec = clean_spec(got[sid]) if sid in got and old.get("spec") else None
                if spec and mw:
                    spec = modelize(spec)
                if not spec or not spec["objects"]:
                    continue
                if sid in pics and not any(o["kind"] == "picture" for o in spec["objects"]):
                    # The user's picture is the point of its slide: an edit never takes it out of its scene.
                    kept = [o for o in old["spec"].get("objects") or [] if o.get("kind") == "picture"][:1]
                    spec["objects"] = kept + spec["objects"][:MAX_OBJECTS - len(kept)]
                # No change: what Claude sent is what was there. The stored description is read the way a new one
                # is (a scene from before the app typeset printed things itself holds them as models; on 2026-12-04
                # an edit that added five cards reported all nineteen scenes as changed for that reason alone).
                same = clean_spec(old["spec"])
                if spec == (modelize(same) if mw else same):
                    continue
                was.setdefault(sid, old)
                (changed if sid in chunk else also).append(sid)
                notes = _notes_of(old) + ([_text(feedback, 300)] if feedback and sid in chunk else [])
                store[sid] = {"src": srcs[sid], "spec": spec, "made": time.time(), "edited": feedback[:300], "edit": stamp,
                              **({"notes": notes[-MAX_NOTES:]} if notes else {})}
            project.data["scenes3d"] = store
            if was:
                # One step back: the descriptions as they were before this edit.
                project.data["scenes3d_undo"] = {"at": stamp, "notes": feedback[:200], "was": was}
        project.save()
    store = project.data.get("scenes3d") or {}
    log(f"🧊 3D scenes edited: {', '.join(changed + also) or 'no change'} (${cost:.2f})")
    _build_models(project, client, [store[sid]["spec"] for sid in changed + also], status, log, cancel)
    if changed or also:
        msg = f"{', '.join(changed + also)}: 3D scene{'s' if len(changed + also) > 1 else ''} changed."
        if also:
            msg += f" ({', '.join(also)} share{'s' if len(also) == 1 else ''} a thing with what you changed.)"
        msg += " ↶ Undo puts them back."
    else:
        msg = "Claude left the 3D scenes as they were."
    return {"message": msg, "changed": changed + also}


def undo_info(project) -> Optional[dict]:
    """The last 3D edit, while its descriptions are still the ones in place: {"ids", "notes"}."""
    u = project.data.get("scenes3d_undo") or {}
    store = project.data.get("scenes3d") or {}
    ids = [k for k in (u.get("was") or {}) if (store.get(k) or {}).get("edit") == u.get("at")]
    return {"ids": ids, "notes": str(u.get("notes") or "")[:200]} if ids else None


def undo_edit(project) -> dict:
    """↺ Undo 3D edit: the scenes the last edit changed get the descriptions they had before it
    (their earlier notes too). A scene built again since then is left as it is."""
    with project.lock:
        u = project.data.get("scenes3d_undo") or {}
        store = dict(project.data.get("scenes3d") or {})
        back = []
        for sid, old in (u.get("was") or {}).items():
            if old and (store.get(sid) or {}).get("edit") == u.get("at"):
                store[sid] = {**old, "made": time.time()}          # (a new stamp: the preview loads it)
                back.append(sid)
        project.data["scenes3d"] = store
        project.data.pop("scenes3d_undo", None)
    project.save()
    return {"undone": back, "message": (f"{', '.join(back)}: back to how {'it was' if len(back) == 1 else 'they were'} before the edit."
                                        if back else "Nothing to undo.")}


def payload(project, compiled: dict, n: Optional[int] = None) -> list:
    """The up-to-date 3D scenes of a compiled version, with cue words turned
    into on-screen seconds, for the page's film config."""
    store = project.data.get("scenes3d") or {}
    if not store:
        return []
    srcs = scene_sources(project, n)
    shown = shown_scenes(project, n, compiled)
    timeline = project.timeline()
    pics = _xv().pictures_of(project.data)
    import explainer_clipscene as _xc
    voiced = _xc.voices(project)
    mw = _xv().project_look(project) == MODEL_WORLD
    out = []
    for sl in (compiled or {}).get("slides") or []:
        sid = sl.get("id")
        rec = store.get(sid) or {}
        # Any kind the user can pick as 3D; the presenter on the slide stays (she sits in her
        # spot around or over the scene, 2026-12-03).
        if sl.get("kind") not in ("scene", "slide", "hook-card", "chapter", "asset") or not rec or rec.get("keep") \
                or rec.get("src") != srcs.get(sid) or sid not in shown:
            continue
        spec = rec.get("spec") or {}
        if mw:
            spec = typeset(spec)          # scenes built before the app typeset printed things itself
        # A product the script does not name (an "AI coding assistant") with the logo the user gave it.
        import explainer_brands as _xb
        spec = _xb.with_product_logos(spec, project.data.get("logos") or {}, str(sl.get("spoken") or ""))
        t0, t1 = float(sl["t0"]), float(sl["t1"])
        shift = _shift_of(sl, compiled)
        n0, n1 = t0 - shift, t1 - shift
        # A scene from its clip's words: its objects come in on those words (from the slide's start).
        vt = _xv().voice_timeline(voiced[sid], t0) if sl.get("voice") == "clip" and voiced.get(sid) else None
        if sl.get("new_slide"):
            # A new slide: its things come in on its own words. They have no measured times, so they are
            # spread over its voice as the slide's own parts are (talk_timeline), from where its voice starts.
            lead = float(sl.get("lead") or 0)
            secs = max(0.5, (t1 - t0) - lead - float(sl.get("trail") or 0))
            vt = _xv().voice_timeline(_xv().talk_timeline(str(sl.get("spoken") or ""), secs, sl.get("talk_words")).words, t0 + lead)

        def when(at: str, fallback: float) -> float:
            at = (at or "").strip()
            if not at or at.lower() == "start":
                return round(fallback, 3)
            if at.startswith("+"):
                try:
                    return round(min(t1 - 0.3, t0 + float(at[1:])), 3)
                except ValueError:
                    return round(fallback, 3)
            if vt is not None:
                hit = vt.find(at, floor=max(0.0, t0 - 0.6), limit=t1 + 2.0)
                return round(min(t1 - 0.3, max(t0, hit[0])), 3) if hit else round(fallback, 3)
            hit = timeline.find(at, floor=max(0.0, n0 - 0.6), limit=n1 + 2.0)
            if not hit:
                return round(fallback, 3)
            return round(min(t1 - 0.3, max(t0, hit[0] + shift)), 3)

        def named_at(o: dict):
            """When this logo's own name is spoken in the section (None when it is not, or it is no logo)."""
            if o.get("kind") != "brand" and not o.get("logo"):
                return None
            best = None
            for said in spoken_forms(o.get("label"), o.get("text") if o.get("kind") == "brand" else "", o.get("logo")):
                if vt is not None:
                    hit, add = vt.find(said, floor=max(0.0, t0 - 0.3), limit=t1), 0.0
                else:
                    hit, add = timeline.find(said, floor=max(0.0, n0 - 0.3), limit=n1), shift
                if hit and hit[2] == "exact" and (best is None or hit[0] + add < best):
                    best = hit[0] + add
            return None if best is None else round(min(t1 - 0.3, max(t0, best - LOGO_LEAD)), 3)

        objs, index, prev = [], {}, t0
        logos_now = project.data.get("logos") or {}
        pic = pics.get(sid)
        spec_objs, pic_on = picture_on_screen(spec.get("objects") or [], pic)
        models = _m3d().models_for(spec_objs)
        for o in spec_objs:
            if o.get("kind") == "picture" and not pic:
                continue                    # the picture was taken off: no empty board
            at = (o.get("at") or "").strip()
            if at.startswith("+"):
                # After the object before it (the scene start, for the first).
                t = round(min(t1 - 0.3, prev + _num(at[1:], 0, 30, 0.4)), 3)
            else:
                t = when(at, prev + 0.4 if objs else t0 + 0.35)
            # A logo comes in when its own name is said (user, 2026-12-11: "the order of the logos appearing
            # in 3D style should be aligned with the audio some of the logos are out of order or not timed
            # correctly": five logos came in 0.6 s apart from the words before the list, ahead of their names).
            said = named_at(o)
            if said is not None:
                t = said
            prev = t
            index[o["key"]] = len(objs)
            objs.append({**{k: o.get(k) for k in ("key", "kind", "x", "z", "lift", "size", "turn", "color", "label",
                                                   "text", "logo", "shape", "enter", "loop")}, "t": round(t, 3)})
            shows, paper = face_of(o, logos_now)
            if pic_on and o.get("key") == pic_on:
                shows, paper = "picture", False          # the user's picture is what this screen shows
            if shows:
                # What the thing shows on its own face (a laptop's screen, a stack of paper's top sheet).
                objs[-1]["screen"] = shows
                if paper:
                    objs[-1]["screen_paper"] = True
                lk = re.match(r"logo:\s*([a-z0-9_-]+)", shows)
                lf = logos_now.get(lk.group(1)) if lk else None
                lp = project.dir / "logos" / str((lf or {}).get("file") or "")
                if lf and lf.get("file") and lp.is_file():
                    objs[-1]["screen_logo"] = lk.group(1)
                    objs[-1]["logo_src"] = _xv().data_uri(lp)
            if str(o.get("key") or "").startswith(_xb.PRODUCT_COIN_PREFIX):
                # Its picture goes with it: no flat slide of the video has this logo for the page to read.
                lf = (project.data.get("logos") or {}).get(o.get("logo")) or {}
                lp = project.dir / "logos" / str(lf.get("file") or "")
                if lf.get("file") and lp.is_file():
                    objs[-1]["logo_src"] = _xv().data_uri(lp)
            if o.get("kind") == "picture":
                objs[-1]["aspect"] = round(max(1, int(pic.get("w") or 1)) / max(1, int(pic.get("h") or 1)), 4)
            if o.get("kind") == "model":            # its custom model, from the shared library
                rec = models.get(_m3d().key_of(o.get("text") or "")) if models else None
                if _m3d().is_person(o.get("text") or "") and not _m3d().person_ok(rec):
                    # A person whose own model is not made yet (or was made as a thing): a stand-in person.
                    rec = _m3d().person_standin(o.get("text") or "") or (None if rec and rec.get("mesh") else rec)
                objs[-1]["model"] = rec
            # The story: where it goes on which words, and when it leaves (after it came in).
            mv, last = [], t
            for m in o.get("moves") or []:
                mt = max(last + 0.3, when(m.get("at"), last + 1.0))
                if mt < t1 - 0.2:
                    mv.append({"t": round(mt, 3), **{k: m.get(k) for k in ("x", "z", "lift", "size", "turn")}})
                    last = mt
            if mv:
                objs[-1]["moves"] = mv
            if (o.get("leave") or "").strip():
                lt = max(last + 0.4, when(o["leave"], t1))
                if lt < t1 - 0.25:
                    objs[-1]["leave"] = round(lt, 3)
                    objs[-1]["leave_how"] = o.get("leave_how") or "shrink"
        links = [{"a": index[ln["from"]], "b": index[ln["to"]], "style": ln.get("style") or "dots",
                  "t": when(ln.get("at"), max(objs[index[ln["from"]]]["t"], objs[index[ln["to"]]]["t"]) + 0.3)}
                 for ln in spec.get("links") or [] if ln.get("from") in index and ln.get("to") in index]
        cams = [{"t": when(c.get("at"), t0), "focus": index.get(c.get("focus"), -1),
                 "zoom": c.get("zoom") or 1, "orbit": c.get("orbit") or 0, "shot": c.get("shot") or "wide"}
                for c in spec.get("camera") or []]
        cams = sorted([c for c in cams if c["t"] >= t0 - 0.01], key=lambda c: c["t"])
        if not cams or cams[0]["t"] > t0 + 0.01:
            cams.insert(0, {"t": round(t0, 3), "focus": -1, "zoom": 1, "orbit": 0, "shot": "wide"})
        if t1 - t0 < 3.0:
            # A short scene (a 1.5-3 s hook card) has no time to build up: everything is there
            # from the start, on its closest shot.
            for ob in objs:
                ob["t"] = round(t0, 3)
                ob.pop("moves", None)
                ob.pop("leave", None)
            cams = [{**cams[-1], "t": round(t0, 3)}]
        out.append({"id": sid, "t0": round(t0, 3), "t1": round(t1, 3),
                    # (on the narration's clock, holds taken out; none for a new slide: it is a hold itself)
                    "n0": None if sl.get("new_slide") else round(n0, 3), "n1": None if sl.get("new_slide") else round(n1, 3),
                    # No chapter label on screen: scenes built before the rule lose it here.
                    "kicker": __import__("explainer_video").strip_chapter_prefix(spec.get("kicker") or ""),
                    "title": __import__("explainer_video").strip_chapter_prefix(spec.get("title") or ""), "setting": spec.get("setting") or "site",
                    "place": spec.get("place") or sid, "objects": objs, "links": links, "camera": cams,
                    # The user's asks of this section's camera (Model world): how near, and on which one thing.
                    "closeup": _num(spec.get("closeup"), CLOSEUP_MIN, CLOSEUP_MAX, 1),
                    "look": index.get(spec.get("look_at") or "", -1),
                    # 📊 The corner graphics: each on its words (the first a moment into the section when it names none).
                    "overlays": [{"key": g["key"], "kind": g["kind"], "corner": g["corner"], "title": g["title"],
                                  "note": g["note"], "color": g["color"], "data": gfx_data(g["kind"], g["value"]),
                                  "t": when(g.get("at"), min(t1 - 0.3, t0 + 0.6 + 0.5 * gi))}
                                 for gi, g in enumerate(clean_overlays(spec.get("overlays")))],
                    # 💬 The quotes read out in the section: a card over the scene, its words lit as they are spoken.
                    "reads": (read_cards(str(sl.get("spoken") or ""), vt, max(0.0, t0 - 0.6), t1 + 1.0, 0.0, t0, t1) if vt is not None
                              else read_cards(str(sl.get("spoken") or ""), timeline, max(0.0, n0 - 0.6), n1 + 1.0, shift, t0, t1)),
                    # 🌍 What the place itself does, on its words (WORLD_FX): `until` is when a lasting one ends
                    # (None = it lasts to the end of the place), `on` the key of the thing it starts from.
                    "world": [world_cue(w, when(w.get("at"), min(t1 - 0.3, t0 + 0.5 + 0.6 * wi)), when)
                              for wi, w in enumerate(clean_world(spec.get("world")))]})
    # One world: a thing in two back-to-back scenes travels over (user, 2026-12-03: "the truck
    # driving from scene to scene"): the same model (or the same kit kind and label) is carried.
    def same(a: dict, b: dict) -> bool:
        if a.get("kind") != b.get("kind"):
            return False
        if a.get("key") and a.get("key") == b.get("key"):
            return True                 # the writer repeats a thing's key while it stays (its label may change)
        if a.get("kind") == "model":
            return _m3d().key_of(a.get("text") or "") == _m3d().key_of(b.get("text") or "")
        for f in ("label", "text"):
            if a.get(f) and (a.get(f) or "").lower() == (b.get(f) or "").lower():
                return True
        return False
    for prev, cur in zip(out, out[1:]):
        if not _back_to_back(prev, cur):
            continue
        used = set()
        for ob in cur["objects"]:
            for i, pb in enumerate(prev["objects"]):
                if i not in used and pb.get("leave") is None and same(ob, pb):
                    ob["carry"] = i
                    used.add(i)
                    break
    return keep_screen_pictures(out)


def keep_screen_pictures(scenes: list) -> list:
    """The user's picture stays on a device's screen for as long as that device is in the story.

    A thing that stands through several sections is one object per section. The picture was put on the object
    of its own slide only, so it showed for that slide's last second or two and the screen went back to what
    the scene's writer gave it (user, 2026-12-15: "image appears on one of the computers in the 3D scene but
    only for a one or two seconds then goes back to default"; "I have to add it to several scenes -- I should
    be able to add it and keep it on each screen unless I take it off"). From its slide on, the same device
    (the same key in the same place) shows it in every later section. `screen_pic` names the slide the picture
    came from. A later slide's own picture on that device replaces it; taking the picture off its slide, or
    back onto the easel, takes it off every one of them."""
    showing: dict = {}
    for sc in scenes:
        place = sc.get("place") or sc.get("id")
        for ob in sc.get("objects") or []:
            who = (place, ob.get("key"))
            if ob.get("screen") == "picture":
                showing[who] = ob.get("screen_pic") or sc.get("id")
            elif who in showing and ob.get("key"):
                ob["screen"] = "picture"
                ob["screen_pic"] = showing[who]
                for k in ("screen_paper", "screen_logo", "logo_src"):
                    ob.pop(k, None)
    return scenes
