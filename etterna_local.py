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


def import_local_profile(db, args):
    if not db.execute("SELECT 1 FROM profiles WHERE slug = ?", (args.slug,)).fetchone():
        raise ValueError("Import the hub profile before adding local Etterna scores.")
    profile = read_profile(args.local_profile)
    rows = []
    charts = {}
    for chart_key, song, difficulty, rate, key, accuracy, ssr, skillsets in local_plays(profile):
        if args.charts_dir and chart_key not in charts:
            path = args.charts_dir / f"{chart_key}.osu"
            charts[chart_key] = None
            if path.is_file():
                with path.open("rb") as chart:
                    content = chart.read(4 * 1024 * 1024 + 1)
                if len(content) > 4 * 1024 * 1024:
                    raise ValueError(f"Paired chart {chart_key} exceeded the size limit.")
                mania_notes(content, args.keys)
                charts[chart_key] = {"content": content, "sha256": sha256(content).hexdigest()}
        chart = charts.get(chart_key)
        rows.append((args.slug, args.keys, key, chart_key, song, difficulty, accuracy, rate, ssr,
                     json.dumps(skillsets) if skillsets else None, chart["sha256"] if chart else None))

    rating = number(profile.findtext("GeneralData/PlayerRating")) if args.keys == 4 else None
    with db:
        db.execute("DELETE FROM etterna_scores WHERE profile_slug = ? AND key_count = ?", (args.slug, args.keys))
        db.executemany("INSERT INTO etterna_scores VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
        db.execute("INSERT OR REPLACE INTO etterna_local_stats VALUES (?, ?, ?, ?)",
                   (args.slug, args.keys, rating, len(rows)))
    scenarios = {(row[3], row[7]) for row in rows if row[10] is not None and 0.5 <= row[7] <= 2}
    projected = 0
    for chart_key, rate in sorted(scenarios):
        for target in ("pp", "quaver"):
            try:
                project_chart(db, charts[chart_key], args.keys, rate, target, source="etterna")
            except (ImportError, OSError, ValueError, subprocess.SubprocessError):
                print(f"Etterna chart {chart_key}: {target} projection unavailable.", file=sys.stderr)
            else:
                projected += 1
    print(f"Imported {len(rows)} local Etterna plays for {args.keys}K and saved {projected} projections.")
