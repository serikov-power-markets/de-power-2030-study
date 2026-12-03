"""Fit the mark-up on 2023, test it on 2024-2025 and apply it to the central 2030 prices."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from de2030 import assemble as A, eraa, fuels, future as F, markup as U  # noqa: E402
from backtest import chosen  # noqa: E402


def fitted(f=None):
    """The mark-up model estimated on the 2023 back-test."""
    f = fuels.monthly_prices(ROOT / "data" / "raw" / "fuels") if f is None else f
    p = chosen()
    x = pd.concat([U.tightness(A.backtest_system(2023, m, p, f)) for m in range(1, 13)])
    price = pd.read_parquet(ROOT / "results" / "backtest_price_2023.parquet")["DE"].astype(float)
    actual = A.year_data(2023).tables["DE"]["price"]
    return U.fit(x.to_numpy(), (actual - price).to_numpy())


def main():
    f = fuels.monthly_prices(ROOT / "data" / "raw" / "fuels")
    p = chosen()
    rows, model, curve = [], None, None
    for y in (2023, 2024, 2025):
        x = pd.concat([U.tightness(A.backtest_system(y, m, p, f)) for m in range(1, 13)])
        price = pd.read_parquet(ROOT / "results" / f"backtest_price_{y}.parquet")["DE"].astype(float)
        actual = A.year_data(y).tables["DE"]
        if y == 2023:
            model = U.fit(x.to_numpy(), (actual["price"] - price).to_numpy())
            grid = np.linspace(x.quantile(0.001), x.quantile(0.999), 60)
            pd.DataFrame({"tightness": grid, "markup": model.predict(grid)}).round(3).to_csv(
                ROOT / "results" / "markup_curve.csv", index=False)
        for label, series in (("model", price), ("model + mark-up", price + model.predict(x.to_numpy()))):
            capture = {}
            for k in ("solar", "wind_on"):
                v = actual[k]                                    # observed profile, same for both series
                capture[f"capture_rate_{k}"] = float((series * v).sum() / v.sum() / series.mean())
            rows.append({"year": y, "series": label, "in_sample": y == 2023,
                         "mae": float(np.abs(series - actual["price"]).mean()),
                         "bias": float((series - actual["price"]).mean()),
                         "p05": float(series.quantile(0.05)), "p95": float(series.quantile(0.95)),
                         "actual_p05": float(actual["price"].quantile(0.05)),
                         "actual_p95": float(actual["price"].quantile(0.95)), **capture})
    pd.DataFrame(rows).round(3).to_csv(ROOT / "results" / "markup_test.csv", index=False)
    print(pd.DataFrame(rows).round(2).to_string(index=False))
    data = eraa.load()
    out = []
    for wy in (2023, 2024, 2025):
        path = ROOT / "results" / f"central2030_price_wy{wy}.parquet"
        if not path.exists():
            continue
        x = pd.concat([U.tightness(F.system(wy, m, F.Scenario(), p, f, data=data)) for m in range(1, 13)])
        price = pd.read_parquet(path)["DE"].astype(float)
        add = model.predict(x.to_numpy())
        out.append({"weather_year": wy, "price_mean": price.mean(), "price_mean_with_markup": (price + add).mean(),
                    "share_of_hours_outside_2023_range": float(((x < model.X_min_) | (x > model.X_max_)).mean())})
    if out:
        pd.DataFrame(out).round(3).to_csv(ROOT / "results" / "markup_2030.csv", index=False)


if __name__ == "__main__":
    main()
