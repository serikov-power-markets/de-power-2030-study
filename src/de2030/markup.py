"""Empirical price mark-up by system tightness, estimated on the 2023 errors of the German price.

A linear dispatch model has no start-up costs or scarcity bidding. The mark-up is a monotone function of
tightness (residual demand over dispatchable capacity) fitted to actual minus model price in 2023. It is a
statistical correction applied after the optimisation; it does not change the dispatch.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression

from .model import System

DISPATCHABLE = ("nuclear", "lignite", "coal", "gas", "oil", "hydrogen", "hydro_res")
NON_DISPATCHABLE = ("solar", "wind_on", "wind_off", "ror", "other")


def tightness(s: System, zone: str = "DE") -> pd.Series:
    g = s.gens[s.gens["zone"] == zone]
    fixed = g[g["carrier"].isin(NON_DISPATCHABLE)].index
    firm = g[g["carrier"].isin(DISPATCHABLE)].index
    residual = s.demand[zone] - s.p_max[fixed].sum(axis=1)
    capacity = s.p_max[firm].max().sum()
    if len(s.storage):
        capacity += s.storage.loc[s.storage["zone"] == zone, "p_nom"].sum()
    return residual / capacity


def fit(x: np.ndarray, error: np.ndarray) -> IsotonicRegression:
    ok = ~np.isnan(error)
    x, error = x[ok], np.clip(error[ok], -80.0, 80.0)       # a few extreme hours must not set the curve
    return IsotonicRegression(out_of_bounds="clip").fit(x, error)
