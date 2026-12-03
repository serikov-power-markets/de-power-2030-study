"""Coupled day-ahead market model of Germany-Luxembourg and eight neighbouring zones (PyPSA, HiGHS).

One linear dispatch problem per calendar month with hourly resolution: merit order by zone, transport-model
exchange limited by net transfer capacities, pumped storage and batteries (cyclic within the month),
reservoir hydro with a monthly energy budget, must-run floors, curtailable renewables with negative bids,
flexible demand (electrolysers, power-to-heat) and demand response. Prices are the duals of the zonal balances.

The model is defined by a `System`: a plain data object that also feeds the independent Pyomo and GAMS
formulations used for verification.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import pypsa

VOLL = 3000.0
DUMP_PRICE = -100.0


@dataclass
class System:
    """One optimisation period. Power in MW, energy in MWh, costs in EUR/MWh."""

    index: pd.DatetimeIndex
    zones: list[str]
    demand: pd.DataFrame                      # hours x zones
    gens: pd.DataFrame                        # name-indexed: zone, carrier, p_nom, cost, e_budget (NaN = none)
    p_max: pd.DataFrame                       # hours x gens, MW
    p_min: pd.DataFrame                       # hours x gens, MW
    cost_t: pd.DataFrame = field(default_factory=pd.DataFrame)   # optional hourly cost overrides
    storage: pd.DataFrame = field(default_factory=pd.DataFrame)  # zone, p_nom, hours, eta_store, eta_dispatch
    links: pd.DataFrame = field(default_factory=pd.DataFrame)    # from, to, p_nom, cost


def build_network(s: System) -> pypsa.Network:
    n = pypsa.Network()
    n.set_snapshots(s.index)
    n.add("Bus", s.zones)
    n.add("Load", [f"demand {z}" for z in s.zones], bus=s.zones,
          p_set=s.demand[s.zones].set_axis([f"demand {z}" for z in s.zones], axis=1))
    g = s.gens
    ref = g["p_nom"].where(g["p_nom"] > 0, 1.0)
    # flexible demand has negative power: p between -p_nom and 0
    n.add("Generator", g.index, bus=g["zone"], carrier=g["carrier"], p_nom=ref,
          marginal_cost=g["cost"],
          p_max_pu=s.p_max[g.index] / ref, p_min_pu=s.p_min[g.index] / ref,
          e_sum_max=g["e_budget"].fillna(np.inf))
    if len(s.cost_t.columns):
        n.generators_t.marginal_cost = s.cost_t.copy()
    n.add("Generator", [f"{z} shed" for z in s.zones], bus=s.zones, p_nom=1e6, marginal_cost=VOLL)
    n.add("Generator", [f"{z} dump" for z in s.zones], bus=s.zones, p_nom=1e6, p_min_pu=-1.0, p_max_pu=0.0,
          marginal_cost=DUMP_PRICE)
    if len(s.storage):
        st = s.storage
        n.add("StorageUnit", st.index, bus=st["zone"], p_nom=st["p_nom"], max_hours=st["hours"],
              efficiency_store=st["eta_store"], efficiency_dispatch=st["eta_dispatch"],
              cyclic_state_of_charge=True, marginal_cost=st["cost"])
    if len(s.links):
        lk = s.links
        n.add("Link", lk.index, bus0=lk["from"], bus1=lk["to"], p_nom=lk["p_nom"], efficiency=1.0,
              marginal_cost=lk["cost"])
    return n


def solve(s: System) -> dict:
    n = build_network(s)
    status, condition = n.optimize(solver_name="highs", solver_options={"output_flag": False, "threads": 2},
                                   include_objective_constant=False)
    if status != "ok":
        raise RuntimeError(f"optimisation failed: {status} {condition}")
    storage = n.storage_units_t.p if len(s.storage) else pd.DataFrame(index=s.index)
    flows = n.links_t.p0 if len(s.links) else pd.DataFrame(index=s.index)
    return {"price": n.buses_t.marginal_price[s.zones], "gen": n.generators_t.p, "storage": storage,
            "flow": flows, "objective": float(n.objective)}
