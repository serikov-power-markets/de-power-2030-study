# German power prices in 2030: a scenario study

Hourly dispatch model of Germany and eight neighbours, tested on 2023-2025 and applied to 2030 under 14 scenarios and
three weather years. Written as a study for a hypothetical investor in wind, solar and batteries. Public data only;
illustrative results, not a price forecast.

Memo (5 pages): [`reports/memo.pdf`](reports/memo.pdf). Assumption log: [`docs/assumptions.md`](docs/assumptions.md).

## Main results (Germany, EUR2024)

| | Result |
|---|---|
| Central 2030 mean day-ahead price | 98 EUR/MWh; 80 to 122 depending on the weather year (with mark-up 90) |
| Scenario range of the mean | 56 (demand -10%) to 196 (demand +8%) |
| Solar capture rate | 0.37 (0.21 with mark-up), observed 0.52 in 2025 |
| Onshore wind capture rate | 0.79 |
| Hours with negative prices | about 790, observed 509 in 2025 |
| Mean daily price spread | 73 EUR/MWh; 139 with less flexibility, 50 with more |
| Unserved energy, central | 62, 13 and 0 GWh for weather years 2023, 2024 and 2025 |

![Sensitivities](figures/sensitivities.png)

## Validation

Parameters are chosen on 2023 only (German mean absolute error); 2024 and 2025 are out of sample.

| Year | Actual / model mean | MAE | MAE of "same hour last week" | Hourly correlation | Negative hours actual / model |
|---|---|---|---|---|---|
| 2023 (calibration) | 95.2 / 91.8 | 19.0 | 32.8 | 0.80 | 286 / 61 |
| 2024 | 78.5 / 70.9 | 20.6 | 32.4 | 0.72 | 429 / 254 |
| 2025 | 89.3 / 75.0 | 22.1 | 32.7 | 0.80 | 509 / 470 |

The model is too low at high prices and in the average level (2025: -14 EUR/MWh) and overstates the solar capture rate
(2025: 0.63 against 0.52). A monotone mark-up on system tightness, fitted to the 2023 errors, reduces the MAE to 18.5
(2024) and 19.7 (2025). Both series are reported. Choosing the parameters for Germany costs accuracy elsewhere: with the
full interconnection proxy the nine-zone mean MAE would be 21.4 instead of 25.3 and the German one 19.6 instead of 19.0.

![Back-test](figures/backtest_duration.png)

## Independent check

The optimisation is written twice: in PyPSA and directly in Pyomo (both solved with HiGHS). On three extracts of the
2030 system the objectives agree to a relative difference below 1e-13 (`results/verification.csv`). A GAMS version is
included (`verify.write_gams`) but **was not run**: no valid licence was available. Its test is skipped in that case.

## What drives the change from today

`results/decomposition_shapley.csv` splits the change from the model of 2023-2025 to 2030 into prices, supply, demand
and flexibility (Shapley values over all 16 combinations). For the mean price (79 to 98 EUR/MWh): demand +289, supply
-187, flexibility -88, fuel and CO2 +5. The large opposite terms come from combinations with 2030 demand and old supply,
which run into scarcity; read them as directions, not as stand-alone effects.

## Limitations

- No unit commitment, start-up costs, intraday or balancing markets; perfect foresight within each month.
- 2030 demand keeps today's hourly shape; renewable profiles include past curtailment.
- Exchange with countries outside the nine zones is fixed; Denmark is weak (Nordic links not modelled).
- Scarcity hours at 3000 EUR/MWh (89 and 31 hours in two weather years) raise the mean; this is not an adequacy study.
- ENTSO-E data gaps (for example Dutch solar and Swiss generation) are not corrected beyond a demand balance term.
- The mark-up is statistical and about a fifth of 2030 hours lie outside the tightness range seen in 2023.

## Run

```
pip install -e ".[test]"
pytest -q
```

Data: an ENTSO-E Transparency token in `~/.entsoe_token`, then `bash scripts/download_all.sh`. The 2030 assumptions
taken from the [ERAA 2025 public data](https://www.entsoe.eu/eraa/2025/modelling-data/) are committed in
`data/assumptions/`. Then:

```
python scripts/calibrate.py      # 2023 only
python scripts/backtest.py
python scripts/run_all.py scenarios.py markup.py verify.py
python scripts/figures.py
```

Monthly results are checkpointed, so an interrupted run continues where it stopped. The full 2030 stage takes a few
hours on a laptop.
