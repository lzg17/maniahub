import unittest

from comparisons import mania_notes, mina_rows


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
