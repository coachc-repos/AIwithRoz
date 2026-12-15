"""How far a run is and how long it has left (user 2026-12-15: "an accurate progress bar on idea
generation, briefing creation, and script creation").

A run reaches marks: a step that started, an idea that is written, 400 words of the script. For every
mark the clock knows, from the runs before this one, how long a run still took after it. So:

    time left = what past runs took after the newest mark, less the time since that mark
    percent   = time gone / (time gone + time left)

A finished run adds its own times, so the bar follows what the runs take on this machine with these
settings. Time the run waits for the user (the hook pick) does not count. A run that is later than
the runs before it holds its percent and says so: the bar never runs ahead to 100.

The times are kept in ~/.scriptcraft/run_timings.json (seconds and mark names only). The file next
to this one, run_timings_seed.json, holds times from earlier runs for a machine that has none.
"""
from __future__ import annotations

import json
import os
import statistics
import threading
import time
from pathlib import Path
from typing import Callable, Optional

PATH = Path(os.environ.get("SCRIPTCRAFT_RUN_TIMINGS_FILE")
            or (Path.home() / ".scriptcraft" / "run_timings.json")).expanduser()
SEED = Path(__file__).with_name("run_timings_seed.json")
KEEP = 40                  # runs kept for each kind
USE = 5                    # the newest runs an estimate is the median of
TOP = 99.0                 # the bar's limit before the run has ended
_LOCK = threading.Lock()
on_saved: Optional[Callable[[], None]] = None      # the cloud app copies the file to storage
# Times are kept only where the app itself runs (web_gui.py as the program, the cloud app): a test that
# loads the app and makes a two-second run must not teach the bar that runs take two seconds.
RECORD = os.environ.get("SCRIPTCRAFT_RUN_TIMINGS") == "1"


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def history(kind: str) -> tuple:
    """(this machine's runs of the kind, newest first; the seed's runs)."""
    with _LOCK:
        mine = list(reversed((_read(PATH).get("runs") or {}).get(kind) or []))
    seed = list(reversed((_read(SEED).get("runs") or {}).get(kind) or []))
    ok = lambda r: isinstance(r, dict) and isinstance(r.get("marks"), dict) and (r.get("total") or 0) > 0
    return [r for r in mine if ok(r)], [r for r in seed if ok(r)]


def record(kind: str, sig: str, marks: dict, total: float) -> None:
    """Keep one finished run's times."""
    if not RECORD:
        return
    run = {"sig": sig, "at": int(time.time()), "total": round(total, 1),
           "marks": {k: round(v, 1) for k, v in marks.items()}}
    with _LOCK:
        data = _read(PATH)
        runs = data.setdefault("runs", {})
        runs[kind] = ((runs.get(kind) or []) + [run])[-KEEP:]
        data["v"] = 1
        try:
            PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(tmp, PATH)
        except OSError:
            return
    if on_saved:
        try:
            on_saved()
        except Exception:  # noqa: BLE001 - the local file is saved
            pass


def learned(hist: tuple, sig: str, key: str) -> Optional[float]:
    """Seconds a run still took after mark `key`: the median of the newest runs that reached it.
    Runs with the same settings decide when there are any (a mark none of them reached is not
    known: the clock goes on from its last mark). Without such runs, this machine's other runs of
    the kind are used, then the seed's."""
    for runs in hist:
        same = [r for r in runs if r.get("sig") == sig]
        if same:
            runs = same
        have = [r for r in runs if key in r["marks"]]
        if have:
            return float(statistics.median(max(0.0, r["total"] - r["marks"][key]) for r in have[:USE]))
        if same:
            return None
    return None


class RunClock:
    """One run's clock. mark() what the run reaches; snapshot() is the bar; finish() ends it."""

    def __init__(self, kind: str, sig: str = "", now: Callable[[], float] = time.time):
        self.kind, self.sig = kind, str(sig or "")
        self._now = now
        self._t0 = now()
        self._paused_at: Optional[float] = None
        self._paused = 0.0
        self._hist = history(kind)
        self._lock = threading.RLock()
        self.marks: dict = {}
        self._tracks: dict = {}
        self._pct = 0.0
        self._total: Optional[float] = None
        self.done = False
        self.mark("start")

    # -- time: the seconds the run has worked (a wait for the user does not count) ----------
    def active(self) -> float:
        with self._lock:
            if self._total is not None:
                return self._total
            now = self._now()
            held = self._paused + ((now - self._paused_at) if self._paused_at is not None else 0.0)
            return max(0.0, now - self._t0 - held)

    def pause(self) -> None:
        with self._lock:
            if self._paused_at is None and not self.done:
                self._paused_at = self._now()

    def resume(self) -> None:
        with self._lock:
            if self._paused_at is not None:
                self._paused += self._now() - self._paused_at
                self._paused_at = None

    # -- marks ---------------------------------------------------------------------------
    def mark(self, key: str, track: str = "main", end: bool = False) -> None:
        """The run reached `key` (the first time counts). Work that goes on side by side has a
        track each (Claude and Grok writing ideas); end=True closes the track."""
        with self._lock:
            if self.done:
                return
            full = f"{track}|{key}"
            tr = self._tracks.get(track)
            if full in self.marks:
                if end and tr:
                    tr["open"] = False
                return
            t = self.active()
            self.marks[full] = t
            left = learned(self._hist, self.sig, full)
            if left is None and tr and tr["left"] is not None:
                left = max(0.0, tr["left"] - (t - tr["t"]))       # no run had this mark: go on from the last one
            self._tracks[track] = {"t": t, "left": left, "open": not end}

    def _left(self, e: float) -> tuple:
        """(seconds left, later than the runs before) from the newest mark of each open track."""
        side = [tr for name, tr in self._tracks.items() if name != "main" and tr["open"] and tr["left"] is not None]
        use = side or [tr for name, tr in self._tracks.items() if name == "main" and tr["left"] is not None]
        if not use:
            return None, False
        best, late = 0.0, False
        for tr in use:
            left = tr["left"] - (e - tr["t"])
            if left < 1.0:                       # past the time the runs before took
                over = 1.0 - left
                left, is_late = 1.0 + 0.3 * over, over > 5.0
            else:
                is_late = False
            if left >= best:
                best, late = left, is_late
        return best, late

    def snapshot(self, fallback: Optional[float] = None) -> dict:
        """The bar now: pct (None when no run of this kind was ever timed and no fallback is
        given), eta in seconds, elapsed seconds, paused, late."""
        with self._lock:
            e = self.active()
            if self.done:
                return {"pct": 100.0, "eta": 0, "elapsed": int(e), "paused": False, "late": False, "timed": True}
            left, late = self._left(e)
            if left is None:
                pct = None if fallback is None else max(self._pct, min(float(fallback), TOP))
                if pct is not None:
                    self._pct = pct
                return {"pct": pct, "eta": None, "elapsed": int(e), "paused": self._paused_at is not None,
                        "late": False, "timed": False}
            pct = 100.0 * e / (e + left) if (e + left) > 0 else 0.0
            self._pct = max(self._pct, min(pct, TOP))
            return {"pct": round(self._pct, 1), "eta": int(round(left)), "elapsed": int(e),
                    "paused": self._paused_at is not None, "late": late, "timed": True}

    def finish(self, ok: bool = True) -> None:
        """The run ended. A run that ended well adds its times to the history."""
        with self._lock:
            if self.done:
                return
            self.resume()
            total = self.active()
            self._total, self.done = total, True
            marks = dict(self.marks)
        if ok and total >= 2.0:
            record(self.kind, self.sig, marks, total)


# Clocks of runs that are one request (the brief): the page asks for the bar while the request is open.
_CLOCKS: dict = {}


def open_clock(cid: str, kind: str, sig: str = "") -> RunClock:
    clock = RunClock(kind, sig)
    cid = str(cid or "")[:80]
    if cid:
        with _LOCK:
            now = time.time()
            for k in [k for k, (c, at) in _CLOCKS.items() if now - at > 3600]:
                _CLOCKS.pop(k, None)
            _CLOCKS[cid] = (clock, now)
    return clock


def find_clock(cid: str) -> Optional[RunClock]:
    got = _CLOCKS.get(str(cid or ""))
    return got[0] if got else None
