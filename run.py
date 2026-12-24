"""Reproduce the nyc-ems-calibration analysis from the archived inputs."""

import json
from pathlib import Path
import pandas as pd
import numpy as np
from scipy.special import logit, expit
from scipy.optimize import brentq
from forecast import fit, predict, evaluate, comparison

ROOT = Path(__file__).resolve().parent
SRC = ROOT
OUT = ROOT / "results"


def write(df, filename):
    df.to_csv(OUT / filename, index=False, float_format="%.9f")


def ems():
    df = pd.read_csv(SRC / "ems_counts.csv.gz")
    config = json.loads((SRC / "ems_settings.json").read_text())
    scores, folds, curves, probe, _ = comparison(df, config)
    for name, t in dict(
        temporal_scores=scores,
        held_boroughs=folds,
        calibration=curves,
        load_curve=probe,
    ).items():
        write(t, name + ".csv")
    train, cal, test = df[df.yr <= 2023], df[df.yr == 2024], df[df.yr == 2025]
    beta = fit(train, "spline_load", config)

    def score(rows):
        return predict(rows, "spline_load", beta, config)

    z = logit(score(cal))
    offset = brentq(
        lambda k: (cal.n * expit(z + k)).sum() - cal.slow_count.sum(), -10, 10
    )
    rows = []
    for name, part in [("CITY", test), *list(test.groupby("borough", sort=True))]:
        original = score(part)
        adjusted = expit(logit(original) + offset)
        for label, p in [("original", original), ("intercept_2024", adjusted)]:
            metrics = evaluate(part, p)
            rows.append(
                {
                    "place": name,
                    "model": label,
                    **metrics,
                    "gap_pp": 100 * (metrics["observed"] - metrics["predicted"]),
                }
            )
    assert abs(rows[0]["auroc"] - rows[1]["auroc"]) < 1e-10
    assert round(rows[0]["brier"], 5) == 0.18049 and rows[0]["n"] == 1495455
    write(pd.DataFrame(rows), "EMS_temporal_recalibration.csv")
    return {"offset": offset, "city": rows[:2], "borough": rows[2:]}


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    result = ems()
    (OUT / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
