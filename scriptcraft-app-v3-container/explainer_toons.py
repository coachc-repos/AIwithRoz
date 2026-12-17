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


def config() -> str:
    """What the page needs to build a cartoon person, as JSON."""
    return json.dumps({"who": WHO, "poses": POSES, "moods": MOODS, "skins": SKINS, "hairs": HAIRS,
                       "shirts": SHIRTS, "sets": SETS, "ink": INK, "legs": LEGS, "say": SAY_SECONDS, "w": W, "h": H},
                      separators=(",", ":"))
