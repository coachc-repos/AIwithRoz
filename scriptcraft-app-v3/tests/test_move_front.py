"""↥ Scenes moved to the very start: ids, word times, the read text and the sound's order."""
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import explainer_reorder as ro  # noqa: E402


class MoveFront(unittest.TestCase):
    def test_ids_are_numbered_again_in_playing_order(self):
        ids = ["s01", "s02", "s03", "s04", "s05"]
        m = ro.id_map(ids, 2, 3)
        self.assertEqual(m, {"s03": "s01", "s04": "s02", "s01": "s03", "s02": "s04"})
        self.assertNotIn("s05", m)                                   # (the scenes after the moved ones keep their ids)

    def test_everything_under_an_id_follows_at_once(self):
        m = {"s03": "s01", "s01": "s02", "s02": "s03"}
        got = ro.rename_ids({"s01": {"after": "s03"}, "hidden": ["s02", "vi_1", "s09"], "s02>s03": 1, "note": "see s01 here"}, m)
        self.assertEqual(got, {"s02": {"after": "s01"}, "hidden": ["s03", "vi_1", "s09"], "s03>s01": 1, "note": "see s01 here"})

    def test_section_tag_gets_the_new_id_only(self):
        raw = '<section id="s13" data-at="On Monday"><p id="x">s13</p></section>'
        self.assertEqual(ro.retag_id(raw, "s01"), '<section id="s01" data-at="On Monday"><p id="x">s13</p></section>')

    def test_words_move_with_the_sound(self):
        words = [{"text": "A", "start": 0.1, "end": 0.4}, {"text": "B", "start": 0.6, "end": 0.9},
                 {"text": "C", "start": 2.0, "end": 2.4}, {"text": "D", "start": 3.2, "end": 3.5}]
        got = ro.moved_words(words, 2, 3, a=1.2, b=2.8, lead=1.85)      # C goes first; 0.65 s of its pause is left out
        self.assertEqual([w["text"] for w in got], ["C", "A", "B", "D"])
        self.assertEqual([w["start"] for w in got], [0.15, 1.05, 1.55, 2.55])
        self.assertEqual(ro.moved_text("A B. C! D.", words, 2, 3), "C! A B. D.")

    def test_sound_is_put_in_front(self):
        with tempfile.TemporaryDirectory() as td:
            src, out = Path(td) / "n.wav", Path(td) / "o.wav"
            # 1 s of a 300 Hz tone, 1 s of silence, 1 s of a 900 Hz tone
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=300:d=1", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo:d=1",
                            "-f", "lavfi", "-i", "sine=f=900:d=1", "-filter_complex",
                            "[0:a]aresample=48000,aformat=channel_layouts=stereo[a];[1:a]atrim=duration=1[b];[2:a]aresample=48000,aformat=channel_layouts=stereo[c];[a][b][c]concat=n=3:v=0:a=1",
                            "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(src)], check=True)
            ro.rotate_sound(src, 1.5, 3.0, out, lead=1.9)
            with wave.open(str(out)) as w:
                self.assertAlmostEqual(w.getnframes() / w.getframerate(), 2.6, places=2)      # (0.4 s of the pause left out)
                import struct
                def loud(t0, t1):
                    w.setpos(int(t0 * 48000)); b = w.readframes(int((t1 - t0) * 48000))
                    return max(abs(x) for x in struct.unpack("<%dh" % (len(b) // 2), b))
                self.assertEqual(loud(0.0, 0.09), 0)                 # the short quiet lead
                self.assertGreater(loud(0.2, 1.0), 1000)             # the moved tone plays first
                self.assertGreater(loud(1.2, 2.0), 1000)             # then the old start
                self.assertEqual(loud(2.15, 2.55), 0)                # then the rest of the pause


if __name__ == "__main__":
    unittest.main()
