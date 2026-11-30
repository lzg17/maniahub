"""Look up rating thresholds using a bounded number of public leaderboard pages."""

import json
from urllib.error import URLError
from urllib.parse import urlencode

from account_projections import rank_bounds


def rank_sample(game, keys, rating, request, token, official):
    if game == "etterna" and keys != 4:
        return None

    etterna_pages = None

    def fetch(page, country=None):
        nonlocal etterna_pages
        if game == "osu":
            params = {"variant": f"{keys}k", "cursor[page]": page}
            if country:
                params["country"] = country
            query = urlencode(params)
            payload = json.loads(request(f"/api/v2/rankings/mania/performance?{query}", token=token))
            return [(row["global_rank"], row["pp"]) for row in payload["ranking"]
                    if row.get("global_rank") and row.get("pp") is not None]
        if game == "quaver":
            mode = 1 if keys == 4 else 2
            origin = "https://api.quavergame.com"
            payload = json.loads(request(f"/v2/leaderboard/global?mode={mode}&page={page - 1}", origin=origin))
            values = [row[f"stats_keys{keys}"] for row in payload["users"] if row.get(f"stats_keys{keys}")]
            return [(value["ranks"]["global"], value["overall_performance_rating"])
                    for value in values if value.get("ranks", {}).get("global")]
        payload = json.loads(request(f"/api/leaderboards/global?page={page}", origin="https://api.etternaonline.com"))
        etterna_pages = payload["meta"].get("last_page")
        first = payload["meta"].get("from") or 1
        return [(rank, float(row["overall"])) for rank, row in enumerate(payload["data"], first)]

    native_value, native_rank = official.get(game, (None, None))
    if native_rank and native_value is not None and round(native_value, 2) == rating:
        return native_rank, native_rank
    samples = [(native_rank, native_value)] if native_rank and native_value is not None else []
    def search(limit, country=None, budget=15):
        low = 1
        for _ in range(budget):
            if low > limit:
                break
            page = (low + limit) // 2
            rows = fetch(page, country)
            if not rows:
                limit = page - 1
                continue
            samples.extend(rows)
            if rating > rows[0][1]:
                limit = page - 1
            elif rating < rows[-1][1]:
                low = page + 1
            else:
                break

    try:
        if game == "etterna":
            samples.extend(fetch(1))
        limit = etterna_pages or (
            200 if game == "osu" else (max(200, (native_rank + 49) // 50) if native_rank else 200)
        )
        search(limit)
        if game == "osu":
            for country in ("US", "KR"):
                first, last = rank_bounds(rating, samples)
                if last is not None and last - first <= 10:
                    break
                search(200, country, budget=8)
    except (TimeoutError, URLError):
        if not samples:
            raise
    if not samples:
        return None
    bounds = rank_bounds(rating, samples)
    if bounds == (1, None):
        above = min((sample for sample in samples if sample[1] > rating),
                    key=lambda sample: sample[1], default=None)
        below = max((sample for sample in samples if sample[1] <= rating),
                    key=lambda sample: sample[1], default=None)
        if above and below:
            return min(above[0], below[0]), max(above[0], below[0])
    return bounds
