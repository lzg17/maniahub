"""Run the native Quaver and MinaCalc calculators for cached mania charts."""

from collections import defaultdict
from contextvars import ContextVar
from functools import lru_cache
from hashlib import sha256
import json
import math
import os
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

import osu_etterna


QUAVER_VERSION = "Quaver.API 14f39cc9331d025470aa153a96fa33c130fe8e15"
ETTERNA_VERSION = "MinaCalc v527 / minacalc-rs 99a9d6a2995e57f9e134b2175aecc337fbb80efd"
OSU_VERSION = "rosu-pp 4.0.1"
VERSIONS = {"quaver": QUAVER_VERSION, "etterna": ETTERNA_VERSION, "pp": OSU_VERSION}
CALCULATORS = Path(__file__).resolve().parent / "data/calculators"
SPEEDS = {"DT": 1.5, "NC": 1.5, "HT": 0.75, "DC": 0.75}
COSMETIC_MODS = {"CL", "HD", "FI", "FL", "BL", "NF"}
QUAVER_SPEEDS = {
    **dict(zip(range(1, 16), (.5, .6, .7, .8, .9, 1.1, 1.2, 1.3, 1.4,
                             1.5, 1.6, 1.7, 1.8, 1.9, 2))),
    **dict(zip(range(24, 29), (.55, .65, .75, .85, .95))),
    **dict(zip(range(33, 43), (1.05, 1.15, 1.25, 1.35, 1.45, 1.55, 1.65, 1.75, 1.85, 1.95))),
}
QUAVER_NON_CHART_FLAGS = sum(1 << bit for bit in (0, 16, 17, 18, 20, 21, 44))

comparison_deadline = ContextVar("comparison_deadline", default=None)


def comparison_timeout(default):
    deadline = comparison_deadline.get()
    if deadline is None:
        return default
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("The comparison request timed out.")
    return min(default, remaining)


def quaver_score_rate(modifiers):
    if modifiers in (-1, 0):
        return 1.0
    flags = modifiers & ~QUAVER_NON_CHART_FLAGS
    if flags == 0:
        return 1.0
    if flags.bit_count() != 1:
        return None
    return QUAVER_SPEEDS.get(flags.bit_length() - 1)


def score_rate(mods):
    rate = None
    for mod in mods:
        acronym = mod.get("acronym") if isinstance(mod, dict) else mod
        if acronym in COSMETIC_MODS:
            continue
        if acronym not in SPEEDS or rate is not None:
            return None
        settings = (mod.get("settings") or {}) if isinstance(mod, dict) else {}
        rate = settings.get("speed_change", SPEEDS[acronym])
        if not isinstance(rate, (int, float)) or not math.isfinite(rate) or not 0.5 <= rate <= 2:
            return None
    return float(rate) if rate is not None else 1.0


def mania_notes(content, keys=4):
    """Return native events as (time in ms, zero-based lane, hold end or None)."""
    if keys not in (4, 7):
        raise ValueError("Expected a 4K or 7K chart.")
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
            notes.append((time, min(keys - 1, max(0, x * keys // 512)), end))
    if settings.get("Mode") != "3" or float(settings.get("CircleSize", "0")) != keys or not notes:
        raise ValueError(f"Expected a nonempty native {keys}K osu!mania chart.")
    return sorted(notes, key=lambda note: (note[0], note[1]))


def mina_rows(notes):
    masks = defaultdict(int)
    for time, lane, _ in notes:
        masks[time] |= 1 << lane
    return [(mask, time / 1000) for time, mask in sorted(masks.items())]


def chart_layout(notes, keys):
    start = min(note[0] for note in notes)

    def relative(time):
        value = round(time - start, 6)
        return int(value) if value == int(value) else value

    normalized = sorted(
        (relative(time), int(lane), -1 if end is None else relative(end))
        for time, lane, end in notes
    )
    return sha256(json.dumps([keys, normalized], separators=(",", ":")).encode()).hexdigest()


def run_quaver(content, extension, rate, dotnet=None, assembly=None, *, accuracy=None):
    bundled_dotnet = CALCULATORS / "dotnet/dotnet"
    dotnet = dotnet or os.getenv("MANIAHUB_DOTNET") or (bundled_dotnet if bundled_dotnet.is_file() else "dotnet")
    assembly = assembly or os.getenv("MANIAHUB_QUAVER_DLL") or CALCULATORS / "quaver/QuaverCalculator.dll"
    with TemporaryDirectory(prefix="maniahub-chart-") as directory:
        chart = Path(directory) / f"chart.{extension}"
        chart.write_bytes(content)
        percent = "0" if accuracy is None else str(accuracy * 100)
        result = subprocess.run([dotnet, str(assembly), str(chart), percent, str(rate)],
                                capture_output=True, text=True, timeout=comparison_timeout(30), check=True)
    return json.loads(result.stdout)


def quaver_rating(content, notes, dotnet, assembly, rate, *, accuracy):
    output = run_quaver(content, "osu", rate, dotnet, assembly, accuracy=accuracy)
    converted = sorted((tuple(note) for note in output["notes"]),
                       key=lambda note: (note[0], note[1]))
    if converted != notes:
        raise ValueError("Quaver conversion changed the chart's lane timing or hold ends.")
    return output["rating"]


def osu_chart_from_notes(notes, keys):
    lines = [
        "osu file format v14", "", "[General]", "Mode: 3", "",
        "[Difficulty]", f"CircleSize:{keys}", "OverallDifficulty:8", "HPDrainRate:5",
        "", "[TimingPoints]", "0,500,4,2,1,100,1,0", "", "[HitObjects]",
    ]
    for time, lane, end in notes:
        if int(time) != time or (end is not None and int(end) != end):
            raise ValueError("osu! conversion requires integer chart timestamps.")
        x = (2 * int(lane) + 1) * 512 // (2 * keys)
        if end is None:
            lines.append(f"{x},192,{int(time)},1,0,0:0:0:0:")
        else:
            lines.append(f"{x},192,{int(time)},128,0,{int(end)}:0:0:0:0:")
    return "\n".join(lines).encode()


def osu_rating(notes, rate, keys, judgements):
    executable = os.getenv("MANIAHUB_OSU_CALCULATOR") or CALCULATORS / "maniahub-osu"
    with TemporaryDirectory(prefix="maniahub-chart-") as directory:
        chart = Path(directory) / "chart.osu"
        content = osu_chart_from_notes(notes, keys)
        if mania_notes(content, keys) != sorted((tuple(note) for note in notes), key=lambda note: note[:2]):
            raise ValueError("osu! conversion changed the chart's lane timing or hold ends.")
        chart.write_bytes(content)
        command = [executable, str(chart), str(rate), ",".join(map(str, judgements))]
        result = subprocess.run(command,
                                capture_output=True, text=True, timeout=comparison_timeout(30), check=True)
    return float(result.stdout)


def etterna_skillsets(notes, rate, keys, accuracy):
    bindings = CALCULATORS / "mina"
    if bindings.is_dir():
        os.environ.setdefault("MINACALC_LIBRARY_PATH", str(bindings / "libminacalc_bindings.so"))
        if str(bindings) not in sys.path:
            sys.path.insert(0, str(bindings))
    from minacalc import MinaCalcError, calc_at_rate

    try:
        return asdict(calc_at_rate(mina_rows(notes), rate=rate, goal=float(accuracy), keys=keys, mode="ssr"))
    except MinaCalcError as error:
        raise ValueError("MinaCalc could not evaluate this chart.") from error


@lru_cache(maxsize=512)
def cached_projection(target, version, content, notes, keys, rate, inputs):
    skillsets = None
    if target == "quaver":
        value = quaver_rating(content, list(notes), None, None, rate, accuracy=Decimal(json.loads(inputs)))
    elif target == "pp":
        judgements = json.loads(inputs)
        if sum(judgements) != len(notes) + sum(note[2] is not None for note in notes):
            raise ValueError("The recorded judgements do not match this chart.")
        value = osu_rating(notes, rate, keys, judgements)
    elif version == osu_etterna.VERSION:
        rows = mina_rows(osu_etterna.adjust_vibro(notes, rate))
        skillsets = osu_etterna.skillsets(rows, rate, float(json.loads(inputs)))
        value = skillsets["overall"]
    else:
        skillsets = etterna_skillsets(notes, rate, keys, Decimal(json.loads(inputs)))
        value = skillsets["overall"]
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"{target} returned an invalid rating.")
    return value, json.dumps(skillsets, allow_nan=False) if skillsets is not None else None


def recalculate_score(db, chart, keys, rate, provider, slug, score_id, target, accuracy,
                      *, load_notes, judgements=None, chart_library=False, version=None):
    if sha256(chart["content"]).hexdigest() != chart["sha256"]:
        raise ValueError("The cached chart does not match its stored hash.")
    if target == "pp" and judgements is None:
        raise ValueError("Recorded judgement counts are required to calculate osu!mania PP.")
    inputs = json.dumps(judgements if target == "pp" else str(accuracy))
    version = version or VERSIONS[target]
    address = (slug, provider, score_id, target, chart["sha256"], rate, inputs, version)
    saved = db.execute("""
        SELECT rating FROM score_recalculations
        WHERE profile_slug = ? AND provider = ? AND score_id = ? AND target = ?
            AND chart_sha256 = ? AND rate = ? AND input = ? AND calculator_version = ?
    """, address).fetchone()
    layout = db.execute("SELECT 1 FROM chart_layouts WHERE chart_sha256 = ?", (chart["sha256"],)).fetchone()
    if saved is not None and layout:
        return saved["rating"]
    if chart_library:
        previous = db.execute("""
            SELECT r.rating, r.skillsets, l.layout_sha256
            FROM library.score_recalculations r
            JOIN library.chart_layouts l USING (chart_sha256)
            WHERE r.provider = ? AND r.score_id = ? AND r.target = ?
                AND r.chart_sha256 = ? AND r.rate = ? AND r.input = ? AND r.calculator_version = ?
            LIMIT 1
        """, address[1:]).fetchone()
        if previous is not None:
            with db:
                db.execute("INSERT OR IGNORE INTO chart_layouts VALUES (?, ?)",
                           (chart["sha256"], previous["layout_sha256"]))
                db.execute("INSERT OR REPLACE INTO score_recalculations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                           (*address, previous["rating"], previous["skillsets"]))
            return previous["rating"]
    notes = tuple(tuple(note) for note in load_notes())
    value, skillsets = cached_projection(target, version, chart["content"] if target == "quaver" else None,
                                         notes, keys, rate, inputs)
    with db:
        if not layout:
            db.execute("INSERT OR IGNORE INTO chart_layouts VALUES (?, ?)",
                       (chart["sha256"], chart_layout(notes, keys)))
        db.execute("INSERT OR REPLACE INTO score_recalculations VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (*address, value, skillsets))
    return value


def calculate(db, args):
    targets = [target for target, enabled in (("quaver", args.quaver_dll), ("etterna", args.etterna)) if enabled]
    if not targets:
        raise ValueError("Select --quaver-dll and/or --etterna.")
    chart = db.execute("SELECT * FROM osu_charts WHERE beatmap_id = ?", (args.beatmap_id,)).fetchone()
    if chart is None:
        raise ValueError("Import a profile with this native 4K or 7K chart first.")
    notes = mania_notes(chart["content"], args.keys)
    for target in targets:
        value = (quaver_rating(chart["content"], notes, args.dotnet, args.quaver_dll, args.rate,
                               accuracy=args.accuracy / 100) if target == "quaver"
                 else etterna_skillsets(notes, args.rate, args.keys, args.accuracy / 100)["overall"])
        print(f"{target}: {value:.2f} at {args.accuracy}% and {args.rate:.2f}x")
