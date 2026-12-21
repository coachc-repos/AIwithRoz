"""🔉 Transition sounds (user, 2026-12-18: "download some of the open source sound effects that we can then use
during those transitions as an option").

An option, off unless the video turns it on (project.data["fx_sfx"]; the user said on 2026-12-10 that they did
not want sounds on transitions, so nothing changes for a video that does not ask). With it on, each stylized
transition (explainer_video.TRANSITION_STYLES) plays one short sound as it starts: a whoosh on the moves, a
shutter on the shutter snap, a lens motor on the lens flip, and so on (STYLE_SOUND).

Every sound works with no file: it is made here, the same every time (like explainer_video.sfx_click). A
recorded sound replaces the made one when its file is in static/explainer/sfx/ under the kind's name
(fx-whoosh.wav, fx-shutter.wav, fx-swish.wav ...; 48 kHz, mono, 16 bit, as click.wav is). `fetch` downloads an APPROVED list
of open-licence files into that folder, converts them and notes each one in the folder's README. Nothing in
the app calls `fetch`: it is run by hand, after the user has agreed to the exact files.

The page lists the moments (runtime.js __xvSfx, kinds "fx-..."); the render mixes them into the same track as
the click sounds (explainer_video.sfx_track) and the preview plays the same samples.
"""
from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Optional

SR = 48000
KEY = "fx_sfx"                    # project.data: transition sounds on for this video
SFX_DIR = Path(__file__).resolve().parent / "static" / "explainer" / "sfx"
MAX_SECONDS = 1.6                 # a downloaded sound is cut to this (a transition is 0.4 to 1.3 s)

# kind: its file (when one is there), how loud, how long the made one is, and what it is
KINDS = {
    "fx-whoosh": {"fx": "whoosh", "file": "fx-whoosh.wav", "peak": 0.20, "file_peak": 0.24, "dur": 0.50,
                  "what": "a soft rush of air: the moves (zoom, cube, warp, split, liquid, whip pan)"},
    "fx-shutter": {"fx": "shutter", "file": "fx-shutter.wav", "peak": 0.24, "file_peak": 0.28, "dur": 0.20,
                   "what": "a camera shutter: the shutter snap"},
    "fx-lens": {"fx": "lens", "file": "fx-lens.wav", "peak": 0.16, "file_peak": 0.22, "dur": 1.00,
                "what": "a lens motor turning and stopping: the lens flip"},
    "fx-glitch": {"fx": "glitch", "file": "fx-glitch.wav", "peak": 0.15, "file_peak": 0.20, "dur": 0.34,
                  "what": "a short digital stutter: glitch and pixel"},
    "fx-impact": {"fx": "impact", "file": "fx-impact.wav", "peak": 0.30, "file_peak": 0.32, "dur": 0.55,
                  "what": "a low hit: the opening's slam and light speed"},
    "fx-paper": {"fx": "paper", "file": "fx-paper.wav", "peak": 0.17, "file_peak": 0.22, "dur": 0.48,
                 "what": "a page turning: the page curl and the ink wipe"},
    "fx-shimmer": {"fx": "shimmer", "file": "fx-shimmer.wav", "peak": 0.13, "file_peak": 0.18, "dur": 0.62,
                   "what": "a light airy rise: light leak, film burn, strobe wipe"},
    "fx-bells": {"fx": "bells", "file": "fx-bells.wav", "peak": 0.16, "file_peak": 0.22, "dur": 0.95,
                 "what": "sleigh bells: the Christmas transition"},
    # 2026-12-20, for the styles of the user's transition spec ("paired SFX on every non-hard transition": a
    # whoosh, a riser, a zap ...). Still only when the video has transition sounds on.
    "fx-swish": {"fx": "swish", "file": "fx-swish.wav", "peak": 0.19, "file_peak": 0.24, "dur": 0.30,
                 "what": "a short sharp swish: the whip pan up and the chevron wipes"},
    "fx-zap": {"fx": "zap", "file": "fx-zap.wav", "peak": 0.14, "file_peak": 0.20, "dur": 0.18,
               "what": "a quick digital zap: the data tear and the glitch cut"},
    "fx-riser": {"fx": "riser", "file": "fx-riser.wav", "peak": 0.17, "file_peak": 0.22, "dur": 0.55,
                 "what": "air that rises to the cut: the fly-through, the title push, the push-through, the burn flash"},
    "fx-suck": {"fx": "suck", "file": "fx-suck.wav", "peak": 0.17, "file_peak": 0.22, "dur": 0.40,
                "what": "a whoosh played backwards, pulled in: the pull-back vanish"},
    "fx-pop": {"fx": "pop", "file": "fx-pop.wav", "peak": 0.20, "file_peak": 0.24, "dur": 0.32,
               "what": "a puff of air and a soft pop: the iris wipe"},
    "fx-air": {"fx": "air", "file": "fx-air.wav", "peak": 0.07, "file_peak": 0.10, "dur": 0.30,
               "what": "a breath, very quiet: the soft cut and the slow dissolve"},
}
STYLE_SOUND = {
    "glitch": "fx-glitch", "pixel": "fx-glitch",
    "paint": "fx-paper", "curl": "fx-paper",
    "lightleak": "fx-shimmer", "burn": "fx-shimmer", "shatter": "fx-shimmer",
    "warp": "fx-whoosh", "cube": "fx-whoosh", "zoom": "fx-whoosh", "liquid": "fx-whoosh", "split": "fx-whoosh",
    "whip": "fx-whoosh",
    "lightspeed": "fx-impact", "slam": "fx-impact",
    "lens": "fx-lens", "shutter": "fx-shutter",
    "xmas": "fx-bells",
    "whipy": "fx-swish", "chevron": "fx-swish", "chevronl": "fx-swish",
    "tear": "fx-zap", "glitchcut": "fx-zap",
    "flythrough": "fx-riser", "titlepush": "fx-riser", "punch": "fx-riser", "flash": "fx-riser",
    "radial": "fx-impact",
    "vanish": "fx-suck",
    "iris": "fx-pop",
    "softcut": "fx-air", "dissolve": "fx-air",
}


def on(data: Optional[dict]) -> bool:
    return bool((data or {}).get(KEY))


def page_map(data: Optional[dict]) -> Optional[dict]:
    """For the page: {transition style: sound kind}, or None when transition sounds are off."""
    return dict(STYLE_SOUND) if on(data) else None


def is_fx(kind: str) -> bool:
    return str(kind or "").startswith("fx-")


class _Noise:
    """White noise, the same every time."""

    def __init__(self, seed: int):
        self.s = (seed * 7919 + 1) & 0x7FFFFFFF

    def __call__(self) -> float:
        self.s = (self.s * 1103515245 + 12345) & 0x7FFFFFFF
        return self.s / 0x7FFFFFFF * 2 - 1


def _made(shape: str, n: int, sr: int) -> list:
    out, dur = [], n / sr
    w = _Noise(len(shape) * 13 + 5)
    lp = bp = hp_prev = ph = ph2 = 0.0
    if shape == "glitch":
        # eight short pieces, each a square note or a burst of noise, cut hard: a signal that stutters
        cuts = _Noise(31)
        pieces = [(abs(cuts()), 180 + 2400 * abs(cuts()), abs(cuts()) > 0.72) for _ in range(8)]
    if shape == "paper":
        grains = _Noise(47)
        crackle = [0.35 + 0.65 * abs(grains()) for _ in range(40)]
    for i in range(n):
        t = i / sr
        u = t / dur
        x = w()
        if shape == "whoosh":
            # air through a band that opens and closes as the thing goes past
            c = 0.012 + 0.2 * math.sin(math.pi * min(1.0, u * 1.08)) ** 2
            lp += c * (x - lp)
            bp += 0.35 * c * (lp - bp) + 0.02 * (lp - bp)
            v = (lp - bp) * math.sin(math.pi * u) ** 1.5
        elif shape == "shutter":
            # two mechanical clicks 70 ms apart (the curtain shuts, the curtain opens), the second lower
            v = 0.0
            for at, hz, gain in ((0.004, 1900.0, 1.0), (0.074, 1500.0, 0.8)):
                d = t - at
                if d < 0:
                    continue
                hp = x - hp_prev * 0.8
                v += gain * (hp * math.exp(-d / 0.0026) * 0.8 + math.sin(2 * math.pi * hz * d) * math.exp(-d / 0.005) * 0.5
                             + math.sin(2 * math.pi * 150.0 * d) * math.exp(-d / 0.014) * 0.7)
            hp_prev = x
        elif shape == "lens":
            # a small motor: a note that runs up, holds and runs down, a little rough, then the stop
            f = 190 + 330 * math.sin(math.pi * min(1.0, u / 0.86)) ** 0.8
            ph += 2 * math.pi * f / sr
            ph2 += 2 * math.pi * f * 2.02 / sr
            saw = (ph / (2 * math.pi)) % 1.0 * 2 - 1
            lp += 0.2 * (saw - lp)
            env = min(1.0, t / 0.05) * (1.0 if u < 0.84 else max(0.0, 1 - (u - 0.84) / 0.05))
            v = (lp * 0.55 + 0.25 * math.sin(ph2) + 0.1 * x) * env * (0.8 + 0.2 * math.sin(2 * math.pi * 31 * t))
            d = t - dur * 0.86                      # the stop: a soft knock as the lens seats
            if d >= 0:
                v += (math.sin(2 * math.pi * 320.0 * d) * math.exp(-d / 0.012) + x * math.exp(-d / 0.003) * 0.5) * 1.1
        elif shape == "glitch":
            k = min(7, int(u * 8))
            lvl, hz, noisy = pieces[k]
            inside = (u * 8) % 1.0
            gate = 1.0 if inside < 0.3 + 0.6 * lvl else 0.0
            sq = 1.0 if math.sin(2 * math.pi * hz * t) > 0 else -1.0
            v = gate * (x * 0.7 if noisy else sq * 0.5 + x * 0.1) * (1 - 0.6 * u)
        elif shape == "impact":
            f = 46 + 70 * math.exp(-t / 0.04)
            ph += 2 * math.pi * f / sr
            lp += 0.06 * (x - lp)
            v = ((math.sin(ph) + 0.3 * math.sin(2 * ph)) * math.exp(-t / 0.16)
                 + lp * 2.2 * math.exp(-t / 0.05) + x * math.exp(-t / 0.004) * 0.35) * min(1.0, t / 0.002)
        elif shape == "paper":
            # a sheet moving: bright noise whose loudness crackles
            hp = x - hp_prev * 0.92
            hp_prev = x
            lp += 0.4 * (hp - lp)
            g = crackle[min(39, int(u * 40))]
            v = lp * g * math.sin(math.pi * u) ** 1.2
        elif shape == "bells":
            # sleigh bells: six shakes, each a handful of small bells (high notes that are not in tune with
            # each other) struck together and ringing for a moment, a little uneven like a hand shaking them
            v = 0.0
            for j in range(6):
                d = t - (0.01 + j * 0.135 + (0.02 if j % 2 else 0.0))
                if d < 0:
                    continue
                g = (0.75, 1.0, 0.7, 0.95, 0.65, 0.85)[j]
                for hz, a in ((2637.0, 0.5), (3323.0, 0.42), (4186.0, 0.36), (5274.0, 0.26), (6645.0, 0.16)):
                    v += g * a * math.sin(2 * math.pi * hz * (1 + 0.004 * j) * d) * math.exp(-d / (0.05 + 30.0 / hz))
                v += g * x * 0.35 * math.exp(-d / 0.004)
        elif shape == "swish":
            # a thin, bright rush that is over fast: noise through a band that opens high and closes
            c = 0.05 + 0.5 * math.sin(math.pi * min(1.0, u * 1.15)) ** 2
            hp = x - hp_prev * 0.85
            hp_prev = x
            lp += c * (hp - lp)
            v = lp * math.sin(math.pi * u) ** 2.2
        elif shape == "zap":
            # a square note that falls two octaves in a blink, with a crackle on it
            f = 3200.0 * (0.14 ** u)
            ph += 2 * math.pi * f / sr
            sq = 1.0 if math.sin(ph) > 0 else -1.0
            v = (sq * 0.5 + x * 0.35 * (1.0 if int(u * 14) % 2 == 0 else 0.3)) * (1 - u) ** 1.3 * min(1.0, t / 0.002)
        elif shape == "riser":
            # air and a faint note that both climb and swell, loudest just before the end, then gone
            c = 0.01 + 0.3 * u * u
            lp += c * (x - lp)
            bp += 0.3 * c * (lp - bp)
            f = 180.0 + 720.0 * u * u
            ph += 2 * math.pi * f / sr
            env = (u / 0.86) ** 2.4 if u < 0.86 else max(0.0, 1 - (u - 0.86) / 0.14) ** 1.5
            v = ((lp - bp) * 1.0 + 0.16 * math.sin(ph)) * env
        elif shape == "suck":
            # a whoosh backwards: it grows out of nothing, narrows upward and stops short
            c = 0.2 - 0.17 * u
            lp += c * (x - lp)
            bp += 0.3 * c * (lp - bp) + 0.02 * (lp - bp)
            env = u ** 2.6 if u < 0.9 else max(0.0, 1 - (u - 0.9) / 0.1)
            v = (lp - bp) * env
        elif shape == "pop":
            # a puff of air, then a soft low pop as the circle fills the frame
            c = 0.03 + 0.25 * math.sin(math.pi * min(1.0, u * 2.2)) ** 2
            lp += c * (x - lp)
            v = lp * 0.7 * math.sin(math.pi * min(1.0, u * 2.2)) ** 1.5
            d = t - 0.11
            if d >= 0:
                f = 95.0 + 150.0 * math.exp(-d / 0.02)
                ph += 2 * math.pi * f / sr
                v += math.sin(ph) * math.exp(-d / 0.05) * 1.2
        elif shape == "air":
            # a breath: dull noise that comes and goes
            lp += 0.04 * (x - lp)
            v = lp * math.sin(math.pi * u) ** 1.5
        else:                                       # shimmer: a few high, soft notes that rise, in air
            v = 0.0
            for j, hz in enumerate((1568.0, 2093.0, 2637.0, 3136.0)):
                start = j * 0.07
                d = t - start
                if d < 0:
                    continue
                v += math.sin(2 * math.pi * hz * (1 + 0.04 * u) * d) * min(1.0, d / 0.03) * math.exp(-d / 0.22) * (0.5 - 0.08 * j)
            hp = x - hp_prev * 0.9
            hp_prev = x
            v += hp * 0.06 * math.sin(math.pi * u)
        out.append(v * min(1.0, (n - i) / (sr * 0.02)))
    return out


def samples(kind: str, sr: int = SR, file_reader: Optional[Callable] = None) -> list:
    """One transition sound's samples (floats, -1..1): its recorded file when one is in the sfx folder
    (`file_reader(name, peak, sr)`: explainer_video._sfx_file), or the made sound."""
    k = KINDS.get(kind) or KINDS["fx-whoosh"]
    if file_reader is not None:
        got = file_reader(k["file"], k.get("file_peak") or k["peak"], sr)
        if got:
            return got
    x = _made(k["fx"], int(sr * k["dur"]), sr)
    top = max((abs(v) for v in x), default=0.0) or 1.0
    return [v / top * k["peak"] for v in x]


def has_file(kind: str) -> bool:
    return (SFX_DIR / (KINDS.get(kind) or {}).get("file", "-")).is_file()


def state() -> dict:
    """For the page: each sound, what it is, and whether a recorded file plays for it."""
    return {k: {"what": v["what"], "file": has_file(k)} for k, v in KINDS.items()}


# ---- Recorded sounds, from an approved list -------------------------------------------------------------
# Each item: {"kind": "fx-whoosh", "url": "https://...", "name": "the file's own name", "source": "the pack
# and its page", "licence": "Creative Commons Zero (CC0)", "start": 0.0 (seconds into the file, optional),
# "seconds": 0.8 (how much of it, optional), "member": "one file's name inside a pack's .zip (optional)"}. Only run with a list the user has agreed to, file by file.

def fetch(items: list, *, dest: Optional[Path] = None, opener: Optional[Callable] = None, run: Optional[Callable] = None,
          log: Callable = print) -> list:
    """Download each approved sound, make it 48 kHz mono 16 bit under its kind's name in the sfx folder, and
    note it in the folder's README. Returns the kinds that now have a file."""
    dest = Path(dest or SFX_DIR)
    dest.mkdir(parents=True, exist_ok=True)
    opener = opener or (lambda url: urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "sfx-fetch"}), timeout=60).read())
    run = run or (lambda cmd: subprocess.run(cmd, check=True, capture_output=True))
    done = []
    for it in items or []:
        kind = str(it.get("kind") or "")
        url = str(it.get("url") or "")
        if kind not in KINDS or not url.startswith("https://"):
            log(f"skipped {kind or '?'}: not a known sound or not an https link")
            continue
        raw = opener(url)
        if not raw or len(raw) > 12 * 1024 * 1024:
            log(f"skipped {kind}: empty or over 12 MB")
            continue
        member = str(it.get("member") or "")
        if member:                      # one named file out of a pack's zip (read from memory, nothing else unpacked)
            import io
            import zipfile
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    name = next(n for n in z.namelist() if n == member or n.endswith("/" + member))
                    raw = z.read(name)
            except (zipfile.BadZipFile, StopIteration, KeyError):
                log(f"skipped {kind}: {member} is not in that archive")
                continue
        with tempfile.TemporaryDirectory(prefix="sfx-") as tmp:     # (its own new folder: a download is untrusted data)
            src = Path(tmp) / ("in" + (Path(member or url.split("?")[0]).suffix or ".bin")[:6])
            src.write_bytes(raw)
            out = dest / KINDS[kind]["file"]
            part = out.with_suffix(".part.wav")
            secs = min(MAX_SECONDS, float(it.get("seconds") or MAX_SECONDS))
            cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", f"{float(it.get('start') or 0):.3f}",
                   "-i", str(src), "-t", f"{secs:.3f}", "-vn", "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le",
                   "-af", f"afade=t=in:d=0.004,afade=t=out:st={max(0.0, secs - 0.08):.3f}:d=0.08", "-f", "wav", str(part)]
            run(cmd)
            part.replace(out)
        with (dest / "README.txt").open("a", encoding="utf-8") as f:
            f.write(f"\n{KINDS[kind]['file']}\n    {KINDS[kind]['what'].capitalize()} (a transition sound; plays only when "
                    f"\"Transition sounds\" is on).\n    From \"{it.get('name') or Path(url).name}\", {it.get('source') or url}.\n"
                    f"    Licence: {it.get('licence') or 'see the source'}.\n    Cut to at most {secs:g} s, 48 kHz, mono, 16 bit; "
                    "nothing else was changed but its level.\n")
        done.append(kind)
        log(f"{kind}: {out.name} saved")
    return done


if __name__ == "__main__":
    # python explainer_fxsound.py fetch approved.json     (a JSON list of the items above)
    if len(sys.argv) == 3 and sys.argv[1] == "fetch":
        print(fetch(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))))
    else:
        print(json.dumps(state(), indent=1))
