"""Fit a reference model from the public 4K scores in a ManiaHub database."""

import argparse
from contextlib import closing
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
from statistics import quantiles


def fit(points):
    xs = [math.log1p(ssr) for _, ssr, _ in points]
    ys = [math.log1p(rating) for _, _, rating in points]
    xbar, ybar = sum(xs) / len(xs), sum(ys) / len(ys)
    slope = sum((x - xbar) * (y - ybar) for x, y in zip(xs, ys)) / sum((x - xbar)**2 for x in xs)
    return ybar - slope * xbar, slope


def calibrate(points):
    if len(points) < 30:
        raise ValueError("At least 30 public 4K chart examples are needed.")
    folds = [int(sha256(chart.encode()).hexdigest(), 16) % 5 for chart, _, _ in points]
    residuals = []
    for fold in range(5):
        intercept, slope = fit([point for point, group in zip(points, folds) if group != fold])
        residuals.extend(math.log1p(rating) - intercept - slope * math.log1p(ssr)
                         for (_, ssr, rating), group in zip(points, folds) if group == fold)
    offset = quantiles(residuals, n=10, method="inclusive")
    intercept, slope = fit(points)
    ssrs = [ssr for _, ssr, _ in points]
    return {"samples": len(points), "ssr": [min(ssrs), max(ssrs)],
            "fit": [intercept, slope], "residual": [offset[0], offset[-1]]}


def public_pairs(db):
    return db.execute("""
        SELECT e.chart_sha256, e.rating, s.pp, q.rating
        FROM osu_scores s
        JOIN score_recalculations e USING (profile_slug, score_id)
        JOIN score_recalculations q ON q.profile_slug = e.profile_slug
            AND q.score_id = e.score_id AND q.provider = e.provider AND q.chart_sha256 = e.chart_sha256
            AND q.rate = e.rate
        WHERE s.key_count = 4 AND e.provider = 'osu' AND e.target = 'etterna' AND q.target = 'quaver'
            AND e.calculator_version LIKE 'MinaCalc v527 %' AND s.pp > 0
        UNION ALL
        SELECT e.chart_sha256, e.rating, p.rating, s.rating
        FROM quaver_scores s
        JOIN score_recalculations e USING (profile_slug, score_id)
        JOIN score_recalculations p ON p.profile_slug = e.profile_slug
            AND p.score_id = e.score_id AND p.provider = e.provider AND p.chart_sha256 = e.chart_sha256
            AND p.rate = e.rate
        WHERE s.key_count = 4 AND e.provider = 'quaver' AND e.target = 'etterna' AND p.target = 'pp'
            AND e.calculator_version LIKE 'MinaCalc v527 %' AND s.rating > 0 AND p.rating > 0
        ORDER BY 1, 2, 3, 4
    """)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = public_pairs(db).fetchall()
    print(json.dumps({
        "pp": calibrate([(chart, ssr, pp) for chart, ssr, pp, _ in rows]),
        "quaver": calibrate([(chart, ssr, quaver) for chart, ssr, _, quaver in rows]),
    }, indent=2))
