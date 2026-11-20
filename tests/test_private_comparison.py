import json
import sqlite3
import unittest
from unittest.mock import patch

from maniahub import comparison_handle, private_comparison


class PrivateComparisonTests(unittest.TestCase):
    def test_profile_links_accept_only_the_expected_provider_and_path(self):
        self.assertEqual(comparison_handle("osu", "https://osu.ppy.sh/users/2528257/mania"), "2528257")
        self.assertEqual(comparison_handle("quaver", "https://quavergame.com/user/5137"), "5137")
        self.assertEqual(comparison_handle("etterna", "https://etternaonline.com/users/sample"), "sample")
        for value in ("https://elsewhere.example/users/1", "https://osu.ppy.sh@elsewhere.example/users/1",
                      "https://osu.ppy.sh/users/%2fprivate", ".."):
            with self.subTest(value=value), self.assertRaises(ValueError):
                comparison_handle("osu", value)

    @patch("maniahub.project_osu_scores")
    @patch("maniahub.fetch_osu")
    def test_each_comparison_uses_an_independent_in_memory_database(self, fetch, project):
        fetch.return_value = ({"username": "Sample", "statistics": {
            "variants": [{"variant": "4k", "pp": 751, "global_rank": 300}]
        }}, [])
        first = private_comparison({"osu": "2528257"})
        self.assertEqual(first["modes"][4]["official"]["osu"], (751, 300))
        self.assertEqual(first["errors"], {})
        fetch.side_effect = ValueError("Provider unavailable")
        second = private_comparison({"osu": "2528257"})
        self.assertEqual(second["modes"][4]["official"], {})
        self.assertIn("osu", second["errors"])
        with self.assertRaises(sqlite3.ProgrammingError) as closed:
            project.call_args.args[0].execute("SELECT 1")
        self.assertIn("closed database", str(closed.exception))

    @patch("maniahub.import_quaver")
    @patch("maniahub.request")
    def test_quaver_username_matches_exact_provider_result(self, request, importer):
        request.return_value = json.dumps({"users": [
            {"id": 42, "username": "SampleOther"}, {"id": 5137, "username": "Sample"}
        ]}).encode()

        def check_link(args):
            row = args.connection.execute("SELECT handle FROM profile_links WHERE provider = 'quaver'").fetchone()
            self.assertEqual(row["handle"], "5137")

        importer.side_effect = check_link
        result = private_comparison({"quaver": "sample"})
        self.assertEqual(result["errors"], {})
        importer.assert_called_once()
