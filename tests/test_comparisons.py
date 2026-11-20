import unittest
from contextlib import closing
from decimal import Decimal
from hashlib import sha256
from unittest.mock import patch

from comparisons import mania_notes, mina_rows, osu_chart_from_notes, quaver_score_rate, recalculate_score, score_rate
from maniahub import ROOT, connect


HEADER = b"""osu file format v14
[General]
Mode: 3
[Difficulty]
CircleSize: 4
[HitObjects]
"""


class ConversionTests(unittest.TestCase):
    def test_preserves_hold_end_and_combines_chord_at_native_time(self):
        notes = mania_notes(HEADER + b"""448,192,800,1,0
320,192,400,128,0,775:0:0:0:0:
64,192,400,5,0
""")
        self.assertEqual(notes, [(400, 0, None), (400, 2, 775), (800, 3, None)])
        self.assertEqual(mina_rows(notes), [(0b0101, 0.4), (0b1000, 0.8)])

    def test_rejects_invalid_hold_and_non_mania_chart(self):
        with self.assertRaisesRegex(ValueError, "hold duration"):
            mania_notes(HEADER + b"192,192,400,128,0,400:0:0:0:0:")
        with self.assertRaisesRegex(ValueError, "native 4K"):
            mania_notes(HEADER.replace(b"Mode: 3", b"Mode: 0") + b"64,192,400,1,0")

    def test_round_trips_every_seven_key_lane_and_hold(self):
        notes = [(400, lane, 650 if lane == 3 else None) for lane in range(7)]
        self.assertEqual(mania_notes(osu_chart_from_notes(notes, 7), 7), notes)
        self.assertEqual(mina_rows(notes), [(0b1111111, 0.4)])

    def test_score_rate_uses_provider_settings_and_skips_chart_changing_mods(self):
        self.assertEqual(score_rate([{"acronym": "CL"}, {"acronym": "DT"}]), 1.5)
        self.assertEqual(score_rate([{"acronym": "DT", "settings": {"speed_change": 1.2}}]), 1.2)
        self.assertEqual(score_rate([{"acronym": "HT"}]), 0.75)
        self.assertIsNone(score_rate([{"acronym": "RD"}]))
        self.assertEqual(quaver_score_rate(1 << 33), 1.05)
        self.assertEqual(quaver_score_rate((1 << 26) | 1), 0.75)
        self.assertIsNone(quaver_score_rate(1 << 22))

    @patch("comparisons.quaver_rating")
    def test_recalculation_uses_each_scores_unrounded_accuracy_on_the_same_chart(self, rating):
        content = HEADER + b"64,192,400,1,0"
        chart = {"content": content, "sha256": sha256(content).hexdigest()}
        rating.side_effect = lambda *args, accuracy: float(accuracy) * 25
        accuracies = [Decimal("0.885190322083526"), Decimal("0.933174")]
        with closing(connect(":memory:")) as db:
            db.executescript((ROOT / "schema.sql").read_text())
            with db:
                db.execute("INSERT INTO profiles VALUES ('sample', 1, 'sample', NULL, NULL, '')")
            results = [
                recalculate_score(db, chart, 4, 1.0, "osu", "sample", score_id, "quaver", accuracy,
                                  load_notes=lambda: mania_notes(content))
                for score_id, accuracy in enumerate(accuracies, 1)
            ]
        self.assertEqual([call.kwargs["accuracy"] for call in rating.call_args_list], accuracies)
        self.assertLess(results[0], results[1])
