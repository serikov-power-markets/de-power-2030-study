"""2030 scenarios on three weather years and the Shapley decomposition of the price change."""
import itertools
import sys
from math import factorial
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from de2030 import assemble as A, eraa, fuels, future as F, metrics as K, runner  # noqa: E402
from backtest import chosen  # noqa: E402
from markup import fitted  # noqa: E402
from de2030 import markup as U  # noqa: E402

YEARS = (2023, 2024, 2025)
PROC = ROOT / "data" / "processed"


def run(wy, sc, p, f, data, use, directory):
    available = {}

    def build(m):
        return F.system(wy, m, sc, p, f, use, data)

    r = runner.year_result(build, directory)
    for m in range(1, 13):                      # available renewable energy, for curtailment
        s = build(m)
        for g in s.gens.index:
            if g.startswith("DE ") and g.split(" ")[1] in A.RES_BID:
                available[g] = available.get(g, 0.0) + float(s.p_max[g].sum())
    return r, available


def with_markup(model, r, systems):
    """German indicators after adding the 2023 mark-up to the model price."""
    x = pd.concat([U.tightness(s) for s in systems])
    price = r["price"]["DE"].astype(float) + model.predict(x.to_numpy())
    out = {"price_mean_mu": price.mean(), "price_p95_mu": price.quantile(0.95),
           "hours_negative_mu": int((price < -0.01).sum()),
           "daily_spread_mu": float((price.resample("1D").max() - price.resample("1D").min()).mean())}
    for k in ("solar", "wind_on", "wind_off"):
        out[f"capture_{k}_mu"] = K.capture(price, K.output(r["gen"], "DE", k))
    return out


def main():
    f = fuels.monthly_prices(ROOT / "data" / "raw" / "fuels")
    p, data = chosen(), eraa.load()
    rows = []
    adder = fitted(f)
    for sc in F.scenarios():
        for wy in YEARS:
            r, av = run(wy, sc, p, f, data, frozenset(F.GROUPS), PROC / "scen" / sc.name / str(wy))
            extra = with_markup(adder, r, [F.system(wy, m, sc, p, f, data=data) for m in range(1, 13)])
            for z in A.ZONES:
                rows.append({"scenario": sc.name, "weather_year": wy, "zone": z,
                             **K.zone_indicators(r, av if z == "DE" else None, z), **(extra if z == "DE" else {})})
            if sc.name == "central":
                r["price"].to_parquet(ROOT / "results" / f"central2030_price_wy{wy}.parquet")
            pd.DataFrame(rows).round(3).to_csv(ROOT / "results" / "scenarios_2030.csv", index=False)
            print(sc.name, wy, "done", flush=True)

    # decomposition: all 16 combinations of the four groups, each weather year
    values, shapley = [], []
    for wy in YEARS:
        v = {}
        for k in range(len(F.GROUPS) + 1):
            for subset in itertools.combinations(F.GROUPS, k):
                use = frozenset(subset)
                tag = "+".join(sorted(use)) or "none"
                directory = PROC / "scen" / "central" / str(wy) if len(use) == 4 else PROC / "mix" / tag / str(wy)
                r = runner.year_result(lambda m: F.system(wy, m, F.Scenario(), p, f, use, data), directory)
                ind = K.zone_indicators(r, None, "DE")
                v[use] = ind
                values.append({"weather_year": wy, "groups_2030": tag, **ind})
                pd.DataFrame(values).round(3).to_csv(ROOT / "results" / "decomposition_runs.csv", index=False)
                print("mix", wy, tag, "done", flush=True)
        n = len(F.GROUPS)
        for indicator in ("price_mean", "capture_solar", "capture_wind_on", "emissions_Mt", "daily_spread"):
            for g in F.GROUPS:
                others = [x for x in F.GROUPS if x != g]
                total = 0.0
                for k in range(n):
                    for s in itertools.combinations(others, k):
                        w = factorial(k) * factorial(n - k - 1) / factorial(n)
                        total += w * (v[frozenset(s) | {g}][indicator] - v[frozenset(s)][indicator])
                shapley.append({"weather_year": wy, "indicator": indicator, "group": g, "contribution": total,
                                "base": v[frozenset()][indicator], "y2030": v[frozenset(F.GROUPS)][indicator]})
        pd.DataFrame(shapley).round(3).to_csv(ROOT / "results" / "decomposition_shapley.csv", index=False)


if __name__ == "__main__":
    main()
