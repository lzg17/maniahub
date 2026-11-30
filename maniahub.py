"""Import public osu!mania stats and serve cached hub profiles."""

import argparse
from contextlib import closing, contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import cache, lru_cache
from hashlib import md5, sha256
from hmac import compare_digest
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
from secrets import token_urlsafe
import sqlite3
import subprocess
import sys
from threading import Lock
from types import SimpleNamespace
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

import osu_etterna
from account_projections import account_estimates
from accuracy import classic_accuracy, display_percent, percent_text
from comparisons import (
    OSU_VERSION, QUAVER_VERSION, VERSIONS, calculate, mania_notes, quaver_score_rate,
    comparison_deadline, comparison_timeout, recalculate_score, run_quaver, score_rate,
)
from etterna_charts import MAX_SIMFILE_BATCH, index_songs, index_uploaded_batch
from etterna_local import (
    MAX_PROFILE_SIZE, import_local_profile, import_replay, read_profile, read_profile_stream,
    recalculate_local_charts, resolve_local_charts,
)
from etterna_preview import preview_pp
from leaderboard import rank_sample
from timing_estimates import MODEL_VERSION


ROOT = Path(__file__).resolve().parent
ETTERNA_LIBRARY = ROOT / "data/etterna-charts"
OSU = "https://osu.ppy.sh"
QUAVER = "https://api.quavergame.com"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
MAX_RESPONSE = 4 * 1024 * 1024
PRIVATE_PROVIDER_SECONDS = 10
PRIVATE_PROJECTION_SECONDS = 4
STREAMED_PROJECTION_SECONDS = 300
GAMES = {"osu": "osu!mania", "quaver": "Quaver", "etterna": "Etterna"}
METRICS = {"pp": "PP", "quaver": "Quaver rating", "etterna": "Etterna SSR"}
osu_chart_lock = Lock()
next_osu_chart_download = 0.0


def connect(database, *, uri=False):
    db = sqlite3.connect(database, uri=uri)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


@contextmanager
def import_connection(args):
    if getattr(args, "connection", None) is not None:
        yield args.connection
        return
    args.database.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(args.database)) as db:
        db.executescript((ROOT / "schema.sql").read_text())
        yield db


def credentials():
    settings = {}
    if (ROOT / ".env").is_file():
        for line in (ROOT / ".env").read_text().splitlines():
            key, separator, value = line.partition("=")
            if separator and key.strip() in ("OSU_CLIENT_ID", "OSU_CLIENT_SECRET"):
                settings[key.strip()] = value.strip().strip("\"'")
    values = [os.environ.get(key, settings.get(key)) for key in
              ("OSU_CLIENT_ID", "OSU_CLIENT_SECRET")]
    if not all(values):
        raise ValueError("Set OSU_CLIENT_ID and OSU_CLIENT_SECRET in the environment or .env.")
    return values


def request(path, *, token=None, form=None, origin=OSU):
    headers = {"User-Agent": "Maniahub/0.1", "X-API-Version": "20220705"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = urlencode(form).encode() if form else None
    if data:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = Request(origin + path, data=data, headers=headers)
    with urlopen(req, timeout=comparison_timeout(15)) as response:
        content = response.read(MAX_RESPONSE + 1)
    if len(content) > MAX_RESPONSE:
        raise ValueError("osu! response exceeded the size limit.")
    return content


def osu_token():
    client_id, client_secret = credentials()
    auth = json.loads(request("/oauth/token", form={
        "client_id": client_id,
        "client_secret": client_secret,
        "grant_type": "client_credentials",
        "scope": "public",
    }))
    return auth["access_token"]


def fetch_osu(osu_id, limit):
    token = osu_token()
    profile = json.loads(request(f"/api/v2/users/{osu_id}/mania", token=token))
    if profile.get("id") != osu_id or not profile.get("username"):
        raise ValueError("Unexpected osu! profile response.")
    scores = []
    seen = set()
    offset = 0
    while limit is None or offset < limit:
        size = min(100, limit - offset) if limit is not None else 100
        page = json.loads(request(
            f"/api/v2/users/{osu_id}/scores/best?mode=mania&limit={size}&offset={offset}",
            token=token,
        ), parse_float=Decimal)
        if not isinstance(page, list):
            raise ValueError("Unexpected osu! score response.")
        before = len(seen)
        for score in page:
            if score["id"] not in seen:
                seen.add(score["id"])
                scores.append(score)
        if page and len(seen) == before:
            raise ValueError("osu! returned repeated top-score pages.")
        if len(page) < size:
            break
        offset += len(page)
    return profile, scores


@lru_cache(maxsize=256)
def fetch_chart(beatmap_id, keys):
    global next_osu_chart_download
    with osu_chart_lock:
        sleep(max(0, next_osu_chart_download - monotonic()))
        next_osu_chart_download = monotonic() + 1.1
    content = request(f"/osu/{beatmap_id}")
    chart = content.decode("utf-8-sig")
    if not chart.startswith("osu file format v") or "[HitObjects]" not in chart:
        raise ValueError("The chart endpoint did not return an osu! beatmap.")
    mania_notes(content, keys)
    return content


def osu_play_key_count(score, beatmap):
    if beatmap.get("mode") != "mania":
        return None
    if score.get("variant_id") in (4, 7):
        return score["variant_id"]
    if beatmap.get("convert"):
        for mod in score.get("mods") or ():
            acronym = mod.get("acronym", "")
            if re.fullmatch(r"[1-9]K", acronym):
                return int(acronym[0])
    return beatmap.get("cs")


def import_profile(args):
    profile, scores = fetch_osu(args.osu_id, args.limit)
    stats = profile.get("statistics") or {}
    rows = []
    display_accuracy = []
    for position, score in enumerate(scores, 1):
        beatmap = score.get("beatmap") or {}
        beatmapset = score.get("beatmapset") or {}
        key_count = osu_play_key_count(score, beatmap)
        beatmap_id = beatmap.get("id") or score.get("beatmap_id")
        accuracy = score.get("accuracy")
        pp = score.get("pp")
        if accuracy is not None:
            display_accuracy.append((args.slug, "osu", int(key_count or 0),
                                     str(score["id"]), percent_text(accuracy)))
        rows.append((
            args.slug, score["id"], position, beatmap_id, beatmapset.get("title"),
            beatmap.get("version"), float(key_count) if key_count is not None else None,
            float(accuracy) if accuracy is not None else None, float(pp) if pp is not None else None,
            json.dumps(score.get("mods") or [], default=float), json.dumps(score.get("statistics") or {}),
            score.get("ended_at") or score.get("created_at"),
        ))

    with import_connection(args) as db:
        with db:
            db.execute("""
                INSERT INTO profiles VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET username = excluded.username,
                    pp = excluded.pp, global_rank = excluded.global_rank,
                    synced_at = excluded.synced_at
                WHERE profiles.osu_id = excluded.osu_id
            """, (args.slug, args.osu_id, profile["username"], stats.get("pp"),
                  stats.get("global_rank"), datetime.now(timezone.utc).isoformat(timespec="seconds")))
            owner = db.execute("SELECT osu_id FROM profiles WHERE slug = ?", (args.slug,)).fetchone()
            if owner["osu_id"] != args.osu_id:
                raise ValueError("This slug already belongs to another osu! account.")
            variants = {"4k": 4, "7k": 7}
            for variant in stats.get("variants") or ():
                keys = variants.get(variant.get("variant"))
                if keys is not None:
                    db.execute("""
                        INSERT INTO osu_variant_stats VALUES (?, ?, ?, ?)
                        ON CONFLICT(profile_slug, key_count) DO UPDATE SET
                            pp = excluded.pp, global_rank = excluded.global_rank
                    """, (args.slug, keys, variant.get("pp"), variant.get("global_rank")))
            db.execute("DELETE FROM osu_scores WHERE profile_slug = ?", (args.slug,))
            db.executemany("INSERT INTO osu_scores VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
            db.execute("DELETE FROM native_score_accuracy WHERE profile_slug = ? AND provider = 'osu'", (args.slug,))
            db.executemany("INSERT OR REPLACE INTO native_score_accuracy VALUES (?, ?, ?, ?, ?)", display_accuracy)
            for provider, handle in (("quaver", args.quaver_id), ("etterna", args.etterna)):
                if handle:
                    db.execute("""
                        INSERT INTO profile_links VALUES (?, ?, ?)
                        ON CONFLICT(profile_slug, provider) DO UPDATE SET handle = excluded.handle
                    """, (args.slug, provider, str(handle)))
        if not getattr(args, "connection", None):
            print(f"Imported {profile['username']} and {len(rows)} mania scores at /u/{args.slug}.", flush=True)
        if not getattr(args, "defer_projections", False):
            project_osu_scores(db, args.slug)


def project_osu_scores(db, slug, keys=None):
    for _ in iter_osu_projections(db, slug, keys):
        pass


def iter_osu_projections(db, slug, keys=None, *, chart_library=False):
    scores = db.execute("""
        SELECT s.score_id, s.beatmap_id, s.key_count, s.mods, s.statistics, s.accuracy, a.percent
        FROM osu_scores s LEFT JOIN native_score_accuracy a ON a.profile_slug = s.profile_slug
            AND a.provider = 'osu' AND a.key_count = s.key_count AND a.score_key = CAST(s.score_id AS TEXT)
        WHERE s.profile_slug = ? AND s.key_count IN (4, 7) AND s.beatmap_id IS NOT NULL
          AND (? IS NULL OR s.key_count = ?)
        ORDER BY s.position
    """, (slug, keys, keys)).fetchall()
    scenarios = {}
    for score in scores:
        mods = json.loads(score["mods"])
        rate = score_rate(mods)
        statistics = json.loads(score["statistics"])
        classic = classic_accuracy(statistics, mods)
        accuracy = Decimal(classic[0]) / classic[1] if classic else source_goal(score)
        if rate is not None and accuracy is not None:
            scenarios.setdefault((score["beatmap_id"], score["key_count"]), []).append(
                (score["score_id"], rate, accuracy, statistics, mods)
            )

    completed = 0
    for (beatmap_id, keys), plays in scenarios.items():
        yield
        if projection_time_expired():
            return False
        chart = db.execute("SELECT * FROM osu_charts WHERE beatmap_id = ?", (beatmap_id,)).fetchone()
        if chart is None:
            try:
                content = fetch_chart(beatmap_id, keys)
            except (URLError, TimeoutError, ValueError):
                print(f"Beatmap {beatmap_id}: native {keys}K chart unavailable.", file=sys.stderr)
                continue
            with db:
                db.execute("INSERT OR IGNORE INTO osu_charts VALUES (?, ?, ?)",
                           (beatmap_id, sha256(content).hexdigest(), content))
            chart = db.execute("SELECT * FROM osu_charts WHERE beatmap_id = ?", (beatmap_id,)).fetchone()
        @cache
        def load_notes():
            return mania_notes(chart["content"], keys)

        for score_id, rate, accuracy, statistics, mods in plays:
            for target in ("quaver", "etterna"):
                if projection_time_expired():
                    return False
                try:
                    version = None
                    goal = accuracy
                    if target == "etterna" and keys == 4:
                        goal = osu_etterna.estimate_goal(chart["content"], statistics, mods)
                        version = osu_etterna.VERSION
                    recalculate_score(db, chart, keys, rate, "osu", slug, score_id, target,
                                      goal, load_notes=load_notes, chart_library=chart_library, version=version)
                except osu_etterna.SustainedVibro:
                    continue
                except (ImportError, OSError, ValueError, subprocess.SubprocessError) as error:
                    print(f"Beatmap {beatmap_id}: {target} unavailable ({type(error).__name__}).",
                          file=sys.stderr)
                else:
                    completed += 1
    expected = 2 * sum(len(plays) for plays in scenarios.values())
    print(f"Available projections: {completed}/{expected} across {len(scenarios)} charts.")


def import_quaver(args):
    with import_connection(args) as db:
        link = db.execute("""
            SELECT handle FROM profile_links WHERE profile_slug = ? AND provider = 'quaver'
        """, (args.slug,)).fetchone()
        if link is None:
            raise ValueError("Link a Quaver account to this profile before importing its plays.")
        quaver_id = int(link["handle"])
        user = json.loads(request(f"/v2/user/{quaver_id}", origin=QUAVER))["user"]
        if user["id"] != quaver_id:
            raise ValueError("Quaver returned a different account.")
        synced_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        snapshots = []
        for key_count in (4, 7):
            stats = user.get(f"stats_keys{key_count}")
            if stats:
                snapshots.append((
                    args.slug, "quaver", link["handle"], f"{key_count}K",
                    stats.get("overall_performance_rating"), (stats.get("ranks") or {}).get("global"),
                    stats.get("play_count"), synced_at,
                ))
        rows = {}
        scenarios = {}
        judgements = {}
        display_accuracy = {}
        for mode, keys in ((1, 4), (2, 7)):
            for score in quaver_best_scores(quaver_id, mode):
                if score["user_id"] != quaver_id or score["mode"] != mode or score["failed"]:
                    continue
                chart = score.get("map") or {}
                accuracy = score.get("accuracy")
                score_id = score["id"]
                counts = [score.get(f"count_{key}") for key in ("marvelous", "perfect", "great", "good", "okay", "miss")]
                if all(type(value) is int and value >= 0 for value in counts) and not score.get("count_minehit"):
                    judgements[score_id] = (args.slug, score_id, json.dumps(counts))
                if accuracy is not None:
                    display_accuracy[score_id] = (
                        args.slug, "quaver", keys, str(score_id), percent_text(accuracy, fraction=False)
                    )
                rating = score.get("performance_rating")
                chart_md5 = score.get("map_md5")
                if isinstance(chart_md5, str) and re.fullmatch(r"[0-9a-f]{32}", chart_md5):
                    rate = quaver_score_rate(score.get("modifiers", 0))
                    scenarios[score_id] = (args.slug, score_id, chart_md5, rate)
                rows[score_id] = (
                    args.slug, quaver_id, score_id, chart.get("id"), chart.get("title"),
                    chart.get("difficulty_name"), keys, None if accuracy is None else float(accuracy / 100),
                    float(rating) if rating is not None else None,
                )
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("""
                SELECT handle FROM profile_links WHERE profile_slug = ? AND provider = 'quaver'
            """, (args.slug,)).fetchone()
            if current is None or current["handle"] != link["handle"]:
                raise ValueError("The linked Quaver account changed during the import.")
            db.execute("DELETE FROM linked_profile_stats WHERE profile_slug = ? AND provider = 'quaver'",
                       (args.slug,))
            db.executemany("INSERT INTO linked_profile_stats VALUES (?, ?, ?, ?, ?, ?, ?, ?)", snapshots)
            db.execute("DELETE FROM quaver_scores WHERE profile_slug = ?", (args.slug,))
            db.executemany("INSERT INTO quaver_scores VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows.values())
            db.executemany("INSERT INTO quaver_score_charts VALUES (?, ?, ?, ?)", scenarios.values())
            db.executemany("INSERT INTO quaver_score_judgements VALUES (?, ?, ?)", judgements.values())
            db.execute("DELETE FROM native_score_accuracy WHERE profile_slug = ? AND provider = 'quaver'", (args.slug,))
            db.executemany("INSERT INTO native_score_accuracy VALUES (?, ?, ?, ?, ?)", display_accuracy.values())
        print(f"Imported Quaver account stats and {len(rows)} best plays at /u/{args.slug}.", flush=True)
        if not getattr(args, "defer_projections", False):
            project_quaver_scores(db, args.slug)


def quaver_best_scores(quaver_id, mode):
    page = 0
    seen = set()
    while True:
        scores = json.loads(request(
            f"/v2/user/{quaver_id}/scores/{mode}/best?limit=50&page={page}", origin=QUAVER
        ), parse_float=Decimal)["scores"]
        if not isinstance(scores, list):
            raise ValueError("Unexpected Quaver score response.")
        new = [score for score in scores if score["id"] not in seen]
        if scores and not new:
            raise ValueError("Quaver returned repeated top-score pages.")
        seen.update(score["id"] for score in new)
        yield from new
        if len(scores) < 50:
            return
        page += 1


def projection_time_expired():
    deadline = comparison_deadline.get()
    return deadline is not None and monotonic() >= deadline


def source_goal(score):
    if score["percent"] is not None:
        return Decimal(score["percent"].removesuffix("%")) / 100
    return Decimal(str(score["accuracy"])) if score["accuracy"] is not None else None


def project_quaver_scores(db, slug, keys=None):
    for _ in iter_quaver_projections(db, slug, keys):
        pass


@lru_cache(maxsize=256)
def fetch_quaver_chart(map_id, chart_md5):
    content = request(f"/d/web/map/{map_id}", origin=QUAVER)
    if md5(content, usedforsecurity=False).hexdigest() != chart_md5:
        raise ValueError("The downloaded chart did not match the score's map hash.")
    return content


@lru_cache(maxsize=256)
def parse_quaver_notes(content, keys):
    parsed = run_quaver(content, "qua", 1.0)
    if parsed["keys"] != keys or not parsed["notes"]:
        raise ValueError("The chart does not match the score's key mode.")
    return tuple(tuple(note) for note in parsed["notes"])


def iter_quaver_projections(db, slug, keys=None, *, chart_library=False):
    scenarios = db.execute("""
        SELECT s.map_id, s.key_count, src.map_md5, src.rate, s.score_id, s.accuracy, a.percent, j.counts
        FROM quaver_scores s JOIN quaver_score_charts src USING (profile_slug, score_id)
        LEFT JOIN native_score_accuracy a ON a.profile_slug = s.profile_slug AND a.provider = 'quaver'
            AND a.key_count = s.key_count AND a.score_key = CAST(s.score_id AS TEXT)
        LEFT JOIN quaver_score_judgements j ON j.profile_slug = s.profile_slug AND j.score_id = s.score_id
        WHERE s.profile_slug = ? AND s.map_id IS NOT NULL AND src.rate IS NOT NULL
          AND (? IS NULL OR s.key_count = ?)
        ORDER BY s.rating DESC, s.score_id
    """, (slug, keys, keys)).fetchall()
    completed = 0
    for scenario in scenarios:
        yield
        if projection_time_expired():
            return False
        map_id, keys, chart_md5, rate, score_id, *_ = scenario
        accuracy = source_goal(scenario)
        judgements = json.loads(scenario["counts"]) if scenario["counts"] is not None else None
        chart = db.execute("SELECT * FROM quaver_charts WHERE map_md5 = ?", (chart_md5,)).fetchone()
        if chart is None:
            try:
                content = fetch_quaver_chart(map_id, chart_md5)
            except (URLError, TimeoutError, ValueError):
                print(f"Quaver map {map_id}: original chart unavailable.", file=sys.stderr)
                continue
            with db:
                db.execute("INSERT OR IGNORE INTO quaver_charts VALUES (?, ?, ?)",
                           (chart_md5, sha256(content).hexdigest(), content))
            chart = db.execute("SELECT * FROM quaver_charts WHERE map_md5 = ?", (chart_md5,)).fetchone()

        @cache
        def load_notes():
            return parse_quaver_notes(chart["content"], keys)

        for target in ("pp", "etterna"):
            if projection_time_expired():
                return False
            if (target == "pp" and judgements is None) or (target == "etterna" and accuracy is None):
                continue
            try:
                recalculate_score(db, chart, keys, rate, "quaver", slug, score_id, target,
                                  accuracy, load_notes=load_notes, judgements=judgements,
                                  chart_library=chart_library)
            except (ImportError, OSError, ValueError, subprocess.SubprocessError) as error:
                print(f"Quaver map {map_id}: {target} unavailable ({type(error).__name__}).", file=sys.stderr)
            else:
                completed += 1
    print(f"Available projections: {completed}/{2 * len(scenarios)} across {len(scenarios)} chart and rate combinations.")


def import_etterna(args):
    with import_connection(args) as db:
        if args.local_profile:
            rows, projected = import_local_profile(
                db, args.slug, args.keys, read_profile(args.local_profile), args.charts_dir
            )
            print(f"Imported {rows} local Etterna plays for {args.keys}K and saved {projected} projections.")
            return
        link = db.execute("""
            SELECT handle FROM profile_links WHERE profile_slug = ? AND provider = 'etterna'
        """, (args.slug,)).fetchone()
        if link is None:
            raise ValueError("Link an Etterna account to this profile before importing its stats.")
        handle = link["handle"]
        try:
            raw = request(f"/api/users/{quote(handle, safe='')}", origin="https://api.etternaonline.com")
        except HTTPError as error:
            if error.code == 404:
                raise ValueError("EtternaOnline did not return a public profile for this account.") from error
            raise
        user = json.loads(raw)["data"]
        if user["username"].casefold() != handle.casefold():
            raise ValueError("EtternaOnline returned a different account.")
        rating = float(user["overall"]) if user.get("overall") is not None else None
        rank = user.get("rank")
        synced_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with db:
            db.execute("""
                INSERT INTO linked_profile_stats
                SELECT profile_slug, provider, handle, 'Overall', ?, ?, NULL, ?
                FROM profile_links WHERE profile_slug = ? AND provider = 'etterna' AND handle = ?
                ON CONFLICT(profile_slug, provider, mode) DO UPDATE SET
                    handle = excluded.handle, rating = excluded.rating,
                    global_rank = excluded.global_rank, synced_at = excluded.synced_at
            """, (rating, rank, synced_at, args.slug, handle))
    print(f"Imported Etterna account stats at /u/{args.slug}.")


def sort_plays(plays, metric):
    def key(play):
        value = play["ratings"].get(metric)
        return (value is None, -value if value is not None else 0)

    return sorted(plays, key=key)


def load_plays(db, slug, keys):
    source_accuracy = {(row["provider"], row["score_key"]): row["percent"] for row in db.execute("""
        SELECT provider, score_key, percent FROM native_score_accuracy WHERE profile_slug = ? AND key_count = ?
    """, (slug, keys))}
    recalculations = {}
    for row in db.execute("SELECT * FROM score_recalculations WHERE profile_slug = ?", (slug,)):
        version = VERSIONS[row["target"]]
        if row["provider"] == "osu" and row["target"] == "etterna" and keys == 4:
            version = osu_etterna.VERSION
        if version == row["calculator_version"]:
            address = (row["provider"], row["score_id"], row["chart_sha256"], row["rate"])
            recalculations.setdefault(address, {})[row["target"]] = row

    plays = []
    for score in db.execute("""
        SELECT s.*, layout.layout_sha256, chart.sha256 AS chart_sha256 FROM osu_scores s
        LEFT JOIN osu_charts chart ON chart.beatmap_id = s.beatmap_id
        LEFT JOIN chart_layouts layout ON layout.chart_sha256 = chart.sha256
        WHERE s.profile_slug = ? AND s.key_count = ? ORDER BY s.position
    """, (slug, keys)):
        raw_mods = json.loads(score["mods"])
        mods = ", ".join(mod["acronym"] for mod in raw_mods
                         if isinstance(mod, dict) and isinstance(mod.get("acronym"), str))
        beatmap_id = score["beatmap_id"]
        rate = score_rate(raw_mods)
        projected = recalculations.get(("osu", score["score_id"], score["chart_sha256"], rate), {})
        plays.append({
            **dict(score), "game": "osu", "mods": mods, "projected": projected,
            "accuracy_text": source_accuracy.get(("osu", str(score["score_id"]))),
            "classic_accuracy": classic_accuracy(json.loads(score["statistics"]), raw_mods),
            "estimate_details": projected,
            "rate": rate,
            "ratings": {"pp": score["pp"], **{target: row["rating"] for target, row in projected.items()}},
            "chart_identity": score["layout_sha256"] or ("osu", beatmap_id or score["score_id"]),
            "skillsets": projected_skillsets(projected),
            "url": f"{OSU}/beatmaps/{beatmap_id}" if beatmap_id else None,
        })
    for score in db.execute("""
        SELECT s.*, src.rate, layout.layout_sha256, chart.sha256 AS chart_sha256 FROM quaver_scores s
        JOIN profile_links l ON l.profile_slug = s.profile_slug AND l.provider = 'quaver'
            AND l.handle = CAST(s.quaver_id AS TEXT)
        LEFT JOIN quaver_score_charts src ON src.profile_slug = s.profile_slug AND src.score_id = s.score_id
        LEFT JOIN quaver_charts chart ON chart.map_md5 = src.map_md5
        LEFT JOIN chart_layouts layout ON layout.chart_sha256 = chart.sha256
        WHERE s.profile_slug = ? AND s.key_count = ? ORDER BY s.rating DESC, s.score_id
    """, (slug, keys)):
        projected = recalculations.get(("quaver", score["score_id"], score["chart_sha256"], score["rate"]), {})
        speed = f"{score['rate']:.2f}×" if score["rate"] not in (None, 1.0) else ""
        plays.append({
            **dict(score), "game": "quaver", "mods": speed, "projected": projected,
            "accuracy_text": source_accuracy.get(("quaver", str(score["score_id"]))),
            "estimate_details": projected,
            "ratings": {"quaver": score["rating"], **{target: row["rating"] for target, row in projected.items()}},
            "chart_identity": score["layout_sha256"] or ("quaver", score["map_id"] or score["score_id"]),
            "skillsets": projected_skillsets(projected), "url": None,
        })
    etterna_projections = {}
    for projection in db.execute("""
        SELECT s.score_key, p.target, p.estimate_low, p.estimate_high, p.basis FROM etterna_scores s
        JOIN etterna_score_estimates p USING (profile_slug, key_count, score_key, chart_sha256)
        WHERE s.profile_slug = ? AND s.key_count = ? AND p.model_version = ?
            AND ((p.target = 'pp' AND p.calculator_version = ?)
                OR (p.target = 'quaver' AND p.calculator_version = ?))
    """, (slug, keys, MODEL_VERSION, OSU_VERSION, QUAVER_VERSION)):
        etterna_projections.setdefault(projection["score_key"], {})[projection["target"]] = projection
    for score in db.execute("""
        SELECT s.*, layout.layout_sha256, i.evidence IS NOT NULL AS has_evidence FROM etterna_scores s
        LEFT JOIN etterna_score_inputs i USING (profile_slug, key_count, score_key)
        LEFT JOIN chart_layouts layout ON layout.chart_sha256 = s.chart_sha256
        WHERE s.profile_slug = ? AND s.key_count = ? ORDER BY s.ssr DESC, s.score_key
    """, (slug, keys)):
        projected = etterna_projections.get(score["score_key"], {})
        plays.append({
            **dict(score), "game": "etterna", "mods": f"{score['rate']:.2f}×", "projected": projected,
            "accuracy_text": source_accuracy.get(("etterna", score["score_key"])),
            "ratings": {"etterna": score["ssr"], **{
                target: (row["estimate_low"] + row["estimate_high"]) / 2 for target, row in projected.items()
            }},
            "estimate_details": projected, "url": None,
            "chart_identity": score["layout_sha256"] or ("etterna", score["chart_key"]),
            "skillsets": json.loads(score["skillsets"]) if score["skillsets"] else None,
        })
    return plays


def projected_skillsets(projections):
    etterna = projections.get("etterna")
    return json.loads(etterna["skillsets"]) if etterna and etterna["skillsets"] else None


def profile_stats(db, slug, keys):
    osu = db.execute("""
        SELECT pp, global_rank FROM osu_variant_stats WHERE profile_slug = ? AND key_count = ?
    """, (slug, keys)).fetchone()
    linked = {
        row["provider"]: dict(row) for row in db.execute("""
            SELECT s.* FROM linked_profile_stats s
            JOIN profile_links l ON l.profile_slug = s.profile_slug
                AND l.provider = s.provider AND l.handle = s.handle
            WHERE s.profile_slug = ? AND ((s.provider = 'quaver' AND s.mode = ?)
                OR (s.provider = 'etterna' AND ? = 4 AND s.mode = 'Overall'))
        """, (slug, f"{keys}K", keys))
    }
    local = db.execute("""
        SELECT rating, play_count FROM etterna_local_stats WHERE profile_slug = ? AND key_count = ?
    """, (slug, keys)).fetchone()
    if local:
        online = linked.get("etterna")
        linked["etterna"] = {**dict(local), "global_rank": None, "local": True}
        if online:
            linked["etterna"] = {**online, "play_count": local["play_count"]}
        linked["etterna"]["local_imported"] = True
    official = {game: (row["rating"], row["global_rank"]) for game, row in linked.items()
                if not row.get("local")}
    if osu:
        official["osu"] = (osu["pp"], osu["global_rank"])
    return osu, linked, official


def refresh_projected_ranks(db, slug, modes=(4, 7), *, reuse_current=False):
    if not db.execute("SELECT 1 FROM profiles WHERE slug = ?", (slug,)).fetchone():
        raise ValueError("This hub profile does not exist.")
    token = None
    fresh_after = (datetime.now(timezone.utc) - timedelta(minutes=15)).isoformat(timespec="seconds")
    for keys in modes:
        plays = load_plays(db, slug, keys)
        _, _, official = profile_stats(db, slug, keys)
        for game, (rating, _, _) in account_estimates(plays, official).items():
            if reuse_current and db.execute("""
                SELECT 1 FROM projected_ranks WHERE profile_slug = ? AND key_count = ?
                AND game = ? AND rating = ? AND sampled_at >= ?
            """, (slug, keys, game, rating, fresh_after)).fetchone():
                continue
            try:
                if game == "osu" and token is None:
                    token = osu_token()
                ranks = rank_sample(game, keys, rating, request, token, official)
            except (URLError, OSError, ValueError, KeyError, TypeError) as error:
                print(f"{GAMES[game]} {keys}K leaderboard unavailable ({type(error).__name__}).",
                      file=sys.stderr)
                continue
            if ranks:
                with db:
                    db.execute("INSERT OR REPLACE INTO projected_ranks VALUES (?, ?, ?, ?, ?, ?, ?)",
                               (slug, keys, game, rating, *ranks,
                                datetime.now(timezone.utc).isoformat(timespec="seconds")))
                print(f"{GAMES[game]} {keys}K: {rating:,.2f}, rank {rank_text(ranks)}.")


def recalculate_profile(db, slug, keys, library):
    if not db.execute("SELECT 1 FROM profiles WHERE slug = ?", (slug,)).fetchone():
        raise ValueError("This hub profile does not exist.")
    project_osu_scores(db, slug, keys)
    project_quaver_scores(db, slug, keys)
    resolve_local_charts(db, slug, keys, library)
    recalculate_local_charts(db, slug, keys)
    refresh_projected_ranks(db, slug, modes=(keys,), reuse_current=True)
    return projection_coverage(load_plays(db, slug, keys))


def projection_coverage(plays):
    complete = sum(all(play["ratings"].get(metric) is not None for metric in METRICS)
                   for play in plays)
    missing_etterna_charts = sum(
        play["game"] == "etterna" and not play["chart_sha256"] for play in plays
    )
    return {"complete": complete, "plays": len(plays), "missing_etterna_charts": missing_etterna_charts}


def rank_text(ranks):
    if not ranks:
        return "Unavailable"
    first, last = ranks
    if last is None:
        return f"#{first:,} or lower"
    if last - first <= 20:
        return f"≈ #{(first + last) // 2:,}"
    return f"#{first:,}–{last:,}"


def accuracy_cell(play):
    source = play.get("accuracy_text")
    if source is None and play["accuracy"] is not None:
        source = percent_text(play["accuracy"])
    source_display = display_percent(source.removesuffix("%"), fraction=False) if source else None
    classic = play.get("classic_accuracy")
    if classic is None:
        return f"<td>{source_display or '—'}</td>"
    numerator, denominator = classic
    title = f"Classic accuracy · {numerator:,} of {denominator:,} judgement points"
    if source_display is not None:
        title += f" · Modern API accuracy {source_display}"
    return f'<td title="{escape(title)}">{display_percent(Decimal(numerator) / denominator)}</td>'


def render_profile(profile, links, plays, selected, metric, linked_stats, keys, osu_stats,
                   estimates=None, ranks=None, upload_token=None):
    name = escape(profile["username"])
    pp = f"{osu_stats['pp']:,.2f} pp" if osu_stats and osu_stats["pp"] is not None else "—"
    rank = f"#{osu_stats['global_rank']:,}" if osu_stats and osu_stats["global_rank"] else "—"
    estimates = estimates or {}
    ranks = ranks or {}
    counts = projection_coverage(plays)
    missing = counts["missing_etterna_charts"]
    etterna_plays = [play for play in plays if play["game"] == "etterna"]
    needs_evidence = any(not play.get("has_evidence") for play in etterna_plays)
    replay_keys = " ".join(play["score_key"] for play in etterna_plays if play.get("has_evidence")
                           and re.fullmatch(r"S[0-9a-fA-F]{40}", play["score_key"]))

    def projected_summary(game):
        if game not in estimates:
            return ""
        value, count, basis = estimates[game]
        bounds = ranks.get(game)
        rank = rank_text(bounds)
        observed_range = ""
        if bounds and bounds[1] is not None and 0 < bounds[1] - bounds[0] <= 20:
            observed_range = f' title="Observed rank range #{bounds[0]:,}–{bounds[1]:,}"'
        unit = " pp" if game == "osu" else ""
        return f"""<section class="projected-account">
          <h3>Projected profile</h3>
          <dl><div><dt>Performance</dt><dd>{value:,.2f}{unit}</dd></div>
              <div><dt>Global rank estimate</dt><dd{observed_range}>{rank}</dd></div></dl>
          <p>{escape(basis)} · {count:,} rated entries</p>
        </section>"""

    cards = [f"""
        <article class="game osu"><h2>osu!mania</h2>
          <dl><div><dt>Performance</dt><dd>{pp}</dd></div>
              <div><dt>Global rank</dt><dd>{rank}</dd></div></dl>
          <a href="{OSU}/users/{profile['osu_id']}/mania">Open osu! profile</a>
          {projected_summary("osu")}
        </article>"""]
    for provider, label, origin in (
        ("quaver", "Quaver", "https://quavergame.com/user/"),
        ("etterna", "Etterna", "https://etternaonline.com/users/"),
    ):
        handle = links.get(provider)
        detail = (f'<a href="{origin}{quote(handle, safe="")}">Open {label} profile</a>'
                  if handle else "<span>Profile link pending</span>")
        snapshot = linked_stats.get(provider)
        if snapshot:
            rating = snapshot["rating"]
            rank = snapshot["global_rank"]
            count = snapshot["play_count"]
            rating_label = "Local rating" if snapshot.get("local") else "Rating"
            count_label = "Imported plays" if provider == "etterna" else "Plays"
            fields = ((rating_label, f"{rating:,.2f}" if rating is not None else None),
                      ("Global rank", f"#{rank:,}" if rank is not None and rank > 0 else None),
                      (count_label, f"{count:,}" if count is not None else None))
            values = "".join(f"<div><dt>{label}</dt><dd>{value}</dd></div>"
                             for label, value in fields if value is not None)
            status = f"<dl>{values}</dl>"
        elif handle and provider == "etterna":
            status = "<p>Account stats unavailable from EtternaOnline.</p>"
        else:
            status = "<p>Account stats pending.</p>"
        if provider == "etterna" and upload_token and (needs_evidence or not (snapshot and snapshot.get("local_imported"))):
            upload_path = f"/u/{profile['slug']}/etterna-import?keys={keys}"
            upload_label = "Update Etterna save" if snapshot and snapshot.get("local_imported") else "Upload Etterna save"
            picker = f"""<div class="etterna-upload profile-action" data-action-path="{escape(upload_path)}"
                              data-action-token="{escape(upload_token)}">
                <button type="button">{upload_label}</button>
                <input type="file" accept=".xml,.gz" hidden>
                <p>Choose Etterna.xml or Etterna.xml.gz for {keys}K.</p>
                <p role="status" hidden></p>
              </div>"""
            status = status + picker if snapshot else picker
        if provider == "etterna" and upload_token and missing and snapshot and snapshot.get("local_imported"):
            folder_path = f"/u/{profile['slug']}/etterna-songs?keys={keys}"
            recalculate_path = f"/u/{profile['slug']}/recalculate?keys={keys}"
            status += f"""<div class="etterna-upload profile-action" data-action-path="{escape(folder_path)}"
                                data-action-token="{escape(upload_token)}"
                                data-recalculate-path="{escape(recalculate_path)}">
              <button type="button">Choose Etterna Songs folder</button>
              <input type="file" webkitdirectory multiple hidden>
              <p>Only chart files are sent. Audio and artwork stay on your device.</p>
              <p role="status" hidden></p>
            </div>"""
        if provider == "etterna" and upload_token and replay_keys:
            replay_path = f"/u/{profile['slug']}/etterna-replay?keys={keys}"
            recalculate_path = f"/u/{profile['slug']}/recalculate?keys={keys}"
            status += f"""<div class="etterna-upload profile-action" data-action-path="{replay_path}"
                                data-action-token="{escape(upload_token)}" data-replay-keys="{replay_keys}"
                                data-recalculate-path="{recalculate_path}">
              <button type="button">Add Etterna replays</button>
              <input type="file" webkitdirectory multiple hidden>
              <p>Choose your Etterna Save/ReplaysV2 folder for tighter estimates.</p>
              <p role="status" hidden></p>
            </div>"""
        cards.append(f'<article class="game {provider}"><h2>{label}</h2>'
                     f'{status}{detail}{projected_summary(provider)}</article>')

    rows = []
    for play in sort_plays((play for play in plays if play["game"] in selected), metric):
        title = escape(play["title"] or "Untitled chart")
        if play["url"]:
            title = f'<a href="{escape(play["url"])}">{title}</a>'
        difficulty = escape(play["difficulty"] or "")
        key_label = f"{play['key_count']:g}K" if play["key_count"] else "—"
        metrics = []
        for column in METRICS:
            value = play["ratings"].get(column)
            tooltip = ""
            displayed = "—" if value is None else f"{value:,.2f}"
            estimate = play.get("estimate_details", {}).get(column)
            if estimate:
                if "input" in estimate.keys():
                    basis = ("Recorded Quaver judgement counts mapped by tier" if column == "pp"
                             else f"Calculated with source accuracy {display_percent(json.loads(estimate['input']))}")
                else:
                    basis = {"replay": "Replay tap timing with estimated hold outcomes",
                             "judgements": "Estimated from Etterna judgements and Wife accuracy",
                             "source_accuracy": "Calculated with recorded Etterna Wife accuracy"}[estimate["basis"]]
                tooltip = f' title="{basis}"'
            if value is None:
                reason = ("Etterna chart unavailable to this site." if play["game"] == "etterna"
                          and not play["chart_sha256"] else
                          "Update the Etterna save to import its judgements." if play["game"] == "etterna"
                          and not play.get("has_evidence") else "No calculation available for this play.")
                tooltip = f' title="{reason}"'
            metrics.append(f"<td{tooltip}>{displayed}</td>")
        rows.append(f'<tr><td>{GAMES[play["game"]]}</td><td>{title}<span>{difficulty}</span></td>'
                    f'<td>{key_label}</td><td>{escape(play["mods"]) or "—"}</td>{accuracy_cell(play)}'
                    f'{"".join(metrics)}</tr>')
    rows_html = "".join(rows) or '<tr><td colspan="8">No plays imported for the selected games.</td></tr>'
    filters = "".join(
        f'<label><input type="checkbox" name="game" value="{game}"'
        f'{" checked" if game in selected else ""}> {label}</label>'
        for game, label in GAMES.items()
    )
    options = "".join(
        f'<option value="{key}"{" selected" if key == metric else ""}>Highest {label}</option>'
        for key, label in METRICS.items()
    )
    headers = []
    for key, label in METRICS.items():
        sort_attribute = ' aria-sort="descending"' if key == metric else ""
        headers.append(f'<th scope="col"{sort_attribute}>{label}</th>')
    game_fields = "".join(f'<input type="hidden" name="game" value="{game}">'
                          for game in GAMES if game in selected)
    mode_options = "".join(f'<option value="{mode}"{" selected" if mode == keys else ""}>{mode}K</option>'
                           for mode in (4, 7))
    recalculate = ""
    if upload_token and linked_stats.get("etterna", {}).get("local_imported"):
        path = f"/u/{profile['slug']}/recalculate?keys={keys}"
        recalculate = f"""<div class="profile-recalculate profile-action" data-action-path="{escape(path)}"
                                data-action-token="{escape(upload_token)}">
          <button type="button">Recalculate profile</button>
          <p role="status" hidden></p>
        </div>"""
    coverage = ""
    if counts["complete"] < counts["plays"]:
        note = (f' Chart data unavailable for {missing:,} Etterna '
                f'{"play" if missing == 1 else "plays"}.' if missing else "")
        coverage = (f'<p class="coverage">{counts["complete"]:,} of {counts["plays"]:,} '
                    f'imported plays have all three ratings.{note}</p>')
    heading = f"""
      <div class="profile-heading"><h1>{name}</h1>
        <form data-auto-submit method="get">
          <input type="hidden" name="filter" value="1">
          <input type="hidden" name="sort" value="{metric}">{game_fields}
          <label class="mode-picker">Key mode <select name="keys">{mode_options}</select></label>
        </form>
        {recalculate}
      </div>"""
    return page(name, heading + f"""
      <section class="games" aria-label="Game profiles">{''.join(cards)}</section>
      <section class="plays" id="plays"><h2>Best plays</h2>
        {coverage}
        <form class="play-filters" data-auto-submit method="get" action="#plays">
          <input type="hidden" name="filter" value="1">
          <input type="hidden" name="keys" value="{keys}">
          <fieldset><legend>Games</legend>{filters}</fieldset>
          <label class="play-sort">Sort by <select name="sort">{options}</select></label>
        </form>
        <div class="table-scroll"><table>
          <thead><tr><th scope="col">Game</th><th scope="col">Chart</th><th scope="col">Keys</th>
            <th scope="col">Mods</th><th scope="col">Accuracy</th>{''.join(headers)}</tr></thead>
          <tbody>{rows_html}</tbody>
        </table></div>
      </section>""")


PROFILE_PATHS = {
    "osu": ("osu.ppy.sh", r"/(?:users|u)/([^/]+)(?:/mania)?/?"),
    "quaver": ("quavergame.com", r"/user/([^/]+)/?"),
    "etterna": ("etternaonline.com", r"/users/([^/]+)/?"),
}


def comparison_handle(game, value):
    if not isinstance(value, str):
        raise ValueError("Expected a username or profile URL.")
    value = value.strip()
    if "://" in value:
        url = urlsplit(value)
        host, pattern = PROFILE_PATHS[game]
        match = re.fullmatch(pattern, url.path)
        if url.scheme != "https" or url.netloc.casefold() != host or not match:
            raise ValueError("Unknown profile URL.")
        value = unquote(match[1])
    if value and (len(value) > 80 or value in (".", "..") or re.search(r"[/\\?#%\x00-\x1f\x7f]", value)):
        raise ValueError("Invalid account name.")
    return value


def comparison_accuracy(play):
    if classic := play.get("classic_accuracy"):
        numerator, denominator = classic
        return float(Decimal(numerator) / denominator * 100)
    if source := play.get("accuracy_text"):
        return float(source.removesuffix("%"))
    return play["accuracy"] * 100 if play["accuracy"] is not None else None


def private_comparison(payload, *, publish=None, chart_library=None):
    if not isinstance(payload, dict):
        raise ValueError("Expected profile inputs.")
    handles = {game: comparison_handle(game, payload.get(game, "")) for game in GAMES}
    if not any(handles.values()):
        raise ValueError("Enter at least one profile.")
    slug = "comparison"
    errors = {}
    with closing(connect(":memory:", uri=True)) as db:
        db.execute("PRAGMA temp_store = MEMORY")
        db.executescript((ROOT / "schema.sql").read_text())
        with db:
            db.execute("INSERT INTO profiles VALUES (?, 0, '', NULL, NULL, '')", (slug,))
        args = SimpleNamespace(connection=db, slug=slug, limit=None, quaver_id=None, etterna=None,
                               local_profile=None, defer_projections=True)
        imported = set()
        for game, handle in handles.items():
            if not handle:
                continue
            deadline = comparison_deadline.set(monotonic() + PRIVATE_PROVIDER_SECONDS)
            try:
                token = quote(handle, safe="")
                if game == "osu":
                    if handle.isascii() and handle.isdecimal() and len(handle) <= 18:
                        args.osu_id = int(handle)
                    else:
                        user = json.loads(request(f"/api/v2/users/@{token}/mania", token=osu_token()))
                        args.osu_id = user["id"]
                    with db:
                        db.execute("UPDATE profiles SET osu_id = ? WHERE slug = ?", (args.osu_id, slug))
                    import_profile(args)
                elif game == "quaver":
                    if handle.isascii() and handle.isdecimal():
                        quaver_id = int(handle)
                    else:
                        matches = json.loads(request(f"/v2/user/search/{token}", origin=QUAVER))["users"]
                        quaver_id = next((user["id"] for user in matches
                                          if user["username"].casefold() == handle.casefold()), None)
                        if quaver_id is None:
                            raise ValueError("Quaver username was not found.")
                    with db:
                        db.execute("INSERT INTO profile_links VALUES (?, ?, ?)", (slug, game, str(quaver_id)))
                    import_quaver(args)
                else:
                    with db:
                        db.execute("INSERT INTO profile_links VALUES (?, ?, ?)", (slug, game, handle))
                    import_etterna(args)
            except (URLError, OSError, ValueError, KeyError, TypeError):
                errors[game] = ("Public Etterna stats are unavailable. You can open your local save below."
                                if game == "etterna" else f"Could not load the {GAMES[game]} profile.")
            else:
                imported.add(game)
            finally:
                comparison_deadline.reset(deadline)
        has_cached_results = False
        if chart_library is not None and chart_library.is_file():
            try:
                db.execute("ATTACH DATABASE ? AS library", (chart_library.resolve().as_uri() + "?mode=ro",))
                with db:
                    for table, key, scores in (
                        ("osu_charts", "beatmap_id", "osu_scores"),
                        ("quaver_charts", "map_md5", "quaver_score_charts"),
                    ):
                        db.execute(f"""
                            INSERT OR IGNORE INTO main.{table}
                            SELECT * FROM library.{table}
                            WHERE {key} IN (SELECT {key} FROM main.{scores})
                        """)
                has_cached_results = db.execute("""
                    SELECT count(*) FROM library.sqlite_schema
                    WHERE type = 'table' AND name IN ('score_recalculations', 'chart_layouts')
                """).fetchone()[0] == 2
            except sqlite3.OperationalError as error:
                print(f"Could not read the local chart library: {error}", file=sys.stderr)
        if publish is not None:
            publish(comparison_snapshot(db, slug, errors))
            next_update = monotonic() + 1
            work = {game: project(db, slug, chart_library=has_cached_results) for game, project in
                    (("osu", iter_osu_projections), ("quaver", iter_quaver_projections))
                    if game in imported}
            deadline = comparison_deadline.set(monotonic() + STREAMED_PROJECTION_SECONDS)
            try:
                while work:
                    for game, steps in tuple(work.items()):
                        try:
                            next(steps)
                        except StopIteration as result:
                            del work[game]
                            if result.value is False or projection_time_expired():
                                errors[game] = f"Some {GAMES[game]} cross-game ratings are still missing."
                    if monotonic() >= next_update:
                        publish(comparison_snapshot(db, slug, errors))
                        next_update = monotonic() + 1
            finally:
                comparison_deadline.reset(deadline)
        else:
            for game, project in (("osu", project_osu_scores), ("quaver", project_quaver_scores)):
                if game not in imported:
                    continue
                deadline = comparison_deadline.set(monotonic() + PRIVATE_PROJECTION_SECONDS)
                try:
                    project(db, slug)
                    if projection_time_expired():
                        errors[game] = f"Some {GAMES[game]} cross-game ratings are still missing."
                finally:
                    comparison_deadline.reset(deadline)
        result = comparison_snapshot(db, slug, errors)
        if publish is not None:
            if any(mode["projected"] for mode in result["modes"].values()):
                publish({**result, "ranking": True})
                add_comparison_ranks(result)
        return result


def add_comparison_ranks(result):
    with ThreadPoolExecutor(max_workers=5) as workers:
        pending = []
        for keys, mode in result["modes"].items():
            ranks = mode["projected_ranks"] = {}
            for game, rating in mode["projected"].items():
                job = workers.submit(comparison_rank, game, keys, rating, mode["official"])
                pending.append((job, ranks, game))
        for job, ranks, game in pending:
            ranks[game] = job.result()


def comparison_rank(game, keys, rating, official):
    if game == "etterna" and keys != 4:
        return "Unavailable"
    deadline = comparison_deadline.set(monotonic() + 8)
    try:
        return rank_text(rank_sample(game, keys, rating, request,
                                     osu_token() if game == "osu" else None, official))
    except (URLError, OSError, ValueError, KeyError, TypeError):
        return "Unavailable"
    finally:
        comparison_deadline.reset(deadline)


def comparison_snapshot(db, slug, errors):
    modes = {}
    for keys in (4, 7):
        plays = load_plays(db, slug, keys)
        _, _, official = profile_stats(db, slug, keys)
        modes[keys] = {
            "official": official,
            "projected": {game: value[0] for game, value in account_estimates(plays, official).items()},
            "plays": [{
                "game": play["game"],
                "title": play.get("title") or play.get("song") or "Unknown chart",
                "difficulty": play.get("difficulty"),
                "accuracy": comparison_accuracy(play),
                "mods": play["mods"],
                "ratings": play["ratings"],
            } for play in plays],
        }
    return {"modes": modes, "errors": errors}


def page(title, content):
    return f"""<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · ManiaHub</title><link rel="stylesheet" href="/style.css">
<script src="/play-filters.js" defer></script><script src="/etterna-upload.js" defer></script></head>
<body><header><div><a href="/">ManiaHub</a></div></header>
<main>{content}</main></body></html>"""


def serve(args):
    if not args.private:
        with import_connection(args):
            pass
    private_home = (ROOT / "private-comparison.html").read_text() if args.private else None
    assets = {
        "/style.css": ((ROOT / "style.css").read_bytes(), "text/css; charset=utf-8"),
        "/etterna-rating-model.json": ((ROOT / "etterna-rating-model.json").read_bytes(), "application/json"),
        **{f"/{name}": ((ROOT / name).read_bytes(), "text/javascript; charset=utf-8")
           for name in ("play-filters.js", "etterna-upload.js", "private-comparison.js")},
    }
    upload_token = token_urlsafe(32)
    refresh_lock = Lock()
    etterna_pp_lock = Lock()

    def loopback(host):
        if host == "localhost":
            return True
        try:
            return ip_address(host).is_loopback
        except ValueError:
            return False

    class Handler(BaseHTTPRequestHandler):
        def send_content(self, status, body, content_type="text/html; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self'; "
                             "script-src 'self'; connect-src 'self'; "
                             "base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def log_message(self, format, *values):
            if not args.private:
                super().log_message(format, *values)

        def upload_allowed(self):
            if args.private or args.disable_local_import or not all(loopback(host) for host in (
                self.server.server_address[0], self.client_address[0],
            )):
                return False
            try:
                return loopback(urlsplit("//" + self.headers.get("Host", "")).hostname)
            except ValueError:
                return False

        def send_json(self, status, payload):
            self.send_content(status, json.dumps(payload).encode(), "application/json")

        def estimate_etterna_pp(self):
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                size = 0
            if not 0 < size <= MAX_SIMFILE_BATCH or self.headers.get_content_type() != "application/json":
                self.send_json(400, {"error": "Choose Etterna charts and scores within the upload limit."})
                return
            if not etterna_pp_lock.acquire(blocking=False):
                self.send_json(429, {"error": "An Etterna PP estimate is already running. Try again shortly."})
                return
            deadline = comparison_deadline.set(monotonic() + 45)
            try:
                result = preview_pp(json.loads(self.rfile.read(size)), args.database, args.etterna_charts_dir)
                self.send_json(200, result)
            except (UnicodeError, ValueError) as error:
                self.send_json(400, {"error": str(error)})
            finally:
                comparison_deadline.reset(deadline)
                etterna_pp_lock.release()

        def do_POST(self):
            if args.private:
                if self.path == "/etterna-pp":
                    self.estimate_etterna_pp()
                    return
                if self.path != "/compare":
                    self.send_json(404, {"error": "Page unavailable."})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                if not 0 < length <= 4096 or self.headers.get_content_type() != "application/json":
                    self.send_json(400, {"error": "Choose a valid profile to compare."})
                    return
                if not refresh_lock.acquire(blocking=False):
                    self.send_json(429, {"error": "A comparison is running. Try again shortly."})
                    return
                streaming = self.headers.get("Accept") == "application/x-ndjson"
                started = False

                def send_update(data, *, done=False):
                    nonlocal started
                    if not started:
                        self.send_response(200)
                        self.send_header("Content-Type", "application/x-ndjson")
                        self.send_header("Cache-Control", "no-store")
                        self.send_header("X-Accel-Buffering", "no")
                        self.end_headers()
                        started = True
                    self.wfile.write((json.dumps({**data, "done": done}) + "\n").encode())
                    self.wfile.flush()

                try:
                    payload = json.loads(self.rfile.read(length))
                    result = private_comparison(payload, publish=send_update if streaming else None,
                                                chart_library=args.database)
                    if streaming:
                        send_update(result, done=True)
                    else:
                        self.send_json(200, result)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except (UnicodeError, ValueError, TypeError):
                    message = {"error": "Enter a valid username or profile link."}
                    if started:
                        send_update(message, done=True)
                    else:
                        self.send_json(400, message)
                finally:
                    refresh_lock.release()
                return
            target = urlsplit(self.path)
            match = re.fullmatch(
                r"/u/([a-z0-9][a-z0-9-]{0,63})/(etterna-import|etterna-songs|etterna-replay|recalculate)", target.path
            )
            if not match:
                self.send_json(404, {"error": "Profile action unavailable."})
                return
            slug, action = match.groups()
            origin = self.headers.get("Origin", "")
            try:
                browser_origin = urlsplit(origin)
                authorized_origin = browser_origin.scheme in ("http", "https") and loopback(browser_origin.hostname)
            except ValueError:
                authorized_origin = False
            candidate = self.headers.get("X-Maniahub-Upload", "")
            if not (self.upload_allowed() and authorized_origin
                    and compare_digest(candidate.encode(), upload_token.encode())):
                self.send_json(403, {"error": "Editing is only available in the local preview."})
                return
            query = parse_qs(target.query)
            keys = query.get("keys", [""])[0]
            if keys not in ("4", "7"):
                self.send_json(400, {"error": "Choose the 4K or 7K mode for this import."})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            limit = {"etterna-songs": MAX_SIMFILE_BATCH, "etterna-replay": 4 * 1024 * 1024}.get(action, MAX_PROFILE_SIZE)
            if action != "recalculate" and (not 0 < length <= limit
                                           or self.headers.get_content_type() != "application/octet-stream"):
                message = "The uploaded file or batch is too large or empty."
                self.send_json(413, {"error": message})
                return
            if action == "recalculate" and length != 0:
                self.send_json(400, {"error": "This action does not accept an uploaded file."})
                return
            if not refresh_lock.acquire(blocking=False):
                self.send_json(409, {"error": "Another profile update is running. Try again shortly."})
                return
            try:
                content = self.rfile.read(length)
                if len(content) != length:
                    raise ValueError("The upload did not finish.")
                with closing(connect(args.database)) as db:
                    if action == "recalculate":
                        result = recalculate_profile(db, slug, int(keys), args.etterna_charts_dir)
                    elif action == "etterna-songs":
                        result = {"matched": index_uploaded_batch(db, slug, content)}
                    elif action == "etterna-replay":
                        score_key = query.get("score", [""])[0]
                        if not re.fullmatch(r"S[0-9a-fA-F]{40}", score_key):
                            raise ValueError("Choose an Etterna replay that matches an imported score.")
                        import_replay(db, slug, int(keys), score_key, content)
                        result = {"matched": 1}
                    else:
                        profile = read_profile_stream(BytesIO(content))
                        count, _ = import_local_profile(db, slug, int(keys), profile)
                        resolve_local_charts(db, slug, int(keys), args.etterna_charts_dir)
                        recalculate_local_charts(db, slug, int(keys))
                        refresh_projected_ranks(db, slug, modes=(int(keys),), reuse_current=True)
                        result = {"count": count}
            except (EOFError, OSError, ValueError) as error:
                message = str(error) if type(error) is ValueError else "Could not finish the profile update."
                self.send_json(400, {"error": message})
                return
            except sqlite3.Error:
                self.send_json(503, {"error": "Could not update the profile. Try again."})
                return
            finally:
                refresh_lock.release()
            self.send_json(200, result)

        def do_GET(self):
            request_url = urlsplit(self.path)
            path = request_url.path
            if path in assets:
                self.send_content(200, *assets[path])
                return
            if args.private:
                body = (page("Compare plays", private_home) if path == "/"
                        else page("Page unavailable", "<h1>Page unavailable</h1>"))
                self.send_content(200 if path == "/" else 404, body.encode())
                return
            with closing(connect(args.database)) as db, db:
                db.execute("BEGIN")
                if path == "/":
                    search = parse_qs(request_url.query).get("q", [""])[0].strip()[:64]
                    profiles = db.execute("""
                        SELECT slug, username FROM profiles
                        WHERE instr(lower(username), lower(?)) > 0 OR instr(slug, lower(?)) > 0
                        ORDER BY slug
                    """, (search, search)) if search else db.execute(
                        "SELECT slug, username FROM profiles ORDER BY slug"
                    )
                    items = "".join(f'<li><a href="/u/{row["slug"]}">{escape(row["username"])}</a></li>'
                                    for row in profiles)
                    body = f"""<h1>Player profiles</h1>
                      <p>Find players and compare their osu!mania, Quaver, and Etterna ratings.</p>
                      <form class="profile-search" method="get">
                        <label for="player-search">Player name</label>
                        <input id="player-search" type="search" name="q" maxlength="64" value="{escape(search)}">
                        <button type="submit">Search</button>
                      </form>""" + (
                        f'<ul class="profile-list">{items}</ul>' if items
                        else ("<p>No matching profiles.</p>" if search else "<p>No player profiles yet.</p>")
                    )
                    self.send_content(200, page("Player profiles", body).encode())
                    return
                slug = path.removeprefix("/u/")
                if path.startswith("/u/") and SLUG.fullmatch(slug):
                    profile = db.execute("SELECT * FROM profiles WHERE slug = ?", (slug,)).fetchone()
                    if profile:
                        links = dict(db.execute(
                            "SELECT provider, handle FROM profile_links WHERE profile_slug = ?", (slug,)
                        ))
                        query = parse_qs(request_url.query)
                        selected = set(query.get("game", ())) & GAMES.keys()
                        if "filter" not in query and "game" not in query:
                            selected = GAMES.keys()
                        metric = query.get("sort", ["pp"])[0]
                        if metric not in METRICS:
                            metric = "pp"
                        keys = 7 if query.get("keys", ["4"])[0] == "7" else 4
                        plays = load_plays(db, slug, keys)
                        osu_stats, linked_stats, official = profile_stats(db, slug, keys)
                        estimates = account_estimates(plays, official)
                        ranks = {
                            row["game"]: (row["first_rank"], row["last_rank"])
                            for row in db.execute("""
                                SELECT * FROM projected_ranks WHERE profile_slug = ? AND key_count = ?
                            """, (slug, keys))
                            if row["game"] in estimates and row["rating"] == estimates[row["game"]][0]
                        }
                        body = render_profile(profile, links, plays, selected, metric,
                                              linked_stats, keys, osu_stats, estimates, ranks,
                                              upload_token if self.upload_allowed() else None)
                        self.send_content(200, body.encode())
                        return
            self.send_content(404, page("Page unavailable", "<h1>Page unavailable</h1>").encode())

        do_HEAD = do_GET

    if args.private:
        Handler.timeout = 15
    with ThreadingHTTPServer((args.host, args.port), Handler) as server:
        print(f"http://{args.host}:{server.server_port}", flush=True)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "data/maniahub.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)
    sync = commands.add_parser("import-osu")
    sync.add_argument("--osu-id", type=int, required=True)
    sync.add_argument("--slug", required=True)
    sync.add_argument("--quaver-id", type=int)
    sync.add_argument("--etterna")
    sync.add_argument("--limit", type=int)
    quaver = commands.add_parser("import-quaver")
    quaver.add_argument("--slug", required=True)
    etterna = commands.add_parser("import-etterna")
    etterna.add_argument("--slug", required=True)
    etterna.add_argument("--local-profile", type=Path)
    etterna.add_argument("--charts-dir", type=Path)
    etterna.add_argument("--keys", type=int, choices=(4, 7))
    chart_index = commands.add_parser("index-etterna-charts")
    chart_index.add_argument("--songs", type=Path, required=True)
    chart_index.add_argument("--slug")
    rank = commands.add_parser("refresh-ranks")
    rank.add_argument("--slug", required=True)
    project = commands.add_parser("compare")
    project.add_argument("--beatmap-id", type=int, required=True)
    project.add_argument("--quaver-dll", type=Path)
    project.add_argument("--dotnet", default="dotnet")
    project.add_argument("--etterna", action="store_true")
    project.add_argument("--keys", type=int, choices=(4, 7), default=4)
    project.add_argument("--rate", type=float, default=1.0)
    project.add_argument("--accuracy", type=Decimal, required=True)
    web = commands.add_parser("serve")
    web.add_argument("--host", default="127.0.0.1")
    web.add_argument("--port", type=int, default=8000)
    web.add_argument("--disable-local-import", action="store_true")
    web.add_argument("--private", action="store_true", help="Serve stateless comparisons instead of saved profiles.")
    web.add_argument("--etterna-charts-dir", type=Path, default=ETTERNA_LIBRARY)
    args = parser.parse_args()
    try:
        if args.command == "import-osu":
            if not SLUG.fullmatch(args.slug) or (args.limit is not None and args.limit < 1):
                parser.error("Use a lowercase URL slug and a positive score limit if supplied.")
            if args.osu_id < 1 or (args.quaver_id is not None and args.quaver_id < 1):
                parser.error("Provider account IDs must be positive.")
            import_profile(args)
        elif args.command in ("import-quaver", "import-etterna"):
            if not SLUG.fullmatch(args.slug):
                parser.error("Use a lowercase profile slug.")
            if args.command == "import-etterna" and (
                bool(args.local_profile) != bool(args.keys) or (args.charts_dir and not args.local_profile)
            ):
                parser.error("For a local Etterna profile, supply both --local-profile and --keys.")
            importer = import_quaver if args.command == "import-quaver" else import_etterna
            importer(args)
        elif args.command == "index-etterna-charts":
            if args.slug is not None and not SLUG.fullmatch(args.slug):
                parser.error("Use a lowercase profile slug.")
            with closing(connect(args.database)) as db:
                db.executescript((ROOT / "schema.sql").read_text())
                found = index_songs(db, args.songs, slug=args.slug)
                print(f"Indexed {found} Etterna chart keys.")
                if args.slug:
                    for keys in (4, 7):
                        resolve_local_charts(db, args.slug, keys, ETTERNA_LIBRARY)
                        complete, expected = recalculate_local_charts(db, args.slug, keys)
                        if expected:
                            print(f"Etterna {keys}K projections available: {complete}/{expected}.")
                    refresh_projected_ranks(db, args.slug, reuse_current=True)
        elif args.command == "refresh-ranks":
            if not SLUG.fullmatch(args.slug):
                parser.error("Use a lowercase profile slug.")
            with closing(connect(args.database)) as db:
                db.executescript((ROOT / "schema.sql").read_text())
                refresh_projected_ranks(db, args.slug)
        elif args.command == "compare":
            if not args.accuracy.is_finite() or not 0 <= args.accuracy <= 100:
                parser.error("Accuracy must be a percentage between 0 and 100.")
            with closing(connect(args.database)) as db:
                db.executescript((ROOT / "schema.sql").read_text())
                calculate(db, args)
        else:
            serve(args)
    except ImportError:
        parser.exit(1, "MinaCalc Python bindings or their native library are unavailable.\n")
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        parser.exit(1, "Quaver calculator failed. Run the worker directly for build diagnostics.\n")
    except URLError as error:
        parser.exit(1, f"Provider request failed ({getattr(error, 'code', 'network error')}).\n")
    except (KeyError, TypeError, json.JSONDecodeError):
        parser.exit(1, "Unexpected provider response.\n")
    except sqlite3.IntegrityError:
        parser.exit(1, "Import conflicts with a profile already stored in this database.\n")
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")
    except KeyboardInterrupt:
        return


if __name__ == "__main__":
    main()
