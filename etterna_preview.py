"""Estimate PP for private Etterna scores with matching original charts."""

from contextlib import closing, nullcontext
from functools import cache
import math
import sqlite3
import subprocess

from comparisons import mania_notes
from etterna_charts import MAX_FILES_PER_BATCH, MAX_SIMFILE_SIZE, simfile_charts
from etterna_local import CHART_KEY, MAX_CHART_SIZE, estimate_osu_pp


RATES = (0.75, 1.0, 1.5)
MAX_SCORES = 500


def valid_evidence(value):
    if not isinstance(value, dict):
        return False
    for key, expected in (("taps", 6), ("holds", 3), ("mines", 1)):
        counts = [value.get(key)] if key == "mines" else value.get(key)
        if not isinstance(counts, list) or len(counts) != expected:
            return False
        if not all(type(count) is int and 0 <= count <= 9_999_999 for count in counts):
            return False
    wife, scale = value.get("wife"), value.get("scale")
    return type(wife) in (int, float) and type(scale) in (int, float) and 0 <= wife <= 1 and .2 <= scale <= 2


def preview_pp(payload, database, chart_directory):
    if not isinstance(payload, dict) or type(payload.get("keys")) is not int or payload["keys"] not in (4, 7):
        raise ValueError("Select 4K or 7K for these Etterna scores.")
    keys = payload["keys"]
    scores, files = payload.get("scores"), payload.get("charts", [])
    if not isinstance(scores, list) or not 0 < len(scores) <= MAX_SCORES:
        raise ValueError(f"Send between 1 and {MAX_SCORES} scores per estimate.")
    if not isinstance(files, list) or len(files) > MAX_FILES_PER_BATCH:
        raise ValueError(f"Select up to {MAX_FILES_PER_BATCH} original chart files.")
    wanted = set()
    for score in scores:
        if not isinstance(score, dict) or not isinstance(score.get("chart"), str):
            raise ValueError("Invalid Etterna chart reference.")
        chart = score["chart"]
        if not CHART_KEY.fullmatch(chart):
            raise ValueError("Invalid Etterna chart key.")
        wanted.add(chart.lower())

    matched = {}
    for source in files:
        if not isinstance(source, str) or len(content := source.encode()) > MAX_SIMFILE_SIZE:
            raise ValueError("An Etterna chart file exceeds the size limit.")
        for mode, key, converted in simfile_charts(content):
            key = key.lower()
            if mode == keys and key in wanted:
                matched[key] = converted if matched.get(key, converted) == converted else None

    catalog = (closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True))
               if database.is_file() else nullcontext(None))
    with catalog as db:
        @cache
        def chart_notes(key):
            if key in matched:
                content = matched[key]
            else:
                stored = None
                if db is not None:
                    try:
                        stored = db.execute("""
                            SELECT f.content FROM etterna_chart_catalog c
                            LEFT JOIN etterna_chart_files f USING (chart_sha256)
                            WHERE key_count = ? AND chart_key = ?
                        """, (keys, key)).fetchone()
                    except sqlite3.OperationalError:
                        pass
                if stored is not None:
                    content = stored[0]
                else:
                    path = chart_directory / ("X" + key[1:] + ".osu")
                    try:
                        with path.open("rb") as chart:
                            content = chart.read(MAX_CHART_SIZE + 1)
                    except OSError:
                        return None
            if content is None or len(content) > MAX_CHART_SIZE:
                return None
            return mania_notes(content, keys)

        estimates = []
        for score in scores:
            chart, rate, evidence = score["chart"], score.get("rate"), score.get("evidence")
            if type(rate) not in (int, float) or rate not in RATES:
                estimates.append({"status": "unsupported_rate"})
                continue
            if not valid_evidence(evidence):
                estimates.append({"status": "missing_judgements"})
                continue
            try:
                notes = chart_notes(chart.lower())
                if notes is None:
                    estimates.append({"status": "missing_chart"})
                    continue
                values = estimate_osu_pp(notes, rate, keys, evidence)
                if not all(math.isfinite(value) and value >= 0 for value in values):
                    raise ValueError("Invalid PP estimate.")
            except (OSError, ValueError, subprocess.SubprocessError):
                estimates.append({"status": "unavailable"})
            else:
                estimates.append({"range": [min(values), max(values)]})
    return {"estimates": estimates}
