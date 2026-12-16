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
LEGS = "#46557a"
SAY_SECONDS = 2.8          # how long a mouth moves from its data-say-at words


def config() -> str:
    """What the page needs to build a cartoon person, as JSON."""
    return json.dumps({"who": WHO, "poses": POSES, "moods": MOODS, "skins": SKINS, "hairs": HAIRS,
                       "shirts": SHIRTS, "ink": INK, "legs": LEGS, "say": SAY_SECONDS, "w": W, "h": H},
                      separators=(",", ":"))
