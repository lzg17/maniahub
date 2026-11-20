"""Run the native Quaver and MinaCalc calculators for cached 4K charts."""

from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


QUAVER_VERSION = "Quaver.API 14f39cc9331d025470aa153a96fa33c130fe8e15"
ETTERNA_VERSION = "MinaCalc v527 / minacalc-rs 99a9d6a2995e57f9e134b2175aecc337fbb80efd"
CONVERSION_VERSION = "osu-native-4k-v1"
ASSUMPTIONS = {"quaver": "98.00% Quaver accuracy", "etterna": "93.00% SSR score goal"}


def mania_notes(content):
    """Return native 4K events as (time in ms, zero-based lane, hold end or None)."""
    section = ""
    settings = {}
    notes = []
    for raw in content.decode("utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line
        elif section in ("[General]", "[Difficulty]") and ":" in line:
            name, value = line.split(":", 1)
            settings[name] = value.strip()
        elif section == "[HitObjects]":
            fields = line.split(",")
            if len(fields) < 5:
                raise ValueError("Incomplete osu! hit object.")
            x, _, time, kind = map(int, fields[:4])
            object_type = kind & (1 | 2 | 8 | 128)
            if object_type not in (1, 128):
                raise ValueError("Unsupported osu! hit object.")
            end = None
            if object_type == 128:
                if len(fields) < 6:
                    raise ValueError("Missing osu! hold end.")
                end = int(fields[5].split(":", 1)[0])
                if end <= time:
                    raise ValueError("Invalid osu! hold duration.")
            notes.append((time, min(3, max(0, x // 128)), end))
    if settings.get("Mode") != "3" or float(settings.get("CircleSize", "0")) != 4 or not notes:
        raise ValueError("Expected a nonempty native 4K osu!mania chart.")
    return sorted(notes, key=lambda note: (note[0], note[1]))


def mina_rows(notes):
    masks = defaultdict(int)
    for time, lane, _ in notes:
        masks[time] |= 1 << lane
    return [(mask, time / 1000) for time, mask in sorted(masks.items())]


def quaver_rating(content, notes, dotnet, assembly):
    with TemporaryDirectory(prefix="maniahub-chart-") as directory:
        chart = Path(directory) / "chart.osu"
        chart.write_bytes(content)
        result = subprocess.run([dotnet, str(assembly), str(chart), "98"],
                                capture_output=True, text=True, timeout=30, check=True)
    output = json.loads(result.stdout)
    converted = sorted((tuple(note) for note in output["notes"]),
                       key=lambda note: (note[0], note[1]))
    if converted != notes:
        raise ValueError("Quaver conversion changed the chart's lane timing or hold ends.")
    return output["rating"]


def etterna_rating(notes):
    from minacalc import MinaCalcError, calc_at_rate

    try:
        return calc_at_rate(mina_rows(notes), rate=1.0, goal=0.93, keys=4, mode="ssr").overall
    except MinaCalcError as error:
        raise ValueError("MinaCalc could not evaluate this chart.") from error


def calculate(db, args):
    if not args.quaver_dll and not args.etterna:
        raise ValueError("Select --quaver-dll and/or --etterna.")
    chart = db.execute("SELECT * FROM osu_charts WHERE beatmap_id = ?",
                       (args.beatmap_id,)).fetchone()
    if chart is None:
        raise ValueError("Import a profile with this native 4K chart first.")
    if sha256(chart["content"]).hexdigest() != chart["sha256"]:
        raise ValueError("The cached chart does not match its stored hash.")
    notes = mania_notes(chart["content"])
    results = []
    if args.quaver_dll:
        results.append(("quaver", 0.98, QUAVER_VERSION,
                        quaver_rating(chart["content"], notes, args.dotnet, args.quaver_dll)))
    if args.etterna:
        results.append(("etterna", 0.93, ETTERNA_VERSION, etterna_rating(notes)))
    with db:
        for target, goal, version, value in results:
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{target} returned an invalid rating.")
            db.execute("""
                INSERT INTO projections (chart_sha256, target, rate, goal, calculator_version,
                                         conversion_version, rating)
                VALUES (?, ?, 1.0, ?, ?, ?, ?)
                ON CONFLICT DO UPDATE SET rating = excluded.rating
            """, (chart["sha256"], target, goal, version, CONVERSION_VERSION, value))
    for target, _, _, value in results:
        print(f"{target}: {value:.2f} at {ASSUMPTIONS[target]} and 1.00x")
