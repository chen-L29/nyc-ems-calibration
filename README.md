# Calibrating NYC emergency response predictions

Can one citywide adjustment correct a model that underestimates long response times? In 2025, it narrowed the average shortfall from **12.57 to 4.19 percentage points**. On Staten Island the same adjustment pushed a nearly accurate estimate 8.37 points above the observed rate.

![Observed minus predicted share of responses over 15 minutes in the city and all five boroughs](comparison.png)

Positive gaps indicate underprediction. Each row uses the same citywide model. [Full results](EMS_temporal_recalibration.csv) include counts, Brier scores, log loss and AUROC.

## What changed

The outcome is a recorded incident response time above 900 seconds. This is an analytical threshold. The analysis includes valid responses between 1 and 86,400 seconds in the five boroughs with a known prior hour of citywide demand.

1. Fit a grouped binomial logistic model on 7,305,013 responses from 2019–2023. Predictors include six-hour shift, weekend, initial severity and prior-hour citywide volume. Changes in slope at 120, 180 and 240 incidents allow a nonlinear load effect.
2. Use 2024 to compare four models by Brier score. For the selected model, solve for a single log-odds offset that matches the observed 2024 count. The fitted offset is +0.656.
3. Apply both versions to 1,495,455 responses in 2025, including 401,617 above 15 minutes. Check the overall rate and each borough separately.

| 2025 measure | Original | Adjusted |
|---|---:|---:|
| Mean predicted rate | 14.28% | 22.67% |
| Observed rate | 26.86% | 26.86% |
| Brier score | 0.18049 | 0.16069 |
| AUROC | 0.78345 | 0.78345 |

A common offset preserves the ordering of predicted risks. The Brier score improves overall while local errors can worsen. The recalibration question arose after reviewing 2025 outcomes, so this comparison is exploratory.

## Reproduce the analysis

From the repository root with Python 3.12, run the following commands in a fresh environment.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

[run.py](run.py) works offline after installation. It writes new tables and a summary to `results/`, leaving the reference files intact.

[forecast.py](forecast.py) also runs a separate geographic check, fitting on other boroughs through 2024 and scoring each omitted borough in 2025. See `results/held_boroughs.csv` for those different fits.

On Apple Silicon, if NumPy reports matrix multiplication warnings, use the OpenBLAS build of the same version in your Python 3.12 environment.

```bash
python -m pip install --target blas --no-deps --only-binary=:all: \
    --platform macosx_11_0_arm64 numpy==2.2.6
export PYTHONPATH="$PWD/blas"
export OPENBLAS_NUM_THREADS=1
```

## Data

The included [grouped counts](ems_counts.csv.gz) come from the City of New York’s [EMS Incident Dispatch Data](https://data.cityofnewyork.us/Public-Safety/EMS-Incident-Dispatch-Data/76xm-jjuj), 2019–2025. Only counts by model inputs, year and borough are distributed.

To build a fresh extract, use `python fetch.py --source-dir cache` with curl installed, then `python aggregate.py`. The [scope query](01_scope.sql) counts arrivals in the previous complete clock hour. The [aggregation query](02_scorecards.sql) forms grouped event counts. New downloads may reflect revisions. Compare `results/ems_counts.csv.gz` with the archived input before using a newer snapshot.
