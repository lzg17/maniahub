import json
import unittest
from unittest.mock import patch

from maniahub import fetch_osu, osu_play_key_count, quaver_best_scores, render_profile, sort_plays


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

    def test_local_etterna_import_enables_a_profile_action_without_a_chart_picker(self):
        profile = {"username": "Test", "slug": "test", "osu_id": 7}
        stats = {"etterna": {"rating": 20, "global_rank": None, "play_count": 1,
                            "local": True, "local_imported": True}}
        page = render_profile(profile, {}, [], {"etterna"}, "pp", stats, 4, None,
                              upload_token="local-test-token")
        self.assertIn('data-action-path="/u/test/recalculate?keys=4"', page)
        self.assertIn("Recalculate profile", page)
        self.assertIn(">Etterna</h2>", page)
        self.assertNotIn('type="file"', page)
        public = render_profile(profile, {}, [], {"etterna"}, "pp", stats, 4, None)
        self.assertNotIn("Recalculate profile", public)

    def test_etterna_projection_displays_the_value_used_for_sorting(self):
        profile = {"username": "Test", "slug": "test", "osu_id": 7}
        play = {
            "game": "etterna", "title": "Example", "difficulty": "Challenge", "url": None,
            "accuracy": .9, "key_count": 4, "mods": "1.00×", "chart_sha256": "test",
            "ratings": {"pp": 145, "quaver": 20, "etterna": 15},
            "projected": {"pp": True, "quaver": True},
            "estimate_details": {
                "pp": {"estimate_low": 120, "estimate_high": 170, "basis": "judgements"},
                "quaver": {"estimate_low": 20, "estimate_high": 20, "basis": "replay"},
            },
        }
        page = render_profile(profile, {}, [play], {"etterna"}, "pp", {}, 4, None)
        self.assertIn('title="Estimated from Etterna judgements and Wife accuracy">145.00</td>', page)
        self.assertIn('title="Replay tap timing with estimated hold outcomes">20.00</td>', page)
        self.assertNotIn("120.00–170.00", page)


class ScoreImportTests(unittest.TestCase):
    def test_converted_osu_play_uses_the_played_key_mod(self):
        score = {"mods": [{"acronym": "4K"}, {"acronym": "CL"}]}
        self.assertEqual(osu_play_key_count(score, {"mode": "mania", "convert": True, "cs": 7}), 4)

    @patch("maniahub.request")
    @patch("maniahub.osu_token", return_value="test")
    def test_osu_import_consumes_all_best_score_pages(self, _token, request):
        request.side_effect = [
            json.dumps({"id": 7, "username": "Test"}),
            json.dumps([{"id": score} for score in range(100)]),
            '[{"id":100},{"id":101}]',
        ]
        _, rows = fetch_osu(7, None)
        self.assertEqual(len(rows), 102)
        self.assertIn("offset=100", request.call_args.args[0])

    @patch("maniahub.request")
    def test_quaver_import_consumes_each_fifty_score_page(self, request):
        request.side_effect = [
            json.dumps({"scores": [{"id": score} for score in range(50)]}),
            '{"scores":[{"id":50}]}',
        ]
        self.assertEqual(len(list(quaver_best_scores(7, 1))), 51)
        self.assertIn("page=1", request.call_args.args[0])
