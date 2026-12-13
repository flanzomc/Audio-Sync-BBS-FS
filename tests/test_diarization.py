"""Logic tests that need no model files: they run in seconds, anywhere."""
from pathlib import Path
import sys
import unittest
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/main/resources/backend"))
import diarization as d


def voices(centers, per_voice, noise=0.15, seed=0):
    """Fake voice fingerprints: unit vectors scattered around one centre per speaker."""
    rng = np.random.default_rng(seed)
    out, truth = [], []
    for who, center in enumerate(centers):
        for _ in range(per_voice):
            v = center + rng.normal(0, noise, center.shape)
            out.append(v / np.linalg.norm(v))
            truth.append(who)
    return np.array(out, dtype=np.float32), np.array(truth)


def three_centers(dim=64):
    rng = np.random.default_rng(42)
    centers = rng.normal(0, 1, (3, dim))
    return [c / np.linalg.norm(c) for c in centers]


def agreement(labels, truth, k):
    from scipy.optimize import linear_sum_assignment
    m = np.zeros((k, k))
    for a, b in zip(labels, truth):
        m[a, b] += 1
    r, c = linear_sum_assignment(-m)
    return m[r, c].sum() / len(truth)


class WindowTests(unittest.TestCase):
    def test_short_region_is_one_window(self):
        wins, sizes = d.speech_windows([(2.0, 2.4)])
        self.assertEqual(wins, [(2.0, 2.4)])
        self.assertEqual(sizes, [1])

    def test_long_region_is_covered_to_its_end_and_stays_inside(self):
        wins, sizes = d.speech_windows([(1.0, 5.3)])
        self.assertEqual(len(wins), sizes[0])
        self.assertAlmostEqual(wins[0][0], 1.0)
        self.assertAlmostEqual(wins[-1][1], 5.3)
        self.assertTrue(all(1.0 - 1e-9 <= a < b <= 5.3 + 1e-9 for a, b in wins))

    def test_sizes_add_up_over_several_regions(self):
        wins, sizes = d.speech_windows([(0, 0.5), (3, 7), (9, 9.9)])
        self.assertEqual(sum(sizes), len(wins))


class ClusteringTests(unittest.TestCase):
    def test_ward_separates_distinct_voices(self):
        data, truth = voices(three_centers(), 40)
        self.assertGreater(agreement(d.ward_labels(data, 3), truth, 3), 0.97)

    def test_estimate_finds_the_right_count(self):
        data, _ = voices(three_centers(), 40)
        self.assertEqual(d.estimate_speaker_count(data, max_speakers=8), 3)

    def test_estimate_ignores_a_glitch_voice(self):
        centers = three_centers()
        data, _ = voices(centers[:2], 60)
        glitch, _ = voices([centers[2]], 1)
        self.assertEqual(d.estimate_speaker_count(np.vstack([data, glitch]), max_speakers=6), 2)

    def test_single_voice_and_tiny_input(self):
        data, _ = voices(three_centers()[:1], 30)
        self.assertEqual(d.estimate_speaker_count(data, 6), 1)
        self.assertEqual(d.estimate_speaker_count(data[:2], 6), 1)
        self.assertEqual(list(d.ward_labels(data[:1], 3)), [0])

    def test_long_audio_is_clustered_on_a_subsample(self):
        data, truth = voices(three_centers(), 120)
        labels = d.ward_labels(data, 3, max_points=100)
        self.assertEqual(len(labels), len(truth))
        self.assertGreater(agreement(labels, truth, 3), 0.95)


class SmoothingTests(unittest.TestCase):
    def test_weak_flicker_is_removed_but_a_strong_turn_is_kept(self):
        scores = np.array([[.9, .1]] * 5 + [[.45, .55]] + [[.9, .1]] * 4 + [[.1, .9]] * 6)
        labels = d.viterbi_labels(scores, [len(scores)], penalty=0.2)
        self.assertEqual(list(labels), [0] * 10 + [1] * 6)

    def test_each_region_is_decided_on_its_own(self):
        scores = np.array([[.9, .1]] * 4 + [[.1, .9]] * 4)
        labels = d.viterbi_labels(scores, [4, 4], penalty=5.0)
        self.assertEqual(list(labels), [0] * 4 + [1] * 4)

    def test_assign_speakers_matches_truth(self):
        data, truth = voices(three_centers(), 30)
        labels, scores = d.assign_speakers(data, 3, [len(data)], penalty=0.0)
        self.assertGreater(agreement(labels, truth, 3), 0.97)
        self.assertEqual(scores.shape, (len(data), 3))


class SegmentTests(unittest.TestCase):
    def build(self, regions, labels):
        wins, sizes = d.speech_windows(regions)
        labels = np.array(labels[:len(wins)] + [labels[-1]] * (len(wins) - len(labels)))
        scores = np.full((len(wins), 2), 0.2)
        scores[np.arange(len(wins)), labels] = 0.8
        return d.build_segments(regions, wins, sizes, labels, scores), wins

    def test_silence_keeps_its_place_on_the_timeline(self):
        segs, _ = self.build([(3.0, 5.0), (8.0, 9.0)], [0])
        self.assertAlmostEqual(segs[0]["start"], 3.0)
        self.assertAlmostEqual(segs[-1]["end"], 9.0)
        self.assertGreaterEqual(segs[-1]["start"], 8.0 - 1e-9)

    def test_same_speaker_is_never_joined_across_silence(self):
        segs, _ = self.build([(0.0, 1.0), (1.5, 2.5)], [0])
        self.assertEqual(len(segs), 2)

    def test_sections_never_overlap_and_stay_ordered(self):
        regions = [(0.0, 4.0), (4.2, 9.0)]
        wins, _ = d.speech_windows(regions)
        segs, _ = self.build(regions, [0] * 8 + [1] * 30)
        for a, b in zip(segs, segs[1:]):
            self.assertLessEqual(a["end"], b["start"] + 1e-9)
        self.assertTrue(all(s["end"] > s["start"] for s in segs))

    def test_a_turn_inside_one_region_becomes_two_sections(self):
        regions = [(0.0, 6.0)]
        wins, _ = d.speech_windows(regions)
        half = len(wins) // 2
        segs, _ = self.build(regions, [0] * half + [1] * (len(wins) - half))
        self.assertEqual([s["speaker"] for s in segs], [0, 1])
        self.assertAlmostEqual(segs[0]["end"], segs[1]["start"])


class OutputTests(unittest.TestCase):
    def test_character_one_is_the_one_who_talks_most(self):
        segs = [{"start": 0, "end": 1, "speaker": 2}, {"start": 1, "end": 5, "speaker": 0},
                {"start": 5, "end": 7, "speaker": 1}, {"start": 7, "end": 8, "speaker": 2}]
        segs, seconds = d.order_by_speaking_time(segs)
        self.assertEqual(seconds, [4, 2, 2])
        self.assertEqual(segs[1]["speaker"], 0)

    def test_palette_is_distinct_and_stable(self):
        colors = d.palette(12)
        self.assertEqual(len(set(colors)), 12)
        self.assertEqual(colors, d.palette(12)[:12])
        self.assertEqual(d.palette(3), colors[:3])
        self.assertTrue(all(0 <= c <= 0xffffff for c in colors))

    def test_flagging_marks_the_least_sure_sections_only(self):
        segs = [{"margin": m / 100} for m in range(100)]
        d.flag_uncertain(segs, fraction=0.1, limit=40)
        flagged = [s["margin"] for s in segs if s["uncertain"]]
        self.assertEqual(len(flagged), 10)
        self.assertEqual(max(flagged), 0.09)

    def test_flagging_always_flags_at_least_one_and_respects_the_limit(self):
        one = [{"margin": 0.5}, {"margin": 0.4}]
        d.flag_uncertain(one, fraction=0.01)
        self.assertEqual(sum(s["uncertain"] for s in one), 1)
        many = [{"margin": i / 1000} for i in range(1000)]
        d.flag_uncertain(many, fraction=0.5, limit=40)
        self.assertEqual(sum(s["uncertain"] for s in many), 40)
        self.assertEqual(d.flag_uncertain([]), [])

    def test_bad_embedding_is_rejected(self):
        with self.assertRaises(ValueError):
            d.normalize(np.zeros(8))
        with self.assertRaises(ValueError):
            d.normalize([float("nan")] * 8)


if __name__ == "__main__":
    unittest.main()
