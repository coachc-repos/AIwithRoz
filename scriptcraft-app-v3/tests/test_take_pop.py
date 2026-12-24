"""A pop at the end of an ElevenLabs take is cut off before the take goes into the narration."""
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import web_gui  # noqa: E402


def _make(path, graph):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", graph, "-ar", "44100", "-ac", "1", str(path)], check=True)


def _len(path):
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


class TakePop(unittest.TestCase):
    def test_pop_after_the_voice_is_cut(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.wav"      # 2 s of voice that fades, 0.15 s of quiet, a 50 ms burst
            _make(p, "sine=f=220:d=2.2,volume='if(lt(t,1.9),0.4,if(lt(t,2.0),0.4*(2.0-t)*10,if(lt(t,2.15),0,0.9)))':eval=frame")
            cut = web_gui._eleven_fix_depop(p)
            self.assertGreater(cut, 0.05)
            self.assertLess(_len(p), 2.16)
            self.assertGreater(_len(p), 1.99)                # (the voice itself is whole)

    def test_a_real_last_word_stays(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.wav"      # a short pause, then 0.3 s more voice: a last word, not a pop
            _make(p, "sine=f=220:d=2.5,volume='if(lt(t,1.9),0.4,if(lt(t,2.2),0,0.4))':eval=frame")
            self.assertEqual(web_gui._eleven_fix_depop(p), 0.0)
            self.assertAlmostEqual(_len(p), 2.5, places=2)

    def test_a_soft_last_consonant_stays(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.wav"      # the release of a last "t": short, after a stop, but soft
            _make(p, "sine=f=220:d=2.2,volume='if(lt(t,2.0),0.4,if(lt(t,2.15),0,0.08))':eval=frame")
            self.assertEqual(web_gui._eleven_fix_depop(p), 0.0)

    def test_voice_to_the_end_stays(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.wav"
            _make(p, "sine=f=220:d=1.5,volume=0.4")
            self.assertEqual(web_gui._eleven_fix_depop(p), 0.0)


if __name__ == "__main__":
    unittest.main()
