"""🎛 Mixed look: one video in several scene styles (user, 2026-12-18: "I need to build a explainer that's a mix
of styles most often. I can't continue to use just 3D or 2D or just slides. I need to mix all of the paradigms
up so that YouTube doesn't penalize me for being repetitive ... a full mixture of all the top styles that we've
been working with. I need you to be able to randomize those yourself, and then I can override them later").

The app deals the styles, not Claude: right after the plan it gives every scene one style from the pool the user
ticked (never the same style twice in a row, each style about its share, a figure slide more often a slide or a
cut-out board, a story more often a drawing), and each scene's brief tells Claude which style to write. The deal
comes from a seed, so the same video deals the same way again; 🎲 deals again with a new seed. Every pick stays
the user's to change in the scene's own 🎬 Scene type menu.

project.data["mix"] = {"on", "pool": [style keys], "seed", "paper": "dark" | "light", "plan": {slide id: style}}
"""
from __future__ import annotations

import random
import re
from typing import Optional

# The styles a mixed video can deal, in menu order. `flat`: what Claude writes for it (the 3D scene itself is
# built after, from that section). `paid`: needs more than Claude's own writing.
STYLES = {
    "slide": {"label": "Slide", "hint": "words, figures and lists on glass cards", "paid": ""},
    "2d": {"label": "Drawn scene", "hint": "a hand-drawn picture per sentence, with the real things in it",
           "paid": "every drawing is a Grok picture, made when you press 🖍️ Draw"},
    # 🟦 The flat 2D scene, picked by hand (the user, 2026-12-21: "I'm trying to change the style of scene 101 to a 2D
    # scene and it keeps trying to turn it into a cartoon scene": since 12-19 the menu's "2D scene" wrote a drawn
    # cartoon shot list, the same thing as Stick & Ink). The Scene type menu's "2D scene" is this one again.
    "flat": {"label": "2D scene", "hint": "a flat animated drawing: icons, plates, arrows and labels in the video's look", "paid": ""},
    "3d": {"label": "3D scene", "hint": "a 3D world the camera flies through", "paid": "Meshy makes any new 3D model once"},
    "board": {"label": "Cut-out board", "hint": "paper cut-outs on a desk: logos, footage, photos, chalk notes",
              "paid": "footage in a cut-out is a Grok clip, made when you press its button"},
    "puppet": {"label": "Cartoon · Puppet Stage", "hint": "jointed cartoon people act it out", "paid": ""},
    "ink": {"label": "Cartoon · Stick & Ink", "hint": "a new hand-drawn picture per sentence",
            "paid": "every drawing is a Grok picture, made when you press 🖍️ Draw"},
}
DEFAULT_POOL = ("slide", "2d", "3d", "board")
PAPERS = ("dark", "light")
# How often a style is dealt, before what the scene is about is weighed in.
WEIGHT = {"slide": 2.0, "2d": 2.0, "3d": 3.0, "board": 2.6, "puppet": 1.2, "ink": 1.0, "flat": 1.4}
# A scene the plan calls a slide (figures, lists, definitions) or a scene (a story, a place, a process).
AFFINITY = {
    "slide": {"slide": 1.7, "board": 1.4, "3d": 0.8, "2d": 0.35, "puppet": 0.25, "ink": 0.25, "flat": 0.6},
    "scene": {"slide": 0.3, "board": 0.9, "3d": 1.3, "2d": 1.25, "puppet": 1.0, "ink": 1.0, "flat": 1.0},
}
KEEP_KINDS = ("demo", "asset", "hook-card", "hook_card", "hookcard", "intro", "end", "video", "credibility")
QUICK_S = 3.2               # a quick cut of the opening keeps the plan's own form
CARTOON_RUN = 2             # cartoon scenes come two in a row where they can: one alone reads as a stray

# What Claude is told for each style (the scene's brief carries it). The same notes the 🎬 Scene type menu sends.
NOTES = {
    "slide": ('a SLIDE: data-kind="slide" and no data-style on the section: its point as a few clear words on glass '
              "cards, any numbers as big stats, animated in on the words."),
    # 🎨 2D scenes are drawn (the creator, 2026-12-19, of two flat icon scenes: "this also looks terrible -- way too
    # vanilla - it needs a style change ... please make the 2D scenes much more stylistic"; yes to drawn by default).
    "2d": ('a DRAWN 2D SCENE: data-kind="scene" and data-style="cartoon" on the section, its body ONLY a shot list written by the DRAWN CARTOON SCENE rule (one toon-shot for every spoken sentence). An illustrator draws each shot, so it has a hand-made style and shows the real things: a scene about things and not people is drawn too, as wide and insert shots of the real things the words name (the real car, the real screen, the real place), with a person only where the sentence is about one. Never the flat icon layout.'),
    "flat": ('a FLAT 2D SCENE (the user picked the flat one by hand: not a drawn scene and not a cartoon scene): '
             'data-kind="scene" and NO data-style on the section: a full-frame animated SVG drawing that shows the idea '
             "in true 2D in the video's own look (the app's data-ico icons for things, plates, arrows, short labels), "
             "each part coming in on its words. No toon-shot, no data-toon people, no illustrator's drawing."),
    "3d": ("a 3D SCENE: the app builds it in 3D after you write it. Write the section as the illustrated 2D scene "
           '(data-kind="scene", no data-style) the 3D build will read: the things, people and places the words name.'),
    "board": ('a CUT-OUT BOARD: data-kind="slide" and data-style="board" on the section, laid out by the CUT-OUT '
              "BOARD rule: 2 to 5 paper cut-outs at small angles (logo tiles, a footage cut-out, a photo, a note "
              "or a figure) and chalk notes with hand-drawn arrows, each coming in on the words that name it."),
    "puppet": ('a CARTOON SCENE: data-kind="scene" and data-style="cartoon" on the section, drawn by the CARTOON '
               "SCENE rule in the deck's own colours: cartoon people (data-toon) act out the point."),
    "ink": ('a DRAWN CARTOON SCENE: data-kind="scene" and data-style="cartoon" on the section, its body ONLY a shot '
            "list written by the DRAWN CARTOON SCENE rule (one toon-shot for every spoken sentence)."),
}

# A video that does not mix styles: its 2D scenes are drawn too (explainer_video adds this to the writer's context).
DRAWN_2D_RULE = (
    "\n2D SCENES ARE DRAWN (the creator, 2026-12-19: flat icon scenes are \"way too vanilla\", 2D scenes must be "
    "\"much more stylistic\"). Every section you would write as an illustrated scene (data-kind=\"scene\") is "
    + NOTES["2d"][2:] + " Write the flat illustrated scene (the scene class, sc objects, data-ico glass icons) only "
    "when the task itself asks for a flat 2D scene.\n")

RULE = """
THIS VIDEO MIXES SCENE STYLES (the creator, 2026-12-18: "mix all of the paradigms up ... look more like it's custom edited")
The app has dealt every slide one style, so the picture changes form from scene to scene: a slide, a drawn 2D scene, a 3D scene, a cut-out board, and cartoon scenes where the creator ticked them. Each slide's brief ends with "STYLE:". Write the slide in that style; it wins over the kind in the brackets and over "when a passage could be either". A slide with no STYLE line keeps the plan's kind. Whatever the style, the deck's colours, type and cue rules are the same, so the styles sit beside each other with no jump.
"""


def mix_of(data: Optional[dict]) -> dict:
    raw = (data or {}).get("mix")
    return raw if isinstance(raw, dict) else {}


def is_on(data: Optional[dict]) -> bool:
    return bool(mix_of(data).get("on"))


def clean_pool(pool) -> list:
    """The ticked styles, in menu order; fewer than two is no mix, so the default pool then."""
    got = [k for k in STYLES if k in set(pool or ())]
    return got if len(got) >= 2 else list(DEFAULT_POOL)


def paper_of(data: Optional[dict]) -> str:
    p = mix_of(data).get("paper")
    return p if p in PAPERS else PAPERS[0]


def plan_of(data: Optional[dict]) -> dict:
    """{slide id: style} as dealt (and not changed since)."""
    raw = mix_of(data).get("plan") or {}
    return {str(k): v for k, v in raw.items() if v in STYLES} if is_on(data) else {}


def _fixed(entry: dict, seconds: float) -> bool:
    """A scene the deal leaves alone: a demo, the copyable asset, a hook card, a quote (its own slide with the
    speaker), the presenter full frame, or a quick cut of the opening."""
    kind = str(entry.get("kind") or "slide").lower()
    if kind in KEEP_KINDS or str(entry.get("host") or "") == "full":
        return True
    if str(entry.get("idea") or "").lstrip().upper().startswith("QUOTE"):
        return True
    return seconds < QUICK_S


def assign(rows: list, pool, seed: int, *, can_3d: bool = True, keep: Optional[dict] = None) -> dict:
    """Deal a style to each scene. `rows`: [{"id", "kind", "idea", "host", "seconds"}] in time order. Returns
    {slide id: style} for the scenes that take part. `keep`: {id: style} that stay as they are (the user's own
    picks) and still count as neighbours. Never the same style twice in a row, except a cartoon scene, which
    comes with a second one of its kind where the next scene can take it."""
    pool = [k for k in clean_pool(pool) if can_3d or k != "3d"]
    if len(pool) < 2:
        pool = [k for k in DEFAULT_POOL if can_3d or k != "3d"]
    rng = random.Random(int(seed or 0))
    keep = {str(k): v for k, v in (keep or {}).items() if v in STYLES}
    out, used, prev, run = {}, {k: 0 for k in STYLES}, "", 0
    rows = [r for r in rows if str(r.get("id") or "")]
    for n_row, row in enumerate(rows):
        sid = str(row.get("id") or "")
        after = keep.get(str(rows[n_row + 1].get("id"))) if n_row + 1 < len(rows) else ""      # (a kept neighbour ahead)
        if sid in keep:
            prev, run = keep[sid], (run + 1 if keep[sid] == prev else 1)
            used[prev] += 1
            continue
        if _fixed(row, float(row.get("seconds") or 0)):
            prev, run = "", 0                           # (its own form stands between the dealt ones)
            continue
        base = "scene" if str(row.get("kind") or "").lower() == "scene" else "slide"
        if prev in ("puppet", "ink") and run < CARTOON_RUN and prev in pool:
            pick = prev                                 # the cartoon's second scene
        else:
            cands = [k for k in pool if k != prev and k != after] or [k for k in pool if k != prev] or pool
            total = max(1, sum(used.values()))
            # (a style behind its share is dealt more often, one ahead of it less)
            share = {k: WEIGHT[k] / sum(WEIGHT[p] for p in pool) for k in cands}
            w = [WEIGHT[k] * AFFINITY[base][k] * (2.2 if used[k] / total < share[k] * 0.6 else 1.0)
                 * (0.45 if used[k] / total > share[k] * 1.5 else 1.0) for k in cands]
            pick = rng.choices(cands, weights=w, k=1)[0]
        out[sid] = pick
        run = run + 1 if pick == prev else 1
        prev = pick
        used[pick] += 1
    return out


def rows_of(windows: list) -> list:
    """Plan windows ((entry, t0, t1) from explainer_video._plan_windows) as rows for assign()."""
    return [{"id": e.get("id"), "kind": e.get("kind"), "idea": e.get("idea"), "host": e.get("host"),
             "seconds": float(t1) - float(t0)} for e, t0, t1 in windows]


def meta_rows(slides: list) -> list:
    """A compiled video's slides as rows for assign() (an open video being dealt again)."""
    out = []
    for m in slides or []:
        kind = str(m.get("kind") or "slide")
        if m.get("new_slide") or kind in KEEP_KINDS:
            kind = "demo" if kind not in KEEP_KINDS else kind          # (left alone)
        idea = "QUOTE" if m.get("quote") or re.search(r"\bquote-split\b", str(m.get("html") or "")) else str(m.get("idea") or "")
        out.append({"id": m.get("id"), "kind": kind, "idea": idea, "host": m.get("host"),
                    "seconds": float(m.get("t1") or 0) - float(m.get("t0") or 0)})
    return out


def style_of_meta(m: dict, pick3d: str = "", status3d: str = "") -> str:
    """The style a compiled slide plays in now: what the 🎬 Scene type menu shows."""
    if pick3d == "scene" or (pick3d != "slide" and status3d in ("built", "missing", "stale")):
        return "3d"
    if m.get("board"):
        return "board"
    if str(m.get("kind")) == "scene":
        return ("ink" if m.get("drawn") else "puppet") if m.get("cartoon") else "flat"
    return "slide"


def deal(project, windows: list, *, pool=None, seed: Optional[int] = None, can_3d: bool = True,
         paper: Optional[str] = None) -> dict:
    """Deal the styles for a new video and save them. Returns the plan."""
    with project.lock:
        mix = dict(mix_of(project.data))
        mix["on"] = True
        mix["pool"] = clean_pool(pool if pool is not None else mix.get("pool"))
        mix["seed"] = int(seed if seed is not None else (mix.get("seed") or random.randrange(1, 10 ** 6)))
        mix["paper"] = paper if paper in PAPERS else paper_of(project.data)
        mix["plan"] = assign(rows_of(windows), mix["pool"], mix["seed"], can_3d=can_3d)
        project.data["mix"] = mix
    project.save()
    return dict(mix["plan"])


def brief_line(style: str) -> str:
    return f"\n  STYLE: write this one as {NOTES[style]}" if style in NOTES else ""


def apply_picks(project, ids_3d_able) -> dict:
    """After the slides are written: the dealt 3D scenes are marked 3D scene and the other dealt scenes stay
    flat, in the same store the 🎬 Scene type menu writes (so a later menu pick simply replaces the deal).
    Returns {"scene": n, "slide": n}."""
    plan = plan_of(project.data)
    able = set(ids_3d_able or ())
    n = {"scene": 0, "slide": 0}
    with project.lock:
        picks = dict(project.data.get("scenes3d_pick") or {})
        for sid, style in plan.items():
            if sid not in able:
                continue
            picks[sid] = "scene" if style == "3d" else "slide"
            n[picks[sid]] += 1
        project.data["scenes3d_pick"] = picks
    project.save()
    return n


def counts(plan: dict) -> dict:
    out = {}
    for v in (plan or {}).values():
        out[v] = out.get(v, 0) + 1
    return {k: out[k] for k in STYLES if k in out}


def summary(plan: dict) -> str:
    c = counts(plan)
    return ", ".join(f"{n} {STYLES[k]['label']}" for k, n in c.items()) or "no scenes dealt"


def public_state(project) -> dict:
    """For the page."""
    mix = mix_of(project.data)
    return {"on": bool(mix.get("on")), "pool": clean_pool(mix.get("pool")), "seed": int(mix.get("seed") or 0),
            "paper": paper_of(project.data), "plan": plan_of(project.data), "counts": counts(plan_of(project.data)),
            "styles": [{"key": k, "label": v["label"], "hint": v["hint"], "paid": v["paid"],
                        "default": k in DEFAULT_POOL} for k, v in STYLES.items()]}


def ensure(project, windows: list, *, can_3d: bool = True) -> dict:
    """Before slides are written: every scene of a mixed video has its style. The ones dealt before (or changed
    by the user since) keep theirs; new ones (an extension, a rebuild with new slides) are dealt around them.
    Returns {slide id: style} for the windows given ({} when the video is not mixed)."""
    if not is_on(project.data):
        return {}
    with project.lock:
        mix = dict(mix_of(project.data))
        mix["pool"] = clean_pool(mix.get("pool"))
        mix["seed"] = int(mix.get("seed") or random.randrange(1, 10 ** 6))
        plan = {str(k): v for k, v in (mix.get("plan") or {}).items() if v in STYLES and (can_3d or v != "3d")}
        plan.update(assign(rows_of(windows), mix["pool"], mix["seed"], can_3d=can_3d, keep=plan))
        mix["plan"] = plan
        project.data["mix"] = mix
    project.save()
    ids = {str(e.get("id")) for e, _a, _b in windows}
    return {k: v for k, v in plan.items() if k in ids}


def set_style(project, slide_id: str, style: str) -> None:
    """The user changed a scene's style in its menu: the deal remembers it, so a rebuild writes it that way."""
    if not is_on(project.data) or style not in STYLES:
        return
    with project.lock:
        mix = dict(mix_of(project.data))
        plan = dict(mix.get("plan") or {})
        plan[str(slide_id)] = style
        mix["plan"] = plan
        project.data["mix"] = mix
    project.save()
