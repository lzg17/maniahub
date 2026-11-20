from contextlib import closing
from hashlib import sha1
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest

from comparisons import mania_notes
from etterna_charts import index_songs, index_uploaded_batch, simfile_charts
from etterna_local import resolve_local_charts
from maniahub import ROOT, connect


SIMFILE = b"""#BPMS:0=120,2=180;
#NOTES:dance-single::Challenge:8::
1000
020M
0001
0300
;
"""
KEY = "X" + sha1(b"100012002041200001180", usedforsecurity=False).hexdigest()


class EtternaChartTests(unittest.TestCase):
    def test_indexes_exact_chart_key_and_preserves_bpm_changes_and_holds(self):
        (keys, key, chart), = simfile_charts(SIMFILE)
        self.assertEqual((keys, key), (4, KEY))
        self.assertEqual(mania_notes(chart, 4),
                         [(1000, 0, None), (1500, 1, 2333), (2000, 3, None)])

    def test_binds_an_imported_play_from_a_native_song_folder(self):
        with TemporaryDirectory() as directory, closing(connect(":memory:")) as db:
            songs = Path(directory)
            (songs / "fixture.sm").write_bytes(SIMFILE)
            db.executescript((ROOT / "schema.sql").read_text())
            with db:
                db.execute("INSERT INTO profiles VALUES ('test', 1, 'Test', NULL, NULL, '2026-11-20')")
                db.execute("""
                    INSERT INTO etterna_scores VALUES
                    ('test', 4, 'score', ?, 'Example', 'Challenge', .96, 1, 25, NULL, NULL)
                """, (KEY,))
            self.assertEqual(index_songs(db, songs, slug="test"), 1)
            resolve_local_charts(db, "test", 4, songs)
            attached = db.execute("SELECT chart_sha256 FROM etterna_scores").fetchone()[0]
            self.assertIsNotNone(attached)
            self.assertEqual(db.execute("SELECT sha256 FROM etterna_chart_files").fetchone()[0], attached)

    def test_distinct_timing_with_same_chart_key_is_ambiguous(self):
        with TemporaryDirectory() as directory, closing(connect(":memory:")) as db:
            songs = Path(directory)
            (songs / "first.sm").write_bytes(SIMFILE)
            (songs / "different.sm").write_bytes(b"#STOPS:1=1.0;\n" + SIMFILE)
            db.executescript((ROOT / "schema.sql").read_text())
            self.assertEqual(index_songs(db, songs), 1)
            self.assertIsNone(db.execute("SELECT chart_sha256 FROM etterna_chart_catalog").fetchone()[0])

    def test_folder_batch_only_retains_matches_for_the_uploading_profile(self):
        with closing(connect(":memory:")) as db:
            db.executescript((ROOT / "schema.sql").read_text())
            with db:
                for player, ident in (("first", 1), ("second", 2)):
                    db.execute("INSERT INTO profiles VALUES (?, ?, ?, NULL, NULL, '2026-11-20')",
                               (player, ident, player))
                    db.execute("""
                        INSERT INTO etterna_scores VALUES
                        (?, 4, 'score', ?, 'Example', 'Challenge', .96, 1, 25, NULL, NULL)
                    """, (player, KEY))
            unrelated = SIMFILE.replace(b"1000", b"0001")
            batch = b"".join(pack(">I", len(chart)) + chart for chart in (unrelated, SIMFILE))
            self.assertEqual(index_uploaded_batch(db, "first", batch), 1)
            resolve_local_charts(db, "first", 4, ROOT / "data/etterna-charts")
            resolve_local_charts(db, "second", 4, ROOT / "data/etterna-charts")
            first, second = db.execute("SELECT chart_sha256 FROM etterna_scores ORDER BY profile_slug").fetchall()
            self.assertIsNotNone(first[0])
            self.assertIsNone(second[0])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM etterna_chart_files").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM etterna_chart_catalog").fetchone()[0], 0)

    def test_folder_batch_rejects_a_truncated_file(self):
        with closing(connect(":memory:")) as db:
            db.executescript((ROOT / "schema.sql").read_text())
            with db:
                db.execute("INSERT INTO profiles VALUES ('test', 1, 'Test', NULL, NULL, '2026-11-20')")
                db.execute("""
                    INSERT INTO etterna_scores VALUES
                    ('test', 4, 'score', ?, 'Example', 'Challenge', .96, 1, 25, NULL, NULL)
                """, (KEY,))
            with self.assertRaisesRegex(ValueError, "Invalid chart upload size"):
                index_uploaded_batch(db, "test", pack(">I", len(SIMFILE)) + SIMFILE[:-1])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM etterna_chart_files").fetchone()[0], 0)
