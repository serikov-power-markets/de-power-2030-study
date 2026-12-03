"""PyPSA, Pyomo and (where installed) GAMS must give the same objective on a random small system."""
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from de2030 import model as M, verify as V


def random_system(seed=1, hours=48):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2030-01-01", periods=hours, freq="1h")
    zones = ["DE", "FR", "AT"]
    meta, hi, lo = {}, {}, {}
    for z in zones:
        for carrier, cap, cost in (("wind", 40.0, -8.0), ("nuclear", 20.0, 16.0), ("gas", 60.0, 95.0),
                                   ("hydro", 15.0, 1.0)):
            name = f"{z} {carrier}"
            meta[name] = {"zone": z, "carrier": carrier, "p_nom": cap, "cost": cost + rng.uniform(0, 3),
                          "e_budget": 200.0 if carrier == "hydro" else np.nan}
            hi[name] = cap * (rng.uniform(0, 1, hours) if carrier == "wind" else np.ones(hours))
            lo[name] = np.full(hours, 5.0 if carrier == "nuclear" else 0.0)
    gens = pd.DataFrame.from_dict(meta, orient="index")
    demand = pd.DataFrame({z: rng.uniform(30, 90, hours) for z in zones}, index=idx)
    storage = pd.DataFrame({"zone": zones, "p_nom": 10.0, "hours": 4.0, "eta_store": 0.9, "eta_dispatch": 0.9,
                            "cost": 0.5}, index=[f"{z} bat" for z in zones])
    links = pd.DataFrame({"from": ["DE", "FR", "DE", "AT"], "to": ["FR", "DE", "AT", "DE"], "p_nom": 12.0,
                          "cost": 0.5}, index=["DE>FR", "FR>DE", "DE>AT", "AT>DE"])
    return M.System(idx, zones, demand, gens, pd.DataFrame(hi, index=idx), pd.DataFrame(lo, index=idx),
                    storage=storage, links=links)


def test_pyomo_matches_pypsa():
    s = random_system()
    a, b = M.solve(s), V.solve_pyomo(s)
    assert a["objective"] == pytest.approx(b["objective"], rel=1e-6)


GAMS = Path(os.environ.get("GAMS_EXE", str(Path.home() / "tools" / "GAMS" / "54" / "gams.exe")))


@pytest.mark.skipif(not GAMS.exists(), reason="GAMS not installed")
def test_gams_matches_pypsa(tmp_path):
    s = random_system(seed=2, hours=24)
    a = M.solve(s)
    try:
        c = V.solve_gams(s, tmp_path, GAMS)
    except V.GamsLicenceError as exc:
        pytest.skip(str(exc))
    assert a["objective"] == pytest.approx(c["objective"], rel=1e-5)
