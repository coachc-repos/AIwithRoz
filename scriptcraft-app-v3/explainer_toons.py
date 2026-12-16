"""Cartoon people for the Cartoon scene style.

The user, 2026-12-16: "I want another scene style called cartoon that we will use
symbolize people as cartoons to get the point across. That will be the fourth style I
can flip on for each scene."

A cartoon scene (data-kind="scene" data-style="cartoon") tells its point with people:
who they are, how they stand and how they feel. Claude does not draw them. It places
    <svg data-toon="woman" data-pose="wave" data-mood="happy" x= y= width= height=/>
and the app draws the person: one body per (who, pose) as an svg symbol, and one face
per mood laid over the head, so every person in every video has the same hand. The
page (runtime.js) fills the tag in and makes them breathe and blink by the clock.

A body is drawn on 240 x 400, standing on the bottom edge. Its colours are the page's
to set: the shirt is currentColor, and --skin, --hair, --legs are CSS variables.
"""

import json
import math

W, H = 240, 400
INK = "#1b2233"
WHO = ("woman", "man", "girl", "boy")
POSES = ("stand", "wave", "point", "think", "cheer", "slump", "shrug", "phone", "sit", "walk")
MOODS = ("happy", "neutral", "sad", "angry", "surprised", "thinking")
SKINS = {"light": "#f6cfa8", "tan": "#e0a878", "brown": "#b37a4c", "dark": "#7a4a2b"}
HAIRS = {"black": "#22242e", "brown": "#5a3825", "blonde": "#e2b24a", "red": "#b5502a", "grey": "#b9bec9"}
SHIRTS = ("#4c8dff", "#f26d6d", "#5fd39a", "#a78bfa", "#f5b83d", "#f08fc0", "#5dbea3")

# Per build: head centre and radius, shoulder line, hip line, half widths, limb lengths and widths.
_BUILDS = {
    "adult": dict(hx=120, hy=74, hr=46, sy=140, hy2=256, sw=44, hw=34, arm=(52, 50), aw=24, lw=28, foot=376, neck=14),
    "child": dict(hx=120, hy=168, hr=48, sy=232, hy2=306, sw=36, hw=28, arm=(42, 40), aw=20, lw=24, foot=378, neck=10),
}
_BUILD_OF = {"woman": "adult", "man": "adult", "girl": "child", "boy": "child"}

# Arms per pose, as (elbow, hand) in units of the arm's two lengths, from the shoulder: +x is
# away from the body, +y is down. One row for the left arm (the viewer's left), one for the right.
_DOWN = ((0.16, 0.98), (0.12, 1.96))
_ARMS = {
    "stand": (_DOWN, _DOWN),
    "wave": (_DOWN, ((0.72, -0.12), (0.98, -1.2))),
    "point": (_DOWN, ((0.95, 0.2), (1.96, 0.04))),
    "think": (((0.1, 0.96), (-0.92, 1.12)), ((0.52, 0.86), (-0.24, -0.42))),
    "cheer": (((0.66, -0.5), (0.9, -1.5)), ((0.66, -0.5), (0.9, -1.5))),
    "slump": (((0.02, 1.0), (-0.1, 1.98)), ((0.02, 1.0), (-0.1, 1.98))),
    "shrug": (((0.5, 0.82), (1.34, 0.42)), ((0.5, 0.82), (1.34, 0.42))),
    "phone": (_DOWN, ((0.5, 0.86), (-0.22, 0.42))),
    "sit": (((0.2, 0.94), (-0.42, 1.34)), ((0.2, 0.94), (-0.42, 1.34))),
    "walk": (((0.42, 0.9), (0.74, 1.76)), ((-0.1, 0.98), (-0.5, 1.8))),
}


def _f(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _limb(pts, width, fill, cls="") -> str:
    d = "M" + " L".join(f"{_f(x)} {_f(y)}" for x, y in pts)
    return (f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{_f(width + 7)}" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="{d}" fill="none" stroke="{fill}" stroke-width="{_f(width)}" stroke-linecap="round" stroke-linejoin="round"{cls}/>')


def _head_of(who: str, pose: str) -> tuple:
    """(cx, cy, r, turn in degrees) of the head: the face is laid on it."""
    b = _BUILDS[_BUILD_OF[who]]
    dx, dy, rot = 0.0, 0.0, 0.0
    if pose == "slump":
        dx, dy, rot = 6, 16, 12
    elif pose == "think":
        rot = -6
    elif pose == "cheer":
        dy = -4
    elif pose == "sit":
        dy = 44 if _BUILD_OF[who] == "adult" else 26
    return b["hx"] + dx, b["hy"] + dy, b["hr"], rot


def _hair(who: str, cx: float, cy: float, r: float, front: bool) -> str:
    hair = 'fill="var(--hair, #5a3825)"'
    ink = f'stroke="{INK}" stroke-width="5" stroke-linejoin="round"'
    if not front:                       # what falls behind the head and shoulders
        if who == "woman":
            return (f'<path d="M{_f(cx - r - 6)} {_f(cy - 4)} C{_f(cx - r - 10)} {_f(cy - r - 20)} {_f(cx + r + 10)} {_f(cy - r - 20)} {_f(cx + r + 6)} {_f(cy - 4)} '
                    f'L{_f(cx + r + 10)} {_f(cy + r + 26)} Q{_f(cx)} {_f(cy + r + 40)} {_f(cx - r - 10)} {_f(cy + r + 26)} Z" {hair} {ink}/>')
        if who == "girl":
            out = ""
            for s in (-1, 1):           # two bunches
                out += f'<ellipse cx="{_f(cx + s * (r + 12))}" cy="{_f(cy + 4)}" rx="15" ry="24" transform="rotate({_f(s * -16)} {_f(cx + s * (r + 12))} {_f(cy + 4)})" {hair} {ink}/>'
            return out
        return ""
    top = cy - r
    if who == "woman":
        return (f'<path d="M{_f(cx - r - 3)} {_f(cy - 2)} C{_f(cx - r - 4)} {_f(top - 16)} {_f(cx + r + 4)} {_f(top - 16)} {_f(cx + r + 3)} {_f(cy - 2)} '
                f'C{_f(cx + r - 6)} {_f(cy - 26)} {_f(cx + 8)} {_f(top + 14)} {_f(cx - 6)} {_f(top + 12)} C{_f(cx - 22)} {_f(top + 22)} {_f(cx - r + 2)} {_f(cy - 20)} {_f(cx - r - 3)} {_f(cy - 2)} Z" {hair} {ink}/>')
    if who == "man":
        return (f'<path d="M{_f(cx - r - 2)} {_f(cy - 10)} C{_f(cx - r - 2)} {_f(top - 14)} {_f(cx + r + 2)} {_f(top - 14)} {_f(cx + r + 2)} {_f(cy - 10)} '
                f'C{_f(cx + r - 10)} {_f(cy - 30)} {_f(cx + 14)} {_f(top + 16)} {_f(cx - 10)} {_f(top + 18)} C{_f(cx - 26)} {_f(top + 20)} {_f(cx - r + 6)} {_f(cy - 24)} {_f(cx - r - 2)} {_f(cy - 10)} Z" {hair} {ink}/>')
    if who == "girl":
        return (f'<path d="M{_f(cx - r - 3)} {_f(cy - 4)} C{_f(cx - r - 4)} {_f(top - 16)} {_f(cx + r + 4)} {_f(top - 16)} {_f(cx + r + 3)} {_f(cy - 4)} '
                f'C{_f(cx + r - 14)} {_f(cy - 22)} {_f(cx + 16)} {_f(top + 22)} {_f(cx)} {_f(top + 14)} C{_f(cx - 16)} {_f(top + 22)} {_f(cx - r + 14)} {_f(cy - 22)} {_f(cx - r - 3)} {_f(cy - 4)} Z" {hair} {ink}/>')
    # boy: a short cut with a tuft
    return (f'<path d="M{_f(cx - r - 2)} {_f(cy - 12)} C{_f(cx - r)} {_f(top - 12)} {_f(cx - 6)} {_f(top - 18)} {_f(cx + 6)} {_f(top - 6)} C{_f(cx + 14)} {_f(top - 20)} {_f(cx + r + 4)} {_f(top - 6)} {_f(cx + r + 2)} {_f(cy - 12)} '
            f'C{_f(cx + r - 12)} {_f(cy - 28)} {_f(cx + 10)} {_f(top + 20)} {_f(cx - 14)} {_f(top + 22)} C{_f(cx - 28)} {_f(top + 22)} {_f(cx - r + 6)} {_f(cy - 24)} {_f(cx - r - 2)} {_f(cy - 12)} Z" {hair} {ink}/>')


def body(who: str, pose: str) -> str:
    """The svg of one person's body (no face), on 240 x 400."""
    b = _BUILDS[_BUILD_OF[who]]
    cx = b["hx"]
    hx, hy, hr, rot = _head_of(who, pose)
    drop = hy - b["hy"] if pose == "sit" else 0            # a seated person is lower
    sy, hip, foot = b["sy"] + drop, b["hy2"] + drop, b["foot"]
    lean = 7 if pose == "slump" else 0
    skin, legs = "var(--skin, #f6cfa8)", "var(--legs, #2f3a55)"
    ink = f'stroke="{INK}" stroke-width="5" stroke-linejoin="round"'
    out = [f'<ellipse cx="{cx}" cy="{foot + 10}" rx="{b["sw"] + 34}" ry="9" fill="{INK}" opacity="0.16"/>']
    if pose == "sit":                    # a plain stool, so the person is not sitting on air
        out.append(f'<rect x="{cx - b["hw"] - 22}" y="{_f(hip + 4)}" width="{2 * b["hw"] + 44}" height="18" rx="8" fill="#c9a26b" {ink}/>'
                   f'<path d="M{cx - b["hw"] - 10} {_f(hip + 22)} L{cx - b["hw"] - 16} {foot + 6} M{cx + b["hw"] + 10} {_f(hip + 22)} L{cx + b["hw"] + 16} {foot + 6}" '
                   f'fill="none" stroke="{INK}" stroke-width="9" stroke-linecap="round"/>')
    out.append(_hair(who, hx, hy, hr, front=False))
    # Legs.
    lx, rx = cx - b["hw"] * 0.55, cx + b["hw"] * 0.55
    if pose == "sit":
        knee = hip + 20
        feet = ((lx - 10, knee), (lx - 12, foot - 6)), ((rx + 10, knee), (rx + 12, foot - 6))
        for hipx, (k, f) in zip((lx, rx), feet):
            out.append(_limb([(hipx, hip - 6), k, f], b["lw"], legs))
    elif pose == "walk":
        out.append(_limb([(lx, hip - 6), (lx - 10, (hip + foot) / 2), (lx - 30, foot - 10)], b["lw"], legs))
        out.append(_limb([(rx, hip - 6), (rx + 12, (hip + foot) / 2 - 4), (rx + 20, foot - 4)], b["lw"], legs))
    else:
        spread = 8 if pose in ("cheer", "shrug") else 3
        out.append(_limb([(lx, hip - 6), (lx - spread, foot - 6)], b["lw"], legs))
        out.append(_limb([(rx, hip - 6), (rx + spread, foot - 6)], b["lw"], legs))
    # Shoes.
    if pose == "walk":
        shoes = ((lx - 36, foot - 6, -14), (rx + 26, foot, 0))
    elif pose == "sit":
        shoes = ((lx - 16, foot, 0), (rx + 16, foot, 0))
    else:
        spread = 8 if pose in ("cheer", "shrug") else 3
        shoes = ((lx - spread - 6, foot, 0), (rx + spread + 6, foot, 0))
    for sx_, sy_, r_ in shoes:
        out.append(f'<ellipse cx="{_f(sx_)}" cy="{_f(sy_)}" rx="{_f(b["lw"] * 0.78)}" ry="{_f(b["lw"] * 0.4)}" transform="rotate({r_} {_f(sx_)} {_f(sy_)})" fill="{INK}"/>')
    # Torso: a soft shape from the shoulders to the hips (a skirt for the girl).
    sw, hw = b["sw"], b["hw"]
    tcx = cx + lean
    if who == "girl" and pose != "sit":
        out.append(f'<path d="M{_f(tcx - sw)} {_f(sy + 8)} Q{_f(tcx - sw)} {_f(sy - 12)} {_f(tcx - sw + 18)} {_f(sy - 12)} L{_f(tcx + sw - 18)} {_f(sy - 12)} Q{_f(tcx + sw)} {_f(sy - 12)} {_f(tcx + sw)} {_f(sy + 8)} '
                   f'L{_f(cx + hw + 20)} {_f(hip + 22)} Q{_f(cx)} {_f(hip + 32)} {_f(cx - hw - 20)} {_f(hip + 22)} Z" fill="currentColor" {ink}/>')
    else:
        out.append(f'<path d="M{_f(tcx - sw)} {_f(sy + 10)} Q{_f(tcx - sw)} {_f(sy - 12)} {_f(tcx - sw + 20)} {_f(sy - 12)} L{_f(tcx + sw - 20)} {_f(sy - 12)} Q{_f(tcx + sw)} {_f(sy - 12)} {_f(tcx + sw)} {_f(sy + 10)} '
                   f'L{_f(cx + hw)} {_f(hip)} Q{_f(cx + hw)} {_f(hip + 12)} {_f(cx + hw - 14)} {_f(hip + 12)} L{_f(cx - hw + 14)} {_f(hip + 12)} Q{_f(cx - hw)} {_f(hip + 12)} {_f(cx - hw)} {_f(hip)} Z" fill="currentColor" {ink}/>')
    # Neck, then the head, so a raised arm passes in front of the body but behind nothing it should not.
    out.append(f'<rect x="{_f(hx - b["neck"] + lean * 0.4)}" y="{_f(hy + hr - 12)}" width="{2 * b["neck"]}" height="{_f(max(8.0, sy - 12 - (hy + hr - 12) + 8))}" rx="8" fill="{skin}" {ink}/>')
    head = [f'<circle cx="{_f(hx - hr + 1)}" cy="{_f(hy + 4)}" r="9" fill="{skin}" {ink}/><circle cx="{_f(hx + hr - 1)}" cy="{_f(hy + 4)}" r="9" fill="{skin}" {ink}/>',
            f'<circle cx="{_f(hx)}" cy="{_f(hy)}" r="{hr}" fill="{skin}" {ink}/>', _hair(who, hx, hy, hr, front=True)]
    out.append(f'<g transform="rotate({_f(rot)} {_f(hx)} {_f(hy + hr)})">' + "".join(head) + "</g>")
    # Arms: sleeves in the shirt colour, hands in skin. Drawn last: they pass in front.
    l1, l2 = b["arm"]
    for side, (el, hand) in zip((-1, 1), _ARMS[pose]):
        sx_ = tcx + side * (sw - 6)
        sh = (sx_, sy + 2)
        e = (sx_ + side * el[0] * l1, sy + 2 + el[1] * l1)
        h = (sx_ + side * hand[0] * l2, sy + 2 + hand[1] * l2) if abs(hand[0]) > 1 or abs(hand[1]) > 1.05 else \
            (e[0] + side * (hand[0] - el[0]) * l2, e[1] + (hand[1] - el[1]) * l2)
        if abs(hand[0]) > 1 or abs(hand[1]) > 1.05:      # given from the shoulder: keep the forearm its length
            dx, dy = h[0] - e[0], h[1] - e[1]
            n = math.hypot(dx, dy) or 1.0
            h = (e[0] + dx / n * l2, e[1] + dy / n * l2)
        out.append(_limb([sh, e, h], b["aw"], "currentColor"))
        out.append(f'<circle cx="{_f(h[0])}" cy="{_f(h[1])}" r="{_f(b["aw"] * 0.56)}" fill="{skin}" {ink}/>')
        if pose == "point" and side == 1:
            out.append(f'<path d="M{_f(h[0] + 6)} {_f(h[1] - 2)} L{_f(h[0] + 26)} {_f(h[1] - 4)}" fill="none" stroke="{INK}" stroke-width="15" stroke-linecap="round"/>'
                       f'<path d="M{_f(h[0] + 6)} {_f(h[1] - 2)} L{_f(h[0] + 26)} {_f(h[1] - 4)}" fill="none" stroke="{skin}" stroke-width="8" stroke-linecap="round"/>')
        if pose == "phone" and side == 1:
            out.append(f'<rect x="{_f(h[0] - 12)}" y="{_f(h[1] - 40)}" width="26" height="44" rx="6" fill="#2b3347" {ink}/>'
                       f'<rect x="{_f(h[0] - 7)}" y="{_f(h[1] - 34)}" width="16" height="28" rx="2" fill="#9fd0ff"/>')
    return "".join(out)


def face(mood: str, blink: bool = False) -> str:
    """One face around (0, 0), for a head of radius 46: brows, eyes, mouth."""
    ink = f'fill="none" stroke="{INK}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"'
    brows = {"happy": "M-26 -22 Q-16 -29 -7 -23 M7 -23 Q16 -29 26 -22",
             "neutral": "M-25 -22 L-8 -22 M8 -22 L25 -22",
             "sad": "M-26 -18 L-8 -26 M8 -26 L26 -18",
             "angry": "M-26 -27 L-7 -18 M7 -18 L26 -27",
             "surprised": "M-26 -30 Q-16 -37 -7 -31 M7 -31 Q16 -37 26 -30",
             "thinking": "M-26 -20 L-8 -22 M7 -29 Q16 -35 26 -28"}[mood]
    out = [f'<path d="{brows}" {ink}/>']
    if blink:
        out.append(f'<path d="M-23 -5 Q-16 0 -9 -5 M9 -5 Q16 0 23 -5" {ink}/>')
    elif mood == "surprised":
        out.append(f'<circle cx="-16" cy="-6" r="8.5" fill="#fff" stroke="{INK}" stroke-width="4"/><circle cx="16" cy="-6" r="8.5" fill="#fff" stroke="{INK}" stroke-width="4"/>'
                   f'<circle cx="-16" cy="-6" r="3.6" fill="{INK}"/><circle cx="16" cy="-6" r="3.6" fill="{INK}"/>')
    elif mood == "happy":
        out.append(f'<path d="M-23 -4 Q-16 -13 -9 -4 M9 -4 Q16 -13 23 -4" {ink}/>')
    else:
        look = 3 if mood == "thinking" else 0
        out.append(f'<ellipse cx="{-16 + look}" cy="{-6 - look}" rx="4.6" ry="6.4" fill="{INK}"/><ellipse cx="{16 + look}" cy="{-6 - look}" rx="4.6" ry="6.4" fill="{INK}"/>')
    mouth = {"happy": f'<path d="M-17 12 Q0 34 17 12 Z" fill="#7a2434" stroke="{INK}" stroke-width="5" stroke-linejoin="round"/><path d="M-9 22 Q0 28 9 22" fill="none" stroke="#f08a8a" stroke-width="5" stroke-linecap="round"/>',
             "neutral": f'<path d="M-10 19 L10 19" {ink}/>',
             "sad": f'<path d="M-13 24 Q0 12 13 24" {ink}/>',
             "angry": f'<path d="M-13 24 Q0 13 13 24" {ink}/><path d="M-9 20 L9 20" {ink}/>',
             "surprised": f'<ellipse cx="0" cy="22" rx="8" ry="11" fill="#7a2434" stroke="{INK}" stroke-width="5"/>',
             "thinking": f'<path d="M-2 20 Q8 16 15 21" {ink}/>'}[mood]
    out.append(mouth)
    if mood == "happy":
        out.append('<circle cx="-29" cy="10" r="7" fill="#f08a8a" opacity="0.5"/><circle cx="29" cy="10" r="7" fill="#f08a8a" opacity="0.5"/>')
    return "".join(out)


def symbols() -> str:
    """Every body and every face as svg symbols, for the page's sprite. A body's data-head is
    where its face goes: "cx,cy,r,turn"."""
    out = []
    for who in WHO:
        for pose in POSES:
            hx, hy, hr, rot = _head_of(who, pose)
            out.append(f'<symbol id="sc-toon-{who}-{pose}" viewBox="0 0 {W} {H}" overflow="visible" '
                       f'data-head="{_f(hx)},{_f(hy)},{hr},{_f(rot)}">{body(who, pose)}</symbol>')
    for mood in MOODS:
        out.append(f'<symbol id="sc-toon-face-{mood}" viewBox="-60 -60 120 120" overflow="visible">{face(mood)}</symbol>')
        out.append(f'<symbol id="sc-toon-face-{mood}-blink" viewBox="-60 -60 120 120" overflow="visible">{face(mood, True)}</symbol>')
    return "".join(out)


def heads() -> dict:
    """{"who-pose": [cx, cy, r, turn]}: where each body's face goes (the page's table)."""
    return {f"{who}-{pose}": [round(v, 1) for v in _head_of(who, pose)] for who in WHO for pose in POSES}


def config() -> str:
    """What the page needs to fill a data-toon tag in, as JSON."""
    return json.dumps({"who": WHO, "poses": POSES, "moods": MOODS, "skins": SKINS, "hairs": HAIRS,
                       "shirts": SHIRTS, "heads": heads(), "w": W, "h": H}, separators=(",", ":"))


def person(who: str, pose: str = "stand", mood: str = "happy", shirt: str = "#4c8dff",
           skin: str = "light", hair: str = "brown") -> str:
    """One whole person as an svg document (for a look at the kit, and for tests)."""
    hx, hy, hr, rot = _head_of(who, pose)
    k = hr / 46.0
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" overflow="visible" '
            f'style="color:{shirt}; --skin:{SKINS.get(skin, skin)}; --hair:{HAIRS.get(hair, hair)}">{body(who, pose)}'
            f'<g transform="rotate({_f(rot)} {_f(hx)} {_f(hy + hr)}) translate({_f(hx)} {_f(hy)}) scale({_f(k)})">{face(mood)}</g></svg>')
