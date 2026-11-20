"""Import selected score fields from a local Etterna profile."""

from datetime import datetime, timezone
import gzip
from hashlib import sha256
import json
import math
import re
import subprocess
import sys
from xml.etree import ElementTree

from comparisons import mania_notes, project_chart


MAX_PROFILE_SIZE = 64 * 1024 * 1024
MAX_CHART_SIZE = 4 * 1024 * 1024
CHART_KEY = re.compile(r"X[0-9a-fA-F]{40}")
SKILLSETS = {
    "stream": "Stream", "jumpstream": "Jumpstream", "handstream": "Handstream",
    "stamina": "Stamina", "jackspeed": "JackSpeed", "chordjack": "Chordjack",
    "technical": "Technical",
}


def number(value, minimum=0, maximum=100):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) and minimum <= parsed <= maximum else None


def read_profile(path):
    with path.open("rb") as raw:
        return read_profile_stream(raw)


def read_profile_stream(raw):
    compressed = raw.read(2) == b"\x1f\x8b"
    raw.seek(0)
    if compressed:
        with gzip.GzipFile(fileobj=raw) as archive:
            content = archive.read(MAX_PROFILE_SIZE + 1)
    else:
        content = raw.read(MAX_PROFILE_SIZE + 1)
    if len(content) > MAX_PROFILE_SIZE:
        raise ValueError("The Etterna profile exceeded the size limit.")
    xml = content.decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", xml, re.IGNORECASE):
        raise ValueError("Etterna profile data cannot contain XML entity declarations.")
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError as error:
        raise ValueError("Could not read Etterna profile XML.") from error
    if root.tag != "Stats" or root.find("PlayerScores") is None:
        raise ValueError("Expected an Etterna.xml profile containing PlayerScores.")
    return root


def local_plays(root):
    for chart in root.findall("./PlayerScores/Chart"):
        chart_key = chart.get("Key", "")
        if not CHART_KEY.fullmatch(chart_key):
            continue
        for group in chart.findall("ScoresAt"):
            rate = number(group.get("Rate"), 0.01, 100)
            if rate is None:
                continue
            best = {}
            for score in group.findall("Score"):
                score_key = score.get("Key")
                ssr = number(score.findtext("SkillsetSSRs/Overall"))
                valid = score.findtext("EtternaValid", "").lower() in ("1", "true")
                if not score_key or not ssr or not valid or score.findtext("Grade") == "Failed":
                    continue
                accuracy = number(score.findtext("WifeScore"), maximum=1)
                values = {key: number(score.findtext(f"SkillsetSSRs/{node}"))
                          for key, node in SKILLSETS.items()}
                current = score.findtext("SSRCalcVersion") == "527"
                nocc = score.findtext("NoChordCohesion", "").lower() in ("1", "true")
                eligible = current and nocc and all(value is not None for value in values.values())
                candidate = (ssr, score_key, accuracy, values if eligible else None)
                if "any" not in best or candidate[:2] > best["any"][:2]:
                    best["any"] = candidate
                if eligible and ("eligible" not in best or candidate[:2] > best["eligible"][:2]):
                    best["eligible"] = candidate
            if best:
                ssr, score_key, accuracy, values = best.get("eligible", best["any"])
                yield chart_key, chart.get("Song"), chart.get("Steps"), rate, score_key, accuracy, ssr, values


def import_local_profile(db, slug, keys, profile, charts_dir=None):
    if not db.execute("SELECT 1 FROM profiles WHERE slug = ?", (slug,)).fetchone():
        raise ValueError("Import the hub profile before adding local Etterna scores.")
    rows = []
    charts = {}
    paired = dict(db.execute("""
        SELECT DISTINCT chart_key, chart_sha256 FROM etterna_scores
        WHERE profile_slug = ? AND key_count = ? AND chart_sha256 IS NOT NULL
    """, (slug, keys)))
    for chart_key, song, difficulty, rate, key, accuracy, ssr, skillsets in local_plays(profile):
        if charts_dir and chart_key not in charts:
            path = charts_dir / f"{chart_key}.osu"
            charts[chart_key] = None
            if path.is_file():
                with path.open("rb") as chart:
                    content = chart.read(MAX_CHART_SIZE + 1)
                charts[chart_key] = checked_chart(content, keys)
        chart = charts.get(chart_key)
        rows.append((slug, keys, key, chart_key, song, difficulty, accuracy, rate, ssr,
                     json.dumps(skillsets) if skillsets else None,
                     chart["sha256"] if chart else paired.get(chart_key)))

    if not rows:
        raise ValueError("This Etterna save contains no valid rated plays.")
    rating = number(profile.findtext("GeneralData/PlayerRating")) if keys == 4 else None
    with db:
        db.executemany("INSERT OR IGNORE INTO etterna_chart_files VALUES (?, ?)",
                       ((chart["sha256"], chart["content"]) for chart in charts.values() if chart))
        db.execute("DELETE FROM etterna_scores WHERE profile_slug = ? AND key_count = ?", (slug, keys))
        db.executemany("INSERT INTO etterna_scores VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        db.execute("INSERT OR REPLACE INTO etterna_local_stats VALUES (?, ?, ?, ?)",
                   (slug, keys, rating, len(rows)))
    projected, _ = recalculate_local_charts(db, slug, keys)
    return len(rows), projected


def checked_chart(content, keys):
    if len(content) > MAX_CHART_SIZE:
        raise ValueError("The chart exceeded the 4 MB size limit.")
    if not content.decode("utf-8-sig").startswith("osu file format v"):
        raise ValueError("Choose a native mania .osu chart.")
    mania_notes(content, keys)
    return {"content": content, "sha256": sha256(content).hexdigest()}


def resolve_local_charts(db, slug, keys, library):
    """Associate missing Etterna chart keys with the site's managed chart library."""
    with db:
        db.execute("""
            UPDATE etterna_scores AS s SET chart_sha256 = c.chart_sha256
            FROM etterna_chart_catalog c
            WHERE s.profile_slug = ? AND s.key_count = ? AND s.key_count = c.key_count
                AND lower(s.chart_key) = c.chart_key AND c.chart_sha256 IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM etterna_chart_files f WHERE f.sha256 = s.chart_sha256)
        """, (slug, keys))
        db.execute("""
            UPDATE etterna_scores AS s SET chart_sha256 = c.chart_sha256
            FROM etterna_uploaded_charts c
            WHERE s.profile_slug = ? AND s.key_count = ? AND c.profile_slug = s.profile_slug
                AND s.key_count = c.key_count AND lower(s.chart_key) = c.chart_key
                AND c.chart_sha256 IS NOT NULL
                AND NOT EXISTS (SELECT 1 FROM etterna_chart_files f WHERE f.sha256 = s.chart_sha256)
        """, (slug, keys))
    pending = db.execute("""
        SELECT DISTINCT s.chart_key FROM etterna_scores s
        LEFT JOIN etterna_chart_files c ON s.chart_sha256 = c.sha256
        WHERE s.profile_slug = ? AND s.key_count = ? AND c.sha256 IS NULL
    """, (slug, keys)).fetchall()
    for (chart_key,) in pending:
        if not CHART_KEY.fullmatch(chart_key):
            continue
        path = library / f"{chart_key}.osu"
        if not path.is_file():
            continue
        try:
            with path.open("rb") as source:
                chart = checked_chart(source.read(MAX_CHART_SIZE + 1), keys)
        except (OSError, ValueError):
            print(f"Etterna chart {chart_key}: library file could not be read.", file=sys.stderr)
            continue
        save_pairing(db, slug, keys, chart_key, chart)


def save_pairing(db, slug, keys, chart_key, chart):
    with db:
        db.execute("INSERT OR IGNORE INTO etterna_chart_files VALUES (?, ?)",
                   (chart["sha256"], chart["content"]))
        db.execute("""
            UPDATE etterna_scores SET chart_sha256 = ?
            WHERE profile_slug = ? AND key_count = ? AND chart_key = ?
        """, (chart["sha256"], slug, keys, chart_key))


def recalculate_local_charts(db, slug, keys):
    scenarios = db.execute("""
        SELECT DISTINCT s.chart_key, s.rate, c.sha256
        FROM etterna_scores s JOIN etterna_chart_files c ON c.sha256 = s.chart_sha256
        WHERE s.profile_slug = ? AND s.key_count = ?
    """, (slug, keys)).fetchall()
    projected = 0
    for chart_key, rate, digest in scenarios:
        if not 0.5 <= rate <= 2:
            continue
        chart = db.execute("SELECT * FROM etterna_chart_files WHERE sha256 = ?", (digest,)).fetchone()
        for target in ("pp", "quaver"):
            try:
                project_chart(db, chart, keys, rate, target, source="etterna")
            except (ImportError, OSError, ValueError, subprocess.SubprocessError):
                print(f"Etterna chart {chart_key}: {target} projection unavailable.", file=sys.stderr)
            else:
                projected += 1
    return projected, 2 * len(scenarios)
