"""Back-test 2023-2025 with the parameters chosen on 2023."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from de2030 import assemble as A, fuels, metrics as K, runner  # noqa: E402


def chosen() -> A.Params:
    """Smallest German mean absolute error in 2023."""
    c = pd.read_csv(ROOT / "results" / "calibration_2023.csv")
    best = c.loc[c["mae_DE"].idxmin()]
    return A.Params(*(float(best[k]) for k in ("mustrun_q", "availability", "ntc_factor", "hydro_factor")))


def score(model: pd.Series, actual: pd.Series) -> dict:
    m, a = model.to_numpy(float), actual.to_numpy(float)
    ok = ~np.isnan(a)
    dm, da = model[ok].resample("1D").mean(), actual[ok].resample("1D").mean()
    week = actual.shift(168)
    return {"actual_mean": float(np.nanmean(a)), "model_mean": float(m[ok].mean()),
            "mae": float(np.abs(m - a)[ok].mean()), "mae_naive_week": float(np.nanmean(np.abs(week - actual))),
            "mae_naive_annual_mean": float(np.nanmean(np.abs(a - np.nanmean(a)))),
            "corr_hourly": float(np.corrcoef(m[ok], a[ok])[0, 1]), "corr_daily": float(dm.corr(da)),
            "neg_hours_actual": int((a < -0.01).sum()), "neg_hours_model": int((m < -0.01).sum())}


def main():
    f = fuels.monthly_prices(ROOT / "data" / "raw" / "fuels")
    p = chosen()
    print("parameters:", p)
    rows, mix, cap_rows = [], [], []
    for y in (2023, 2024, 2025):
        r = runner.year_result(lambda m: A.backtest_system(y, m, p, f), ROOT / "data" / "processed" / "backtest" / p.tag / str(y))
        actual = A.year_data(y).tables
        for z in A.ZONES:
            rows.append({"year": y, "zone": z, **score(r["price"][z].astype(float), actual[z]["price"])})
        t = actual["DE"]
        for tech in ("nuclear", "lignite", "coal", "gas", "oil", "hydro_res", "solar", "wind_on", "wind_off"):
            mix.append({"year": y, "tech": tech, "actual_TWh": t[tech].sum() / 1e6,
                        "model_TWh": K.output(r["gen"], "DE", tech).sum() / 1e6})
        for k in ("solar", "wind_on", "wind_off"):
            price_m = r["price"]["DE"].astype(float)
            cap_rows.append({"year": y, "tech": k,
                             "capture_rate_actual": K.capture(t["price"], t[k]) / t["price"].mean(),
                             "capture_rate_model": K.capture(price_m, K.output(r["gen"], "DE", k)) / price_m.mean()})
        r["price"].to_parquet(ROOT / "results" / f"backtest_price_{y}.parquet")
    pd.DataFrame(rows).round(3).to_csv(ROOT / "results" / "backtest_scores.csv", index=False)
    pd.DataFrame(mix).round(2).to_csv(ROOT / "results" / "backtest_generation_DE.csv", index=False)
    pd.DataFrame(cap_rows).round(3).to_csv(ROOT / "results" / "backtest_capture_DE.csv", index=False)
    print(pd.DataFrame(rows).query("zone == 'DE'").round(2).to_string(index=False))
    print(pd.DataFrame(mix).round(1).to_string(index=False))


if __name__ == "__main__":
    main()
