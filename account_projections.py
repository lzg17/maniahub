"""Estimate profile ratings from the imported chart pool."""

from math import erfc, fsum

from etterna_local import SKILLSETS


METRIC_BY_GAME = {"osu": "pp", "quaver": "quaver", "etterna": "etterna"}


def supported_rating(play, metric):
    return metric not in play.get("projected", {}) or metric in play.get("estimate_details", {})


def chart_bests(plays, metric):
    values = {}
    for play in plays:
        rating = play["ratings"].get(metric)
        if rating is not None and supported_rating(play, metric):
            key = play["chart_identity"]
            values[key] = max(values.get(key, 0), rating)
    return sorted(values.values(), reverse=True)


def weighted_total(values):
    return fsum(value * 0.95 ** index for index, value in enumerate(values))


def etterna_aggregate(values):
    if not values:
        return 0.0
    rating, resolution = 0.0, 10.24
    for _ in range(11):
        while True:
            rating += resolution
            total = fsum(max(0.0, 2 / erfc(0.1 * (value - rating)) - 2) for value in values)
            if total <= 2 ** (rating * 0.1):
                break
        rating -= resolution
        resolution /= 2
    return min(100, (rating + resolution * 2) * 1.05)


def etterna_overall(plays):
    best_by_rate = {}
    for play in plays:
        if play["skillsets"] is None or not supported_rating(play, "etterna"):
            continue
        key = (play["chart_identity"], play["rate"])
        current = best_by_rate.get(key)
        if current is None or play["ratings"]["etterna"] > current["ratings"]["etterna"]:
            best_by_rate[key] = play
    chart_plays = {}
    for (identity, _), play in best_by_rate.items():
        chart_plays.setdefault(identity, []).append(play)
    chosen = [
        play for group in chart_plays.values()
        for play in sorted(group, key=lambda item: item["ratings"]["etterna"], reverse=True)[:2]
    ]
    if not chosen:
        return None
    return fsum(etterna_aggregate([play["skillsets"][key] for play in chosen])
                for key in SKILLSETS) / len(SKILLSETS)


def account_estimates(plays, official):
    results = {}
    for game, metric in METRIC_BY_GAME.items():
        native_plays = [play for play in plays if play["game"] == game]
        if game == "etterna":
            rating = etterna_overall(plays)
            count = sum(play["skillsets"] is not None and supported_rating(play, "etterna") for play in plays)
            basis = "Imported skillsets"
        else:
            pooled = chart_bests(plays, metric)
            native = chart_bests(native_plays, metric)
            rating = weighted_total(pooled) if pooled else None
            official_rating, _ = official.get(game, (None, None))
            basis = "Imported plays"
            if rating is not None and official_rating is not None and (native or official_rating == 0):
                rating = official_rating + max(0.0, rating - weighted_total(native))
                basis = "Official total plus modeled gain"
            count = len(pooled)
        if rating is not None:
            results[game] = (round(rating, 2), count, basis)
    return results


def rank_bounds(rating, samples):
    """Bound the estimate by observed ranks above and below the rating."""
    faster = [rank for rank, value in samples if value > rating]
    lower = [rank for rank, value in samples if value <= rating]
    first = max(faster, default=0) + 1
    last = min(lower, default=None)
    return (first, last) if (last is None or first <= last) else (1, None)
