import unittest

from accuracy import classic_accuracy, percent_text
from maniahub import accuracy_cell


class AccuracyTests(unittest.TestCase):
    def test_source_decimals_are_preserved(self):
        self.assertEqual(percent_text("0.879956"), "87.9956%")
        self.assertEqual(percent_text("0.671774"), "67.1774%")
        self.assertEqual(percent_text("91.234567891234567891", fraction=False),
                         "91.234567891234567891%")

    def test_legacy_classic_score_uses_equal_max_and_300_weights(self):
        hits = {"perfect": 1224, "great": 503, "good": 217, "ok": 103, "meh": 52, "miss": 64}
        classic = classic_accuracy(hits, [{"acronym": "CL"}])
        self.assertEqual(classic, (574400, 648900))
        self.assertIn(">88.52%</td>", accuracy_cell({
            "classic_accuracy": classic, "accuracy": .879956,
        }))
        self.assertIsNone(classic_accuracy(hits, [{"acronym": "CL"}, {"acronym": "SV2"}]))

    def test_score_table_rounds_recorded_accuracy_to_two_decimals(self):
        self.assertEqual(accuracy_cell({"accuracy_text": "93.83172256964184%", "accuracy": None}),
                         "<td>93.83%</td>")
        self.assertEqual(accuracy_cell({"accuracy": .879956}), "<td>88.00%</td>")
        self.assertEqual(accuracy_cell({"accuracy": None}), "<td>—</td>")
