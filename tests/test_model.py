import numpy as np
import pandas as pd

from de2030 import model as M


def system(demand_a, demand_b, link=0.0, storage=False, hours=2):
    idx = pd.date_range("2030-01-01", periods=hours, freq="1h")
    gens = pd.DataFrame({"zone": ["A", "A", "B"], "carrier": ["wind", "gas", "gas"], "p_nom": [100.0, 100.0, 100.0],
                         "cost": [-5.0, 50.0, 80.0], "e_budget": np.nan}, index=["A wind", "A gas", "B gas"])
    p_max = pd.DataFrame({g: np.full(hours, 100.0) for g in gens.index}, index=idx)
    p_min = p_max * 0.0
    links = pd.DataFrame({"from": ["A"], "to": ["B"], "p_nom": [link], "cost": [0.0]}, index=["A>B"])
    st = pd.DataFrame()
    if storage:
        st = pd.DataFrame({"zone": ["A"], "p_nom": [50.0], "hours": [4.0], "eta_store": [0.9],
                           "eta_dispatch": [0.9], "cost": [0.0]}, index=["A bat"])
    dem = pd.DataFrame({"A": demand_a, "B": demand_b}, index=idx)
    return M.System(idx, ["A", "B"], dem, gens, p_max, p_min, storage=st, links=links)


def test_price_is_marginal_cost_and_zones_split_when_link_is_full():
    r = M.solve(system([50.0, 150.0], [60.0, 60.0], link=20.0))
    assert np.allclose(r["price"]["A"], [-5.0, 50.0])
    assert np.allclose(r["price"]["B"], [80.0, 80.0])


def test_unlimited_link_equalises_prices():
    r = M.solve(system([50.0, 50.0], [30.0, 30.0], link=1000.0))
    assert np.allclose(r["price"]["A"], r["price"]["B"])


def test_storage_shifts_cheap_energy():
    r = M.solve(system([50.0, 150.0], [0.0, 0.0], storage=True))
    assert r["storage"]["A bat"].iloc[0] < 0 < r["storage"]["A bat"].iloc[1]
    assert r["gen"]["A gas"].iloc[1] < 50.0


def test_energy_budget_and_scarcity():
    s = system([150.0, 150.0], [0.0, 0.0])
    s.gens.loc["A gas", "e_budget"] = 60.0
    r = M.solve(s)
    assert r["gen"]["A gas"].sum() <= 60.0 + 1e-6
    assert r["price"]["A"].max() == M.VOLL


def test_must_run_surplus_is_dumped_at_the_floor():
    s = system([10.0, 10.0], [0.0, 0.0])
    s.p_min["A gas"] = 40.0
    r = M.solve(s)
    assert np.allclose(r["price"]["A"], M.DUMP_PRICE)
