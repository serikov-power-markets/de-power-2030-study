"""Hourly zone tables for 2023-2025 built from the cached ENTSO-E downloads.

Demand definition. The model balances, in every zone and hour,
    generation - pumping + net imports from modelled zones = demand.
`demand` is actual total load plus net exports to zones outside the model, plus a month-by-hour-of-day
correction that closes the gap between reported load and reported generation and flows (industrial
own generation, network losses, missing reporting). The correction is a mean profile, so it carries no
hour-specific information about the observed dispatch.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "entsoe"
PROC = ROOT / "data" / "processed"
ZONES = ["DE", "FR", "NL", "BE", "AT", "CH", "CZ", "PL", "DK"]
N_PARTS = {"DK": 2}
OUTSIDE = ["NO2", "SE3", "SE4", "GB", "ES", "IT", "HU", "SI", "SK", "LT"]


def _series(path: Path) -> pd.DataFrame:
    d = pd.read_parquet(path)
    if d.empty:
        return d
    d["ts"] = pd.to_datetime(d["ts_utc"], utc=True).dt.tz_convert(None)
    return d


def _hourly(d: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Hourly means per series on the full year index (NaN where nothing is reported)."""
    if d.empty:
        return pd.DataFrame(index=index)
    p = d.groupby(["ts", "series"])["value"].mean().unstack("series")
    return p.resample("1h").mean().reindex(index)


def _fill(x: pd.Series | pd.DataFrame, limit: int = 6):
    """Interpolate short gaps; fill longer ones with the value one week earlier or later."""
    y = x.interpolate(limit=limit, limit_area="inside")
    for shift in (168, -168, 336, -336, 24, -24):
        y = y.fillna(y.shift(shift))
    return y


def flows(year: int, index: pd.DatetimeIndex) -> dict[tuple[str, str], pd.Series]:
    out: dict[tuple[str, str], pd.Series] = {}
    for f in sorted(RAW.glob(f"flow_*_{year}.parquet")):
        _, a, b, _ = f.stem.split("_")
        za, zb = a[:-1], b[:-1]
        h = _hourly(_series(f), index)
        s = h.iloc[:, 0] if h.shape[1] else pd.Series(np.nan, index=index)
        s = _fill(s).fillna(0.0)
        out[(za, zb)] = out.get((za, zb), 0.0) + s
    return out


def zone_year(zone: str, year: int, fl: dict, index: pd.DatetimeIndex) -> tuple[pd.DataFrame, dict]:
    gens, loads, prices, caps = [], [], [], []
    for i in range(N_PARTS.get(zone, 1)):
        s = f"{zone}{i}"
        g = _hourly(_series(RAW / f"gen_{s}_{year}.parquet"), index)
        l = _hourly(_series(RAW / f"load_{s}_{year}.parquet"), index)
        pr = _hourly(_series(RAW / f"da_{s}_{year}.parquet"), index)
        gens.append(_fill(g).fillna(0.0))
        loads.append(_fill(l.iloc[:, 0]))
        prices.append(pr.iloc[:, 0] if pr.shape[1] else pd.Series(np.nan, index=index))
        c = _series(RAW / f"cap_{s}_{year}.parquet")
        if not c.empty:
            caps.append(c.groupby("series")["value"].max())
    gen = sum(g.reindex(columns=sorted({c for x in gens for c in x.columns}), fill_value=0.0) for g in gens)
    load = sum(loads)
    price = pd.concat(prices, axis=1).mean(axis=1)
    cap = sum(c.reindex(sorted({k for x in caps for k in x.index}), fill_value=0.0) for c in caps) if caps else pd.Series(dtype=float)

    def col(name: str) -> pd.Series:
        return gen[name] if name in gen else pd.Series(0.0, index=index)

    t = pd.DataFrame(index=index)
    t["load"] = load
    t["price"] = price
    t["wind_on"] = col("wind_on")
    t["wind_off"] = col("wind_off")
    t["solar"] = col("solar")
    t["ror"] = col("hydro_ror") + col("geothermal") + col("marine")
    t["other"] = col("biomass") + col("waste") + col("other_re") + col("other")
    t["nuclear"] = col("nuclear")
    t["lignite"] = col("lignite") + col("peat") + col("oil_shale")
    t["coal"] = col("coal")
    t["gas"] = col("gas") + col("coal_gas")
    t["oil"] = col("oil")
    t["hydro_res"] = col("hydro_res")
    t["ps_gen"] = col("hydro_ps")
    t["ps_load"] = col("hydro_ps_consumption")
    gen_total = t[["wind_on", "wind_off", "solar", "ror", "other", "nuclear", "lignite", "coal", "gas", "oil",
                   "hydro_res", "ps_gen"]].sum(axis=1) - t["ps_load"]
    netimp_int = pd.Series(0.0, index=index)
    netimp_ext = pd.Series(0.0, index=index)
    for (a, b), s in fl.items():
        if b == zone and a != zone:
            if a in ZONES:
                netimp_int += s
            else:
                netimp_ext += s
        if a == zone and b != zone:
            if b in ZONES:
                netimp_int -= s
            else:
                netimp_ext -= s
    residual = gen_total + netimp_int + netimp_ext - t["load"]
    corr = residual.groupby([index.month, index.hour]).transform("mean")
    t["net_export_outside"] = -netimp_ext
    t["correction"] = corr
    t["demand"] = (t["load"] + t["net_export_outside"] + t["correction"]).clip(lower=0.0)
    return t, cap.to_dict()


def build(year: int) -> tuple[dict[str, pd.DataFrame], pd.DataFrame, dict]:
    """Zone tables, installed capacities (MW) and directed physical flows of one year."""
    index = pd.date_range(f"{year}-01-01", f"{year}-12-31 23:00", freq="1h")
    fl = flows(year, index)
    tables, caps = {}, {}
    for z in ZONES:
        tables[z], caps[z] = zone_year(z, year, fl, index)
    return tables, pd.DataFrame(caps).T.fillna(0.0), fl
