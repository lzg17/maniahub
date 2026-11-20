"""Estimate target judgements from Etterna timing evidence."""

from bisect import bisect_left
from math import erf, floor, isfinite, nextafter


MODEL_VERSION = "etterna-score-inputs-v2"
WINDOWS = (22.5, 45, 90, 135, 180)
TARGETS = {
    "pp": ((16.1, 40.0, 73.0, 103.0, 127.0), (32, 30, 20, 10, 5, 0)),
    "quaver": ((18, 43, 76, 106, 127), (100, 98.25, 65, 25, -100, -50)),
}


def wife_points(ms, scale):
    zero = 65 * scale ** .75
    end = 180 * scale
    if ms <= 5 * scale:
        return 2.0
    if ms <= zero:
        return 2 * erf((zero - ms) / (22.7 * scale ** .75))
    if ms <= end:
        return -5.5 * (ms - zero) / (end - zero)
    return -5.5


def tap_points(evidence, heads, holds):
    taps = evidence["taps"]
    if sum(taps) != heads or sum(evidence["holds"]) != holds:
        raise ValueError("Etterna judgement counts do not match the chart.")
    _, dropped, missed = evidence["holds"]
    return 2 * heads * evidence["wife"] + 5.5 * taps[-1] + 4.5 * (dropped + missed) + 7 * evidence["mines"]


def bin_points(low, high, scale, windows):
    endpoints = [low, high]
    for boundary in windows:
        if low <= boundary <= high:
            endpoints.append(boundary)
            if boundary < high:
                endpoints.append(nextafter(boundary, high))
    return [(wife_points(ms, scale), bisect_left(windows, ms)) for ms in endpoints]


def envelope(points, weights, direction):
    by_points = {}
    for wife, judgement in points:
        cost = direction * weights[judgement]
        if wife not in by_points or cost < by_points[wife][0]:
            by_points[wife] = (cost, judgement)
    hull = []
    for wife, (cost, judgement) in sorted(by_points.items()):
        while len(hull) > 1:
            left, right = hull[-2:]
            if (right[1] - left[1]) * (wife - right[0]) < (cost - right[1]) * (right[0] - left[0]):
                break
            hull.pop()
        hull.append((wife, cost, judgement))
    return hull


def fit_histogram(bins, weights, points, direction):
    hist = [0.0] * 6
    segments = []
    allowance = points
    for count, choices in bins:
        hull = envelope(choices, weights, direction)
        hist[hull[0][2]] += count
        allowance -= hull[0][0] * count
        for (x0, y0, from_j), (x1, y1, to_j) in zip(hull, hull[1:]):
            segments.append(((y1 - y0) / (x1 - x0), (x1 - x0) * count, x1 - x0, from_j, to_j))
    capacity = sum(segment[1] for segment in segments)
    if not -.1 <= allowance <= capacity + .1:
        raise ValueError("Wife accuracy is inconsistent with the saved judgement buckets.")
    remaining = min(capacity, max(0, allowance))
    for _, capacity, width, from_j, to_j in sorted(segments):
        used = min(remaining, capacity)
        hist[from_j] -= used / width
        hist[to_j] += used / width
        remaining -= used
    return hist


def as_counts(hist):
    parts = [floor(max(0, value)) for value in hist]
    missing = round(sum(hist)) - sum(parts)
    order = sorted(range(len(hist)), key=lambda i: hist[i] - parts[i], reverse=True)
    for i in order[:missing]:
        parts[i] += 1
    return parts


def target_histograms(evidence, heads, holds, replay=None):
    points = tap_points(evidence, heads, holds)
    taps = evidence["taps"]
    held, dropped, missed = evidence["holds"]
    results = {}
    for target, (windows, weights) in TARGETS.items():
        if replay is not None:
            histograms = [replay[target]]
        else:
            scale = evidence["scale"]
            edges = (0, *(window * scale for window in WINDOWS))
            bins = [(count, bin_points(low if not i else nextafter(low, high), high, scale, windows))
                    for i, (count, low, high) in enumerate(zip(taps, edges, edges[1:])) if count]
            histograms = [as_counts(fit_histogram(bins, weights, points, direction))
                          for direction in (1, -1)]
        counts = []
        for data in histograms:
            hist = list(data)
            hist[0] += held
            hist[3 if target == "quaver" else 5] += dropped
            hist[5] += taps[-1] + missed
            counts.append(hist)
        results[target] = counts
    return results


def replay_judgements(content, evidence, keys):
    counts = {target: [0] * 6 for target in TARGETS}
    observed = 0
    points = 0.0
    for line in content.decode("utf-8-sig").splitlines():
        parts = line.split()
        if not parts or parts[0] == "H":
            continue
        if len(parts) not in (3, 4):
            raise ValueError("Choose a full Etterna ReplaysV2 file.")
        row, seconds, lane = int(parts[0]), float(parts[1]), int(parts[2])
        kind = int(parts[3]) if len(parts) == 4 else 1
        if row < 0 or not 0 <= lane < keys or not isfinite(seconds):
            raise ValueError("Invalid Etterna replay event.")
        if kind not in (1, 2) or abs(seconds) >= .999:
            continue
        ms = abs(seconds) * 1000
        observed += 1
        points += wife_points(ms, evidence["scale"])
        for target, (windows, _) in TARGETS.items():
            counts[target][bisect_left(windows, ms)] += 1
    expected = sum(evidence["taps"][:-1])
    reference = tap_points(evidence, sum(evidence["taps"]), sum(evidence["holds"]))
    if observed != expected or abs(points - reference) > max(.25, expected * .01):
        raise ValueError("Replay timing does not match the imported score judgements.")
    return counts
