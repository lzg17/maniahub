import unittest

from maniahub import render_profile, sort_plays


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

    def test_mode_selection_survives_rendering_play_rows(self):
        profile = {"username": "Test", "osu_id": 7, "synced_at": "2026-11-20T00:00:00+00:00"}
        play = {
            "game": "quaver", "title": "Example", "difficulty": "7K", "url": None,
            "accuracy": None, "key_count": 7, "mods": "", "ratings": {}, "projected": {},
        }
        page = render_profile(profile, {}, [play], {"quaver"}, "pp", {}, 7, None)
        self.assertIn('<option value="7" selected>7K</option>', page)
        self.assertIn('name="keys" value="7"', page)
