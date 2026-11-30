"""Estimate Etterna SSR for native 4K osu!mania top plays."""

import ctypes
from functools import cache
import math
import os
from pathlib import Path

from accuracy import OSU_JUDGEMENTS


VERSION = "Etterna 0.72.3 / MinaCalc v505 / osu!mania timing model 1"
LIBRARY = Path(__file__).resolve().parent / "data/calculators/libmaniahub-mina0723.so"
SKILLSETS = ("overall", "stream", "jumpstream", "handstream", "stamina",
             "jackspeed", "chordjack", "technical")


class SustainedVibro(ValueError):
    """The chart is ineligible for this projection."""


def timing_windows(content, classic):
    section = ""
    for line in content.decode("utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line
        elif section == "[Difficulty]" and line.startswith("OverallDifficulty:"):
            od = float(line.split(":", 1)[1])
            if not math.isfinite(od):
                break
            od = min(10, max(0, od))
            perfect = 16 if classic else (
                22.4 - 0.6 * od if od <= 5 else 19.4 - 1.1 * (od - 5))
            return (perfect, *(base - 3 * od for base in (64, 97, 127, 151)))
    raise ValueError("Missing chart overall difficulty.")


def wife_fraction(offset):
    # Etterna Wife3 at judge 4, normalized to its two-point maximum.
    if offset <= 5:
        return 1.0
    if offset <= 65:
        return math.erf((65 - offset) / 22.7)
    return -2.75 * min(1, (offset - 65) / 115)


def estimate_goal(content, statistics, mods):
    counts = [statistics.get(judgement, 0) for judgement in OSU_JUDGEMENTS]
    if (not all(type(count) is int and count >= 0 for count in counts)
            or not sum(counts) or not any(judgement in statistics for judgement in OSU_JUDGEMENTS)):
        raise ValueError("Missing recorded osu!mania judgements.")
    codes = {mod.get("acronym") if isinstance(mod, dict) else mod for mod in mods}
    windows = timing_windows(content, "CL" in codes and not codes & {"V2", "SV2"})

    # Fit an absolute timing-error distribution within the MAX and 300 windows.
    # Lower judgements use a uniform distribution within the observed buckets.
    max_window, great_window = windows[:2]
    ratio = counts[0] / (counts[0] + counts[1]) if counts[0] + counts[1] else 0.0
    low, high = 0.5, 1000.0
    for _ in range(24):
        sigma = (low + high) / 2
        predicted = math.erf(max_window / (math.sqrt(2) * sigma)) / math.erf(
            great_window / (math.sqrt(2) * sigma))
        if predicted > ratio:
            low = sigma
        else:
            high = sigma

    points = counts[-1] * -2.75
    for index, (start, end, count) in enumerate(zip((0, *windows), windows, counts)):
        if not count:
            continue
        offsets = [start + (end - start) * (part + 0.5) / 16 for part in range(16)]
        # Relative density avoids underflow when the fitted spread is very small.
        weights = [math.exp(-(offset**2 - offsets[0]**2) / (2 * high**2))
                   if index < 2 else 1 for offset in offsets]
        points += count * sum(wife_fraction(offset) * weight for offset, weight in zip(offsets, weights)) / sum(weights)
    return min(1.0, max(0.0, points / sum(counts)))


def adjust_vibro(notes, rate):
    """Thin localized rapid same-lane taps at the actual play rate."""
    lanes = [[] for _ in range(4)]
    for index, (_, lane, end) in enumerate(notes):
        lanes[lane].append((index, end))

    bursts = []
    for lane in lanes:
        run = []
        for index, end in lane:
            if run and (end is not None or notes[index][0] - notes[run[-1]][0] > 85 * rate):
                if len(run) >= 12:
                    bursts.append(run)
                run = []
            if end is None:
                run.append(index)
        if len(run) >= 12:
            bursts.append(run)

    intervals = sorted((notes[run[0]][0], notes[run[-1]][0]) for run in bursts)
    covered = 0
    left = right = 0
    for start, end in intervals:
        if start > right:
            covered += right - left
            left = start
        right = max(right, end)
        if right - left >= 10_000 * rate:
            raise SustainedVibro("Sustained vibro chart.")
    covered += right - left
    if covered and covered >= 0.35 * (notes[-1][0] - notes[0][0]):
        raise SustainedVibro("Sustained vibro chart.")
    removed = {index for run in bursts for index in run[1::2]}
    return [note for index, note in enumerate(notes) if index not in removed]


class NoteRow(ctypes.Structure):
    _fields_ = [("notes", ctypes.c_uint), ("seconds", ctypes.c_float)]


@cache
def calculator():
    library = ctypes.CDLL(os.environ.get("MANIAHUB_MINA0723") or str(LIBRARY))
    library.maniahub_mina_version.restype = ctypes.c_int
    if library.maniahub_mina_version() != 505:
        raise ValueError("Expected the MinaCalc v505 adapter.")
    calculate = library.maniahub_mina_ssr
    calculate.argtypes = [ctypes.POINTER(NoteRow), ctypes.c_size_t, ctypes.c_float,
                          ctypes.c_float, ctypes.POINTER(ctypes.c_float)]
    calculate.restype = ctypes.c_int
    return calculate


def skillsets(rows, rate, goal):
    if len(rows) < 2:
        raise ValueError("Expected at least two note rows for MinaCalc.")
    notes = (NoteRow * len(rows))(*[NoteRow(mask, seconds - rows[0][1]) for mask, seconds in rows])
    ratings = (ctypes.c_float * len(SKILLSETS))()
    if calculator()(notes, len(notes), rate, goal, ratings):
        raise ValueError("MinaCalc 0.72.3 could not evaluate this chart.")
    if any(not math.isfinite(value) or value < 0 for value in ratings):
        raise ValueError("MinaCalc 0.72.3 returned invalid skillset ratings.")
    return dict(zip(SKILLSETS, ratings))
