import unittest

from timing_estimates import replay_judgements, target_histograms, wife_points


class TimingEstimateTests(unittest.TestCase):
    def test_judgement_bins_return_distinct_plausible_target_counts(self):
        evidence = {"taps": [0, 100, 0, 0, 0, 0], "holds": [0, 0, 0],
                    "wife": wife_points(41, 1) / 2, "scale": 1, "mines": 0}
        mixes = target_histograms(evidence, 100, 0)
        for low, high in mixes.values():
            self.assertEqual(sum(low), 100)
            self.assertEqual(sum(high), 100)
            self.assertNotEqual(low, high)

    def test_replay_timing_collapses_the_tap_range_and_preserves_misses(self):
        evidence = {"taps": [1, 1, 0, 0, 0, 1], "holds": [0, 0, 0],
                    "wife": (wife_points(10, 1) + wife_points(40, 1) - 5.5) / 6,
                    "scale": 1, "mines": 0}
        replay = b"0 0.010 0\n48 -0.040 1\n96 1.000000 2\n"
        exact = replay_judgements(replay, evidence, 4)
        expected = [[1, 1, 0, 0, 0, 1]]
        self.assertEqual(target_histograms(evidence, 3, 0, exact),
                         {"pp": expected, "quaver": expected})
        with self.assertRaisesRegex(ValueError, "does not match"):
            replay_judgements(b"0 0.010 0\n", evidence, 4)

    def test_counts_must_match_chart(self):
        evidence = {"taps": [1, 0, 0, 0, 0, 0], "holds": [0, 0, 0],
                    "wife": 1, "scale": 1, "mines": 0}
        with self.assertRaisesRegex(ValueError, "do not match"):
            target_histograms(evidence, 2, 0)
