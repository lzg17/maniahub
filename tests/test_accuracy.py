import unittest

from accuracy import classic_accuracy, percent_text
from maniahub import accuracy_cell


class AccuracyTests(unittest.TestCase):
    def test_source_decimals_are_displayed_without_rounding(self):
        self.assertEqual(percent_text("0.879956"), "87.9956%")
        self.assertEqual(percent_text("0.671774"), "67.1774%")
        self.assertEqual(percent_text("91.234567891234567891", fraction=False),
                         "91.234567891234567891%")

    def test_legacy_classic_score_uses_equal_max_and_300_weights(self):
        hits = {"perfect": 1224, "great": 503, "good": 217, "ok": 103, "meh": 52, "miss": 64}
        classic = classic_accuracy(hits, [{"acronym": "CL"}])
        self.assertEqual(classic, (574400, 648900))
        self.assertIn(">88.5190322083526%</td>", accuracy_cell({
            "classic_accuracy": classic, "accuracy": .879956,
        }))
        self.assertIsNone(classic_accuracy(hits, [{"acronym": "CL"}, {"acronym": "SV2"}]))
