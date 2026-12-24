"""Fit grouped binomial models and test in a future year and unseen boroughs."""

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

MODELS = ("prevalence", "calendar_case", "linear_load", "spline_load")


def design(data, model, knots):
    columns = [np.ones(len(data))]
    if model == "prevalence":
        return np.column_stack(columns)
    shift = data["shift"].to_numpy()
    acuity = data["acuity"].to_numpy()
    columns.extend(shift == k for k in (1, 2, 3))
    columns.append(data["weekend"].to_numpy())
    columns.extend(acuity == a for a in ("4-5", "6-8", "other"))
    load = data["prior_city_load"].to_numpy(dtype=float)
    if model in ("linear_load", "spline_load"):
        columns.append((load - 180) / 100)
    if model == "spline_load":
        columns.extend(np.maximum(load - k, 0) / 100 for k in knots)
    return np.column_stack(columns).astype(float)


def fit(rows, model, config):
    x = design(rows, model, config["load_knots"])
    n = rows.n.to_numpy(dtype=float)
    y = rows.slow_count.to_numpy(dtype=float)
    samples = n.sum()
    penalty = config["ridge"]

    def objective(beta):
        z = x @ beta
        v = (n * np.logaddexp(0, z) - y * z).sum() / samples
        gradient = (x.T @ (n * expit(z) - y)) / samples
        shrink = np.r_[0, beta[1:]]
        return v + 0.5 * penalty * (shrink @ shrink), gradient + penalty * shrink

    result = minimize(
        objective,
        np.zeros(x.shape[1]),
        jac=True,
        method="L-BFGS-B",
        options={"maxiter": 400, "gtol": 1e-9, "ftol": 1e-12},
    )
    if not result.success:
        raise RuntimeError(result.message)
    return result.x


def predict(rows, model, beta, config):
    return expit(design(rows, model, config["load_knots"]) @ beta)


def grouped_auroc(y, n, p):
    ordered = (
        pd.DataFrame({"p": p, "pos": y, "neg": n - y})
        .groupby("p", sort=True, as_index=False)[["pos", "neg"]]
        .sum()
    )
    rank = ordered.neg.cumsum() - 0.5 * ordered.neg
    return float((ordered.pos * rank).sum() / (y.sum() * (n - y).sum()))


def evaluate(rows, p):
    n = rows.n.to_numpy(dtype=float)
    y = rows.slow_count.to_numpy(dtype=float)
    den = n.sum()
    p = np.clip(p, 1e-12, 1 - 1e-12)
    return {
        "n": int(den),
        "slow_count": int(y.sum()),
        "observed": float(y.sum() / den),
        "predicted": float((n * p).sum() / den),
        "brier": float((n * p * p + y * (1 - 2 * p)).sum() / den),
        "log_loss": float(-(y * np.log(p) + (n - y) * np.log1p(-p)).sum() / den),
        "auroc": grouped_auroc(y, n, p),
    }


def binned(rows, p):
    h = pd.DataFrame(
        {
            "bin": np.minimum(np.floor(p * 10), 9).astype(int),
            "n": rows.n.to_numpy(),
            "success": rows.slow_count.to_numpy(),
            "p_scaled": p * rows.n.to_numpy(),
        }
    )
    sums = h.groupby("bin", as_index=False).sum()
    sums["predicted"] = sums.p_scaled / sums.n
    sums["observed"] = sums.success / sums.n
    return sums.drop(columns="p_scaled")


def comparison(frame, config):
    val_year, test_year = config["validation_year"], config["test_year"]
    train = frame[frame.yr.le(config["train_end"])]
    val = frame[frame.yr.eq(val_year)]
    test = frame[frame.yr.eq(test_year)]
    tests = {"validation": val, "temporal_test": test}
    score, curves = [], []
    fitted = {}
    for model in MODELS:
        fitted[model] = fit(train, model, config)
        for label, rows in tests.items():
            p = predict(rows, model, fitted[model], config)
            score.append(
                {
                    "split": label,
                    "model": model,
                    "train_n": int(train.n.sum()),
                    **evaluate(rows, p),
                }
            )
            curves.append(binned(rows, p).assign(model=model, split=label))
    score = pd.DataFrame(score)
    opts = score[score.split.eq("validation")].sort_values(["brier", "model"])
    selected = opts.iloc[0].model
    score["chosen_on_2024"] = score.model.eq(selected)

    # Fix the spline specification before this geography exercise; never
    # admit an omitted borough to fitting even in earlier years.
    folds = []
    for place in sorted(test.borough.unique()):
        ftrain = frame[(frame.yr < test_year) & frame.borough.ne(place)]
        ftest = test[test.borough.eq(place)]
        assert place not in ftrain.borough.unique() and ftrain.yr.max() < test_year
        for model in ("calendar_case", "spline_load"):
            p = predict(ftest, model, fit(ftrain, model, config), config)
            folds.append(
                {
                    "held_borough": place,
                    "model": model,
                    "train_n": int(ftrain.n.sum()),
                    "max_train_year": int(ftrain.yr.max()),
                    **evaluate(ftest, p),
                }
            )
    folds = pd.DataFrame(folds)
    folds["observed_minus_predicted_pp"] = 100 * (folds.observed - folds.predicted)

    # Fixed reference profile, only at exact load values observed in training.
    support = train.groupby("prior_city_load").n.sum().sort_index()
    lo, hi = support.index.min(), support.index.max()
    probe = pd.DataFrame(
        {
            "prior_city_load": support.index,
            "shift": 2,
            "weekday": True,
            "weekend": 0,
            "acuity": "4-5",
            "train_n_at_load": support.values,
        }
    )
    for model in ("linear_load", "spline_load"):
        probe[model] = predict(probe, model, fitted[model], config)
    return (
        score,
        folds,
        pd.concat(curves, ignore_index=True),
        probe,
        {
            "chosen": selected,
            "load_min": int(lo),
            "load_max": int(hi),
            "model_rows": len(frame),
        },
    )
