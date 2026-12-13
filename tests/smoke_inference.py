"""End-to-end plumbing check with two synthesized voices and known timing.
Needs the voice engine installed (setup_backend.py) and espeak-ng. Not an accuracy benchmark."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import numpy as np
import soundfile as sf

BACKEND = Path(__file__).resolve().parents[1] / "src/main/resources/backend"
SR = 22050
LINES = [("en-us+m3", "Did you find the diamond sword in the cave"),
         ("en-us+f2", "Yes I found it right next to the lava lake"),
         ("en-us+m3", "That is amazing, we should hurry back to the village"),
         ("en-us+f2", "Wait for me, I need to grab my pickaxe first"),
         ("en-us+m3", "Okay but please be quick, it is getting dark outside"),
         ("en-us+f2", "Do not worry, I am coming right now")]


def speak(voice, text):
    with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
        subprocess.run(["espeak-ng", "-v", voice, "-s", "150", "-w", tmp.name, text], check=True)
        data, rate = sf.read(tmp.name, dtype="float32")
    if rate != SR:
        from scipy.signal import resample_poly
        data = resample_poly(data, SR, rate).astype("float32")
    return data


def run(audio, extra):
    out = audio.with_suffix(".json")
    python = BACKEND / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    subprocess.run([str(python), str(BACKEND / "analyze.py"), "--audio", str(audio), "--output", str(out), *extra],
                   check=True, stdout=subprocess.DEVNULL)
    return json.loads(out.read_text())


class SmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        parts, cls.truth, t = [np.zeros(int(3 * SR), dtype="float32")], [], 3.0   # 3 s of silence first
        for voice, text in LINES:
            clip = speak(voice, text)
            cls.truth.append((t, t + len(clip) / SR, voice))
            parts += [clip, np.zeros(int(0.6 * SR), dtype="float32")]
            t += len(clip) / SR + 0.6
        cls.audio = Path(cls.tmp.name) / "scene.wav"
        sf.write(cls.audio, np.concatenate(parts), SR)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def score(self, result):
        """Returns (speaker accuracy over detected speech, share of the spoken time that was detected)."""
        from scipy.optimize import linear_sum_assignment
        voices = sorted({v for *_, v in self.truth})
        count = len(result["speakers"])
        overlap = np.zeros((count, len(voices)))
        for s in result["segments"]:
            for a, b, v in self.truth:
                overlap[s["speaker"], voices.index(v)] += max(0.0, min(s["end"], b) - max(s["start"], a))
        rows, cols = linear_sum_assignment(-overlap)
        return overlap[rows, cols].sum() / overlap.sum(), overlap.sum() / sum(b - a for a, b, _ in self.truth)

    def test_two_voices_with_a_known_count(self):
        result = run(self.audio, ["--speakers", "2"])
        self.assertEqual(len(result["speakers"]), 2)
        self.assertFalse(result["estimated"])
        accuracy, coverage = self.score(result)
        self.assertGreater(accuracy, 0.95)     # nearly every detected moment goes to the right voice
        self.assertGreater(coverage, 0.7)      # speech detection trims quiet word endings, which is fine

    def test_silence_does_not_shift_timestamps(self):
        result = run(self.audio, ["--speakers", "2"])
        self.assertGreaterEqual(result["segments"][0]["start"], 2.5)      # nothing painted in the leading silence
        self.assertAlmostEqual(result["duration"], self.truth[-1][1] + 0.6, delta=0.1)
        self.assertLessEqual(result["segments"][-1]["end"], result["duration"] + 0.01)

    def test_automatic_count_runs_and_reports_itself(self):
        result = run(self.audio, [])
        self.assertTrue(result["estimated"])
        self.assertGreaterEqual(len(result["speakers"]), 1)
        self.assertEqual(sorted(result["speakers"][0]), ["color", "id", "name", "seconds"])

    def test_output_is_well_formed(self):
        result = run(self.audio, ["--speakers", "2"])
        previous_end = -1
        for s in result["segments"]:
            self.assertGreater(s["end"], s["start"])
            self.assertGreaterEqual(s["start"], previous_end - 1e-6)
            self.assertIn("uncertain", s)
            self.assertTrue(0 <= s["color"] <= 0xffffff)
            previous_end = s["end"]


if __name__ == "__main__":
    unittest.main()
