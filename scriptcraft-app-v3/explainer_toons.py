"""Cartoon people for the Cartoon scene style.

The user, 2026-12-16: "I want another scene style called cartoon that we will use symbolize
people as cartoons to get the point across. That will be the fourth style I can flip on for each
scene." Then, of the first version (frozen drawings on cream paper): "cartoon style is terrible -
the characters don't move and the color scheme breaks from the colors we are using", and "each
scene style still need to tie into each other thematically -- the color pallette needs to be
consistent and not so jarring when I use different styles in one video - this is critical".

So a cartoon scene is drawn in the deck's own colours: the navy sky and ground of a 2D scene, the
deck's light ink for every outline, gold for what matters, and clothes from the deck's accent set.
Nothing in it uses a colour the slides and 2D scenes do not.

The people are jointed figures, not pictures. A scene places
    <svg data-toon="woman" data-pose="wave" data-mood="happy" x= y= width= height=/>
and the page (runtime.js toonMount / toonMotion) builds the figure and moves it by the clock:
arms wave, point, shrug, pump and type; legs walk; the head tilts; the eyes look about and blink;
the mouth moves while that person speaks (data-say-at); data-enter walks them in from a side.
This file is the kit's table: who, the poses, the moods and the colours.
"""

import json
import re
from typing import Optional

W, H = 240, 400
WHO = ("woman", "man", "girl", "boy")
POSES = ("stand", "wave", "point", "think", "cheer", "slump", "shrug", "phone", "sit", "walk", "talk")
MOODS = ("happy", "neutral", "sad", "angry", "surprised", "thinking")
ENTERS = ("left", "right")
SKINS = {"light": "#f3cfa9", "tan": "#deaa7c", "brown": "#b07a4e", "dark": "#7c4d2e"}
HAIRS = {"black": "#1c2030", "brown": "#5b3a26", "blonde": "#e8bd58", "red": "#b9532c", "grey": "#b8c0cf"}
# The deck's accents (design.css :root and the bot colours): what a person wears when no colour is given.
SHIRTS = ("#f5b83d", "#a78bfa", "#5dbea3", "#f05252", "#4c8dff", "#6bcb77", "#f08fc0")
INK = "#f2f4f8"            # the deck's text colour: every outline
LEGS = "#5a6c9a"
SAY_SECONDS = 2.8          # how long a mouth moves from its data-say-at words

# 🎭 The places a cartoon scene can be set in (user, 2026-12-17: "it isn't as rich ... with backgrounds and
# depth"). runtime.js TS_SETS draws each one in layers, in the deck's colours, and moves the camera.
SETS = ("home", "kitchen", "office", "classroom", "street", "park", "stage", "servers")
SET_NOTES = {
    "home": "a living room at night: a window on the city, a sofa, shelves, a floor lamp",
    "kitchen": "a kitchen: counter, cabinets, a fridge, hanging lamps",
    "office": "an office: a wall of windows on the skyline, desks with monitors",
    "classroom": "a classroom: a board, desks, a clock, shelves",
    "street": "a city street at dusk: shop fronts, street lamps, a bench",
    "park": "a park at night: trees, hills, a path, a bench",
    "stage": "a keynote stage: curtains, a big screen, spotlights, an audience in front",
    "servers": "a data center: rows of server racks with blinking lights, a console desk",
}
_SET_WORDS = (
    ("servers", ("data center", "datacenter", "server", "gpu", "chip", "compute", "cluster", "training run", "cloud")),
    ("stage", ("keynote", "stage", "conference", "announce", "launch event", "audience", "investor day", "presentation")),
    ("classroom", ("school", "class", "teacher", "student", "homework", "lesson", "homeschool", "curriculum", "tutor")),
    ("kitchen", ("kitchen", "dinner", "breakfast", "cook", "fridge", "recipe")),
    ("home", ("home", "family", "mom", "dad", "grandma", "grandpa", "parent", "kid", "couch", "living room", "christmas", "holiday")),
    ("street", ("street", "city", "shop", "store", "customer", "commute", "taxi", "downtown")),
    ("park", ("park", "outside", "walk", "weekend", "garden")),
    ("office", ("office", "company", "team", "boss", "employee", "startup", "meeting", "work", "job", "engineer", "founder")),
)


def pick_set(text: str) -> str:
    """The place for a cartoon scene that names none: the first place its words point to, else an office."""
    low = " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()) + " "
    for name, words in _SET_WORDS:
        if any(f" {w} " in low or f" {w}s " in low for w in words):
            return name
    return "office"


# 🎭 A whole video as a cartoon (user, 2026-12-17: "when creating a video explainer for the first time I want to be
# able to the entire video in a cartoon style this includes dialog from the script"). The slides are written in
# parallel, so the cast is fixed HERE, from the script, before any of them is written: every writer gets the same
# people with the same look.
_CAST_LOOKS = (("woman", "#a78bfa", "light", "brown"), ("man", "#4c8dff", "tan", "black"), ("girl", "#f5b83d", "light", "brown"),
               ("man", "#5dbea3", "brown", "grey"), ("woman", "#f08fc0", "dark", "black"), ("boy", "#6bcb77", "tan", "blonde"))
_WHO_WORDS = (("girl", ("girl", "daughter", "niece", "granddaughter")), ("boy", ("boy", "son", "kid", "nephew", "grandson", "child")),
              ("woman", ("woman", "mom", "mother", "grandma", "grandmother", "aunt", "wife", "sister", "she", "lady")),
              ("man", ("man", "dad", "father", "grandpa", "grandfather", "uncle", "husband", "brother", "he", "guy")))
CAST_LINE_RE = re.compile(r"^\s*\[CAST\s*:\s*(.+?)\]\s*$", re.I | re.M)


def _who_of(text: str, fallback: str) -> str:
    low = set(re.findall(r"[a-z]+", (text or "").lower()))
    for who, words in _WHO_WORDS:
        if low & set(words):
            return who
    return fallback


def cast(script: str) -> list:
    """The video's people: the host first (the narrator's stand-in, never drawn as a real person), then the
    script's own cast from its [CAST: Name (woman), Name (boy)] line, at most five. No line: two stock roles."""
    out = [{"name": "the host", "role": "the narrator: guides the viewer, talks and points", "toon": "woman",
            "shirt": "#f05252", "skin": "light", "hair": "black"}]
    m = CAST_LINE_RE.search(script or "")
    names = [x.strip() for x in re.split(r"[,;]", m.group(1)) if x.strip()][:5] if m else []
    if not names:
        names = ["the learner (man): asks what the viewer would ask", "the kid (girl): curious, quick to try things"]
    for k, raw in enumerate(names):
        name = re.sub(r"\s*[(:].*$", "", raw).strip()[:30] or f"person {k + 1}"
        toon, shirt, skin, hair = _CAST_LOOKS[k % len(_CAST_LOOKS)]
        toon = _who_of(raw, toon)
        if toon in ("girl", "boy") and hair == "grey":
            hair = "brown"
        note = re.sub(r"^[^(:]*[(:]\s*", "", raw).rstrip(") ").strip() if re.search(r"[(:]", raw) else ""
        out.append({"name": name, "role": note[:80], "toon": toon, "shirt": shirt, "skin": skin, "hair": hair})
    return out


# 🎭 Cartoon switched on for a video that is open already (user, 2026-12-17: "make the cartoon style the default for
# all scenes for the current script"): the people its cartoon scenes show already ARE the cast, so a scene drawn
# before and the scenes drawn after show the same people. A name comes from the name plate under a person.
_TOON_TAG_RE = re.compile(r"<svg\b[^>]*\bdata-toon\s*=[^>]*>", re.I)
_SIGN_RE = re.compile(r'class="toon-sign[^"]*"\s+style="[^"]*?left:\s*(-?[\d.]+)px[^"]*"[^>]*>([^<]{1,40})<', re.I)
_SECTION_RE = re.compile(r"<section\b.*?</section>", re.I | re.S)
DRAWN_ROLE = "drawn in this video already: the person of the script they play keeps this look"


def people_in(html: str) -> list:
    """The main people a version's cartoon scenes show, each look once, in the order they come in (far-back extras
    left out). At most six."""
    out, seen = [], {}
    for sec in _SECTION_RE.findall(html or "") or [html or ""]:
        signs = [(float(x), " ".join(t.split())) for x, t in _SIGN_RE.findall(sec)]
        for tag in _TOON_TAG_RE.findall(sec):
            a = {k.lower(): v for k, v in re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', tag)}
            toon = a.get("data-toon", "").strip().lower()
            if toon not in WHO or a.get("data-depth", "").strip().lower() == "back":
                continue
            look = (toon, a.get("data-shirt", "").strip().lower(), a.get("data-skin", "").strip().lower(),
                    a.get("data-hair", "").strip().lower())
            if not (look[1] and look[2] in SKINS and look[3] in HAIRS):
                continue
            name = ""
            try:
                x, w = float(a.get("x", "")), float(a.get("width", ""))
                near = [t for sx, t in signs if x - 40 <= sx <= x + w and t]
                name = near[0].title() if len(near) == 1 else ""
            except ValueError:
                pass
            if look in seen:
                if name and not seen[look]["named"]:
                    seen[look].update(name=name, named=True)
                continue
            seen[look] = {"name": name or f"the {toon} with {look[3]} hair", "named": bool(name), "role": DRAWN_ROLE,
                          "toon": toon, "shirt": look[1], "skin": look[2], "hair": look[3]}
            out.append(seen[look])
    return [{k: v for k, v in c.items() if k != "named"} for c in out[:6]]


def whole_video_rule(script: str, people: Optional[list] = None) -> str:
    """What every slide writer is told when the whole video is a cartoon. `people`: the video's own cast (the people
    its scenes show already), used in place of the cast read from the script."""
    people = [c for c in (people or []) if isinstance(c, dict) and c.get("toon") in WHO]
    rows = "\n".join(
        f'  - {c["name"]}{(" (" + c["role"] + ")") if c.get("role") else ""}: data-toon="{c["toon"]}" data-shirt="{c["shirt"]}" '
        f'data-skin="{c["skin"]}" data-hair="{c["hair"]}"' for c in (people or cast(script)))
    if people:
        rows += ("\n  (A person of the script who is not in this list gets one look of their own, from the CARTOON SCENE "
                 "rule's choices and unlike the looks above, the same in every scene.)")
    return (
        "\nTHIS WHOLE VIDEO IS A CARTOON (the creator chose it for this video. It wins over \"only when the task asks\" in the "
        "CARTOON SCENE rule, over the usual mix of slides and scenes, and over 3D)\n"
        "- Every section is a cartoon scene: data-kind=\"scene\" data-style=\"cartoon\" with data-set, written by the CARTOON "
        "SCENE rule. No plain slide, no 2D glass scene, no chapter card, no hook card, and no data-host unless the task says "
        "the user placed the presenter there. Two things keep their own kind: a demo (data-kind=\"demo\") and the word-for-word "
        "quote of a real, named person (the quote slide). When a task asks for another kind for one slide, that pick wins "
        "for that slide.\n"
        "- THE CAST. The same person looks the same in every scene: copy these attributes exactly, and use no other main "
        "people (extras far back, data-depth=\"back\", are free):\n" + rows + "\n"
        "- DIALOG. When the script gives someone a line (the narration quotes what a person says, or the script writes "
        "Name: words), that person is in the scene and SAYS it: the line's own first 3 to 9 words in a toon-bubble above "
        "them, with data-at on the line's first spoken words, and data-say-at with the same words on the person, so the "
        "mouth moves. Whoever listens reacts with pose and mood (think, surprised, shrug, cheer). One bubble at a time: "
        "the earlier bubble gets data-out-at on the words where the next one comes in. The narration between the lines "
        "needs no bubble: the host talks (data-pose=\"talk\") or points at what the scene shows, or is out of the scene "
        "while the others act it out.\n"
        "- FACTS ON SCREEN. A number, a name or a term the narration states is written on a thing in the place, never on a "
        "card or in a list: <div class=\"toon-board\" style=\"left:..px; top:..px\" data-anim=\"pop\" data-at=\"its words\">"
        "$4 billion</div> (a board on the wall: at most 6 words, on the back wall between y=120 and y=520, clear of the "
        "people's heads), or a toon-sign. A logo (data-logo) hangs on the wall or stands on a desk.\n"
        "- ONE STORY, SHOT BY SHOT. Two to four scenes in a row stay in the same place with the people in the same spots, "
        "so a cut reads as the next shot of one scene: change who speaks, a pose, a mood, the board. Change the place "
        "only when the story moves (home, then the office, then the data center). The first scene of a place brings "
        "its people in (data-enter); later shots of it do not walk them in again.\n")


def config() -> str:
    """What the page needs to build a cartoon person, as JSON."""
    return json.dumps({"who": WHO, "poses": POSES, "moods": MOODS, "skins": SKINS, "hairs": HAIRS,
                       "shirts": SHIRTS, "sets": SETS, "ink": INK, "legs": LEGS, "say": SAY_SECONDS, "w": W, "h": H},
                      separators=(",", ":"))
