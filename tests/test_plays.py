import unittest

from maniahub import sort_plays


class PlaySortingTests(unittest.TestCase):
    def test_sorts_by_the_selected_metric_and_places_missing_values_last(self):
        osu = {"ratings": {"pp": 335, "quaver": 32.85, "etterna": 24.78}}
        quaver = {"ratings": {"quaver": 33.60}}
        etterna = {"ratings": {"etterna": 25.10}}
        plays = [osu, quaver, etterna]

        self.assertEqual(sort_plays(plays, "pp"), [osu, quaver, etterna])
        self.assertEqual(sort_plays(plays, "quaver"), [quaver, osu, etterna])
        self.assertEqual(sort_plays(plays, "etterna"), [etterna, osu, quaver])

    def test_zero_is_a_rating(self):
        unrated = {"ratings": {}}
        zero = {"ratings": {"pp": 0}}
        self.assertEqual(sort_plays([unrated, zero], "pp"), [zero, unrated])
