# Why did the bill change?

Two workloads spent considerably more than expected during December 7–20. The cause matters for the decision. Beacon Checkout handled more orders at a lower cost per order. Atlas Inference had a much larger increase in cost per unit, alongside an unexplained GPU deployment.

| Workload | 14-day baseline | Actual | Volume effect | Rate effect | Unit cost change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Atlas Inference | $47,721.66 | $120,441.15 | +$1,256.56 | +$71,462.93 | +145.91% |
| Beacon Checkout | $29,445.87 | $52,582.89 | +$26,512.86 | −$3,375.84 | −6.03% |
| Harbor Archive | $15,239.87 | $15,287.76 | −$20.81 | +$68.70 | +0.45% |

The numbers come from [synthetic hourly charges](../aegis/charges.py). Harbor Archive illustrates why the [decision rules](../aegis/snapshot.py) also use independent evidence. Its bill moved by just $47.89, yet an external reader gained access to restricted data.

## Forecast design

[The model](../aegis/forecast.py) receives 120 consecutive UTC days for a single workload. It validates the exact fields, canonical dates, nonnegative integer cents and positive integer units. Inputs must be smaller than 2⁵³ to preserve integer precision on conversion to float64. Revenue remains available for margin analysis. The forecast requires no future demand, revenue or incident labels.

One scikit-learn ridge fit estimates separate cost and unit coefficients for an intercept, elapsed weeks and seven weekday indicators. A fixed L2 penalty of 0.1 stabilizes the weekday coefficients on short histories. The Cholesky solver needs no random seed. Predictions are rounded to five decimal places to suppress numerical noise, then to the nearest cent or unit with ties to even. Costs have a floor of zero and units a floor of one.

For each forecast date, the model keeps the preceding 14 days out of training. The final **baseline** shows fitted values through December 6, followed by a frozen estimate of normal spend through December 20. The **30-day forecast** asks what happens if the current level persists. It multiplies the projected weekday pattern by the median actual-to-baseline ratio in the last seven observed days. A single spike has little influence on this median. If any reference day has zero baseline, the model adds the median difference instead. This scenario assumes no remediation or further changes.

## Time-ordered evaluation

Both historical forecasts use the same procedure as the final run. Training starts on August 23, 2026. The comparator repeats the last observed seven days for the entire horizon without updating from target dates.

| Run | Last training day | Week used for current level | 30-day target |
| --- | --- | --- | --- |
| First backtest | Sep 23 | Oct 1–7 | Oct 8 – Nov 6 |
| Second backtest | Oct 23 | Oct 31 – Nov 6 | Nov 7 – Dec 6 |
| Current scenario | Dec 6 | Dec 14–20 | Dec 21, 2026 – Jan 19, 2027 |

Across **720 pre-incident workload-days**, observed spend was $1,273,925.24. Total absolute error was **$8,439.42 for ridge** and **$14,841.51 for the seasonal comparator**. Dividing each by observed spend gives pooled weighted absolute percentage error (WAPE) of **0.6625%** and **1.1650%** respectively. Pooling uses the underlying cents before rounding. The API reports per-workload WAPE in basis points and guards an all-zero denominator with one cent.

| Workload | Ridge WAPE | Seasonal WAPE | Days in band, second backtest |
| --- | ---: | ---: | ---: |
| W01 | 0.66% | 0.98% | 29/30 |
| W02 | 0.71% | 1.24% | 28/30 |
| W03 | 0.72% | 1.18% | 29/30 |
| W04 | 0.63% | 1.30% | 30/30 |
| W05 | 0.64% | 0.94% | 26/30 |
| W06 | 0.64% | 1.09% | 27/30 |
| W07 | 0.64% | 1.38% | 28/30 |
| W08 | 0.71% | 1.45% | 29/30 |
| W09 | 0.59% | 1.16% | 23/30 |
| W10 | 0.63% | 1.08% | 30/30 |
| W11 | 0.77% | 1.16% | 25/30 |
| W12 | 0.73% | 1.39% | 30/30 |

### How much uncertainty do the bands capture?

For each workload, sort absolute daily forecast errors and choose rank `ceil(0.90 × (n + 1))`, counting from one. The radius has a one-cent minimum. It scales up with the current level multiplier and retains its historical floor when demand drops. Subtract and add this width to each daily forecast, clipping the lower bound at zero.

The coverage check used **only the first backtest** to set the radius (rank 28 of 30) before scoring the second. **334 of 360 days (92.8%)** fell inside the bands. W09 covered only 23 of 30. The final scenario uses both backtests (rank 55 of 60).

The 90% target applies to individual days. Serial correlation, the small sample and sudden regime changes limit its reliability. Summing daily bounds does not give a calibrated monthly interval. These synthetic histories have regular weekly patterns and gradual growth. Neither historical backtest measures accuracy after the injected incidents. On a perfectly repeating week the seasonal comparator can win, as the tests demonstrate.

## Reconcile the change to the cent

Let `C₀, U₀` be total baseline cents and units for the 14-day window and `C₁, U₁` the observed totals. First value the change in volume at the baseline unit cost. Then assign the residual to the rate, including the interaction between price and volume.

| Output | Calculation |
| --- | --- |
| Volume effect | `round(C₀ × (U₁ − U₀) / U₀)` |
| Rate effect | `C₁ − C₀ − volume_effect` |
| Unit cost change in basis points | `round(10000 × (C₁ × U₀ − C₀ × U₁) / (C₀ × U₁))` |

These ratios use integer arithmetic with half ties away from zero. When baseline spend is zero, the entire change goes to rate and the basis-point field returns zero to signal an unavailable comparison. Rate can reflect pricing, utilization or a different workload mix. The split alone cannot establish causation.

The cost anomaly score uses positive excess `E = max(0, C₁ − C₀)` and the historical daily radius `r`. The score is `round(100 × E / (E + 14 × r))`. An average daily excess of one radius scores 50 and four radii scores 80. This is a prioritization heuristic. A high score can accompany profitable growth.

## Reproduce

From the repository root in a Python 3.12 environment, run the [forecast tests](../tests/test_forecast.py). The replay aggregates the original 34,560 unique hourly rows and prints each workload's WAPEs in basis points, coverage and pooled totals. It runs locally without the database or message broker.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/test_forecast.py
python -m pytest -q -s tests/test_forecast.py::test_lab_replay
```
