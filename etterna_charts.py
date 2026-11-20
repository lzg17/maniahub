"""Index native Etterna simfiles for profile projections."""

from bisect import bisect_left, bisect_right
from hashlib import sha1, sha256
from itertools import accumulate
import math
import re
from struct import unpack_from

from comparisons import osu_chart_from_notes


MAX_SIMFILE_SIZE = 8 * 1024 * 1024
MAX_SIMFILE_BATCH = 16 * 1024 * 1024
MAX_FILES_PER_BATCH = 32
ROWS_PER_BEAT = 48
ROWS_PER_MEASURE = 4 * ROWS_PER_BEAT
TAP_TYPES = {"0": "0", "1": "1", "2": "2", "3": "0", "M": "4", "K": "6", "F": "7"}
TAGS = re.compile(r"#([A-Za-z0-9_]+)\s*:(.*?);", re.DOTALL)


def simfile_charts(content):
    text = content.decode("utf-8-sig", errors="replace")
    globals_ = {}
    current = None
    charts = []
    for raw_name, value in TAGS.findall(text):
        name = raw_name.upper()
        if name == "NOTEDATA":
            current = {}
        elif name == "NOTES":
            if current is not None:
                charts.append(({**globals_, **current}, value))
            else:
                fields = value.split(":", 5)
                if len(fields) == 6:
                    charts.append((globals_.copy(), fields[5]))
        else:
            settings = globals_ if current is None else current
            settings[name] = value.strip()
    for settings, notes in charts:
        try:
            yield convert_chart(settings, notes)
        except (ValueError, OverflowError):
            continue


def timing_values(value):
    result = {}
    for entry in value.split(","):
        if not entry.strip():
            continue
        beat, amount = map(float, entry.split("="))
        if not math.isfinite(beat) or not math.isfinite(amount):
            raise ValueError("Invalid timing change.")
        row = math.floor(beat * ROWS_PER_BEAT + 0.5)
        result[row] = amount
    return sorted(result.items())


def timing(settings):
    if any(settings.get(key) for key in ("WARPS", "FAKES")):
        raise ValueError("Warp or fake timing is unsupported.")
    bpms = timing_values(settings.get("BPMS", ""))
    if not bpms or bpms[0][0] > 0 or any(not 0 < bpm <= 100000 for _, bpm in bpms):
        raise ValueError("Expected positive BPMs starting at or before beat zero.")
    bpm_rows, bpm_values = zip(*bpms)
    intervals = ((end - start) * 60000 / (ROWS_PER_BEAT * bpm)
                 for (start, bpm), (end, _) in zip(bpms, bpms[1:]))
    elapsed = list(accumulate(intervals, initial=0.0))
    offsets = []
    for tag, bisect in (("STOPS", bisect_left), ("DELAYS", bisect_right)):
        values = timing_values(settings.get(tag, ""))
        if any(value < 0 for _, value in values):
            raise ValueError("Negative stops or delays are unsupported.")
        offsets.append(([row for row, _ in values],
                        list(accumulate((value * 1000 for _, value in values), initial=0.0)), bisect))

    def bpm_at(row):
        return max(0, bisect_right(bpm_rows, row) - 1)

    def timestamp(row):
        index = bpm_at(row)
        return (elapsed[index] + (row - bpm_rows[index]) * 60000 / (ROWS_PER_BEAT * bpm_values[index])
                + sum(values[bisect(rows, row)] for rows, values, bisect in offsets))

    return lambda row: bpm_values[bpm_at(row)], timestamp


def convert_chart(settings, notes):
    bpm_at, timestamp = timing(settings)
    rows = []
    keys = None
    for measure, data in enumerate(notes.split(",")):
        lines = [line.partition("//")[0].strip() for line in data.splitlines()]
        lines = [line for line in lines if line]
        if len(lines) > ROWS_PER_MEASURE:
            raise ValueError("Unsupported note subdivision.")
        for index, line in enumerate(lines):
            keys = keys or len(line)
            if keys not in (4, 7) or len(line) != keys or set(line) - TAP_TYPES.keys():
                raise ValueError("Unsupported key count or note symbol.")
            row = measure * ROWS_PER_MEASURE + math.floor(index * ROWS_PER_MEASURE / len(lines) + 0.5)
            rows.append((row, line))

    identity = []
    events = []
    holds = {}
    for row, symbols in rows:
        types = "".join(TAP_TYPES[symbol] for symbol in symbols)
        if any(note != "0" for note in types):
            identity.append(types + str(int(bpm_at(row) + 0.374643)))
        for lane, symbol in enumerate(symbols):
            if symbol == "1":
                events.append((row, lane, None))
            elif symbol == "2":
                if lane in holds:
                    raise ValueError("Overlapping holds.")
                holds[lane] = row
            elif symbol == "3":
                if lane not in holds:
                    raise ValueError("Hold end without a start.")
                events.append((holds.pop(lane), lane, row))
    if not events or holds:
        raise ValueError("Expected playable notes and complete holds.")
    anchor = timestamp(min(start for start, _, _ in events))

    def ms(row):
        return round(timestamp(row) - anchor) + 1000

    result = sorted((ms(start), lane, ms(end) if end is not None else None)
                    for start, lane, end in events)
    if any(end is not None and end <= start for start, _, end in result):
        raise ValueError("A hold cannot be represented at millisecond precision.")
    key = "X" + sha1("".join(identity).encode(), usedforsecurity=False).hexdigest()
    return keys, key, osu_chart_from_notes(result, keys)


def wanted_keys(db, slug):
    wanted = {(row["key_count"], row["chart_key"].lower()) for row in db.execute(
        "SELECT DISTINCT key_count, chart_key FROM etterna_scores WHERE profile_slug = ?", (slug,)
    )}
    if not wanted:
        raise ValueError("Import this profile's Etterna scores before indexing charts for it.")
    return wanted


def index_simfile(db, content, wanted=None, *, profile_slug=None):
    if profile_slug is None:
        table, fields, owner = "etterna_chart_catalog", "key_count, chart_key", ()
    else:
        table, fields, owner = "etterna_uploaded_charts", "profile_slug, key_count, chart_key", (profile_slug,)
    where = " AND ".join(f"{field} = ?" for field in fields.split(", "))
    placeholders = ", ".join("?" for _ in range(len(owner) + 3))
    indexed = set()
    for keys, chart_key, chart in simfile_charts(content):
        identity = (keys, chart_key.lower())
        if wanted is not None and identity not in wanted:
            continue
        address = (*owner, *identity)
        digest = sha256(chart).hexdigest()
        db.execute("INSERT OR IGNORE INTO etterna_chart_files VALUES (?, ?)", (digest, chart))
        previous = db.execute(f"SELECT chart_sha256 FROM {table} WHERE {where}", address).fetchone()
        db.execute(f"""
            INSERT INTO {table} VALUES ({placeholders})
            ON CONFLICT({fields}) DO UPDATE SET chart_sha256 = NULL
            WHERE {table}.chart_sha256 != excluded.chart_sha256
        """, (*address, digest))
        if previous and previous["chart_sha256"] not in (None, digest):
            scope = "profile_slug = ? AND " if owner else ""
            db.execute(f"""
                UPDATE etterna_scores SET chart_sha256 = NULL
                WHERE {scope}key_count = ? AND lower(chart_key) = ? AND chart_sha256 = ?
            """, (*address, previous["chart_sha256"]))
        indexed.add(identity)
    return indexed


def index_uploaded_batch(db, slug, body):
    wanted = wanted_keys(db, slug)
    cursor = 0
    files = []
    while cursor < len(body):
        if len(body) - cursor < 4 or len(files) == MAX_FILES_PER_BATCH:
            raise ValueError("Invalid chart upload batch.")
        size = unpack_from(">I", body, cursor)[0]
        cursor += 4
        if not 0 < size <= MAX_SIMFILE_SIZE or cursor + size > len(body):
            raise ValueError("Invalid chart upload size.")
        files.append((cursor, cursor + size))
        cursor += size
    if not files:
        raise ValueError("Choose a folder with Etterna chart files.")
    hits = set()
    with db:
        for start, end in files:
            hits.update(index_simfile(db, body[start:end], wanted, profile_slug=slug))
    return len(hits)


def index_songs(db, songs, *, slug=None):
    if not songs.is_dir():
        raise ValueError("Choose the Etterna Songs directory or a song pack folder.")
    wanted = wanted_keys(db, slug) if slug else None
    indexed = set()
    for path in songs.rglob("*"):
        if path.suffix.lower() not in (".sm", ".ssc") or not path.is_file():
            continue
        with path.open("rb") as file:
            content = file.read(MAX_SIMFILE_SIZE + 1)
        if len(content) > MAX_SIMFILE_SIZE:
            continue
        with db:
            indexed.update(index_simfile(db, content, wanted))
    return len(indexed)
