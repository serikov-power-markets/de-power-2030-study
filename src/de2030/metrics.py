"""Indicators computed from a year of model results."""
from __future__ import annotations

import numpy as np
import pandas as pd

EMISSION_FACTOR = {"gas": 0.2052, "coal": 0.3384, "lignite": 0.3636, "oil": 0.2808}
EFF_MEAN = {"gas": 0.50, "coal": 0.39, "lignite": 0.375, "oil": 0.33}


def output(gen: pd.DataFrame, zone: str, carrier: str) -> pd.Series:
    cols = [c for c in gen.columns if c == f"{zone} {carrier}" or c.startswith(f"{zone} {carrier} ")]
    return gen[cols].sum(axis=1) if cols else pd.Series(0.0, index=gen.index)


def capture(price: pd.Series, volume: pd.Series) -> float:
    total = volume.sum()
    return float((price * volume).sum() / total) if total > 0 else np.nan


def zone_indicators(result: dict, available: dict | None, zone: str = "DE") -> dict:
    price, gen, flow = result["price"][zone].astype(float), result["gen"].astype(float), result["flow"].astype(float)
    out = {"price_mean": price.mean(), "price_p05": price.quantile(0.05), "price_p95": price.quantile(0.95),
           "hours_negative": int((price < -0.01).sum()), "hours_above_150": int((price > 150).sum()),
           "daily_spread": float((price.resample("1D").max() - price.resample("1D").min()).mean()),
           "shed_GWh": output(gen, zone, "shed").sum() / 1e3, "dump_GWh": -output(gen, zone, "dump").sum() / 1e3}
    for k in ("solar", "wind_on", "wind_off"):
        v = output(gen, zone, k)
        out[f"capture_{k}"] = capture(price, v)
        out[f"gen_{k}_TWh"] = v.sum() / 1e6
        if available and f"{zone} {k}" in available:
            out[f"curtailed_{k}_TWh"] = (available[f"{zone} {k}"] - v.sum()) / 1e6
    emissions = 0.0
    for tech in ("gas", "coal", "lignite", "oil"):
        e = output(gen, zone, tech).sum()
        out[f"gen_{tech}_TWh"] = e / 1e6
        emissions += e / EFF_MEAN[tech] * EMISSION_FACTOR[tech]
    out["emissions_Mt"] = emissions / 1e6
    exports = sum(flow[c].sum() for c in flow if c.startswith(f"{zone}>"))
    imports = sum(flow[c].sum() for c in flow if c.endswith(f">{zone}"))
    out["net_export_TWh"] = (exports - imports) / 1e6
    return out
