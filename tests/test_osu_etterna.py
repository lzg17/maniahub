import unittest

from osu_etterna import SustainedVibro, adjust_vibro, estimate_goal, timing_windows


class OsuEtternaTests(unittest.TestCase):
    def test_uses_od_and_distinguishes_max_from_300(self):
        lower_od = b"[Difficulty]\nOverallDifficulty:5\n"
        higher_od = b"[Difficulty]\nOverallDifficulty:10\n"
        stats = {"perfect": 70, "great": 25, "good": 5}
        cleaner = {"perfect": 90, "great": 5, "good": 5}
        self.assertEqual(timing_windows(higher_od, True), (16, 34, 67, 97, 121))
        self.assertGreater(estimate_goal(higher_od, stats, ["CL"]),
                           estimate_goal(lower_od, stats, ["CL"]))
        self.assertGreater(estimate_goal(higher_od, cleaner, ["CL"]),
                           estimate_goal(higher_od, stats, ["CL"]))

    def test_thins_local_vibro_and_excludes_sustained_vibro(self):
        burst = [(index * 50, 0, None) for index in range(12)]
        hold = (1000, 0, 1300)
        chart = [*burst, hold, (5000, 1, None)]
        self.assertEqual(adjust_vibro(chart, 1), [*burst[::2], hold, chart[-1]])
        self.assertEqual(adjust_vibro(chart, 0.5), chart)
        with self.assertRaises(SustainedVibro):
            adjust_vibro(burst, 1)
