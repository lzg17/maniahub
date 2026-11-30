from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from etterna_preview import preview_pp
from test_etterna_charts import KEY, SIMFILE


class EtternaPreviewTests(unittest.TestCase):
    def test_matches_original_chart_and_returns_only_eligible_estimates(self):
        evidence = {"taps": [2, 1, 0, 0, 0, 0], "holds": [1, 0, 0],
                    "wife": .95, "scale": 1, "mines": 0}
        base = {"chart": KEY, "rate": 1, "evidence": evidence}
        payload = {"keys": 4, "charts": [SIMFILE.decode()], "scores": [
            base, {**base, "rate": 1.1}, {**base, "evidence": None},
            {**base, "chart": "X" + "f" * 40},
        ]}
        with TemporaryDirectory() as folder, patch("etterna_local.osu_rating", side_effect=(12.0, 15.0)) as rate:
            directory = Path(folder)
            result = preview_pp(payload, directory / "absent.db", directory)
        self.assertEqual(result["estimates"], [
            {"range": [12.0, 15.0]}, {"status": "unsupported_rate"},
            {"status": "missing_judgements"}, {"status": "missing_chart"},
        ])
        self.assertEqual([sum(call.args[3]) for call in rate.call_args_list], [4, 4])
