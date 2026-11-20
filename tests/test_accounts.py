import gzip
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from account_projections import account_estimates, rank_bounds, weighted_total
from etterna_local import local_plays, read_profile


CHART_KEY = "X" + "1" * 40
PROFILE = f"""<Stats><PlayerScores><Chart Key="{CHART_KEY}" Song="Example" Steps="Challenge">
    <ScoresAt Rate="1.200">
      <Score Key="valid"><EtternaValid>1</EtternaValid><Grade>Tier03</Grade>
        <WifeScore>0.958</WifeScore><SSRCalcVersion>527</SSRCalcVersion>
        <NoChordCohesion>1</NoChordCohesion>
        <SkillsetSSRs><Overall>25</Overall><Stream>24</Stream><Jumpstream>23</Jumpstream>
          <Handstream>22</Handstream><Stamina>21</Stamina><JackSpeed>20</JackSpeed>
          <Chordjack>20</Chordjack><Technical>24</Technical></SkillsetSSRs>
      </Score>
      <Score Key="failed"><EtternaValid>1</EtternaValid><Grade>Failed</Grade>
        <SkillsetSSRs><Overall>99</Overall></SkillsetSSRs>
      </Score>
    </ScoresAt>
  </Chart></PlayerScores></Stats>"""


class AccountTests(unittest.TestCase):
    def test_local_profile_reads_gzip_and_keeps_valid_wife_score_and_skillsets(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "Etterna.xml.gz"
            path.write_bytes(gzip.compress(PROFILE.encode()))
            play, = local_plays(read_profile(path))
        self.assertEqual(play[:7], (CHART_KEY, "Example", "Challenge", 1.2, "valid", .958, 25))
        self.assertEqual(play[7]["jackspeed"], 20)

    def test_local_profile_rejects_entity_declarations(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "Etterna.xml"
            path.write_text('<!DOCTYPE Stats [<!ENTITY example "test">]><Stats/>')
            with self.assertRaisesRegex(ValueError, "entity declarations"):
                read_profile(path)

    def test_merged_estimate_keeps_only_best_rating_for_a_matching_layout(self):
        plays = [
            {"game": "osu", "chart_identity": "same", "ratings": {"pp": 100}, "skillsets": None},
            {"game": "quaver", "chart_identity": "same", "ratings": {"pp": 120}, "skillsets": None},
            {"game": "etterna", "chart_identity": "new", "ratings": {"pp": 90}, "skillsets": None},
        ]
        rating, count, _ = account_estimates(plays, {"osu": (200, 25)})["osu"]
        self.assertEqual(rating, 200 + weighted_total([120, 90]) - 100)
        self.assertEqual(count, 2)

    def test_rank_reports_a_range_when_public_samples_do_not_reach_the_score(self):
        self.assertEqual(rank_bounds(5000, [(10000, 8500), (42229, 4852)]), (10001, 42229))

    def test_account_totals_exclude_hypothetical_chart_scenarios(self):
        plays = [
            {"game": "osu", "chart_identity": "native", "ratings": {"pp": 100}, "skillsets": None},
            {"game": "quaver", "chart_identity": "scenario", "ratings": {"pp": 900},
             "projected": {"pp": 900}, "skillsets": None},
            {"game": "etterna", "chart_identity": "estimated", "ratings": {"pp": 80},
             "projected": {"pp": 80}, "estimate_details": {"pp": "judgements"}, "skillsets": None},
        ]
        rating, count, _ = account_estimates(plays, {"osu": (200, 25)})["osu"]
        self.assertEqual((rating, count), (276, 2))
