"""Turn data and assumptions into monthly `System` objects (back-test part)."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import data as D
from .model import System

ZONES = D.ZONES
# physical borders inside the model
BORDERS = [("DE", "FR"), ("DE", "NL"), ("DE", "BE"), ("DE", "AT"), ("DE", "CH"), ("DE", "CZ"), ("DE", "PL"),
           ("DE", "DK"), ("FR", "BE"), ("FR", "CH"), ("NL", "BE"), ("NL", "DK"), ("AT", "CH"), ("AT", "CZ"),
           ("CZ", "PL")]
# t CO2 per MWh of fuel (ERAA 2025: 57, 94, 101 and 78 kg per GJ)
CO2_T_PER_MWH_TH = {"gas": 0.2052, "coal": 0.3384, "lignite": 0.3636, "oil": 0.2808}
VOM = {"gas": 1.6, "coal": 3.3, "lignite": 3.3, "oil": 2.2, "nuclear": 9.0}
NUCLEAR_FUEL = 2.2                        # EUR/MWh_th
LIGNITE_FUEL = {"CZ": 6.7}                # EUR/MWh_th (ERAA 2025 lignite group 1); others group 2
LIGNITE_DEFAULT = 8.6
OIL_FUEL = 55.0
# efficiency tranches: (share of capacity, efficiency)
TRANCHES = {"gas": [(0.40, 0.57), (0.35, 0.49), (0.25, 0.37)], "coal": [(0.5, 0.42), (0.5, 0.36)],
            "lignite": [(0.5, 0.40), (0.5, 0.35)], "oil": [(1.0, 0.33)]}
RES_BID = {"solar": -5.0, "wind_on": -8.0, "wind_off": -10.0}
PS_EFF = 0.76
PS_HOURS = {"AT": 100.0, "CH": 100.0}
PS_HOURS_DEFAULT = 7.0
LINK_COST = 0.5


@dataclass(frozen=True)
class Params:
    """The parameters calibrated on 2023 only."""

    mustrun_q: float = 0.15      # monthly quantile of 2023 thermal output used as the floor
    availability: float = 0.90   # share of thermal capacity available
    ntc_factor: float = 1.0      # share of the physical-flow proxy usable simultaneously
    hydro_factor: float = 1.0    # share of reservoir and pumped-storage power usable by the market

    @property
    def tag(self) -> str:
        return "q%02d_a%02d_n%03d_h%03d" % tuple(round(100 * v) for v in
                                                (self.mustrun_q, self.availability, self.ntc_factor, self.hydro_factor))


@dataclass
class Yearly:
    tables: dict
    caps: pd.DataFrame
    flows: dict


_CACHE: dict[int, Yearly] = {}


def year_data(year: int) -> Yearly:
    if year not in _CACHE:
        _CACHE[year] = Yearly(*D.build(year))
    return _CACHE[year]


def thermal_capacity(zone: str, tech: str) -> float:
    """Capacity seen in the market: highest hourly output 2023-2025 plus 8%, at most the installed value."""
    peak, installed = 0.0, 0.0
    for y in (2023, 2024, 2025):
        d = year_data(y)
        peak = max(peak, float(d.tables[zone][tech].max()))
        installed = max(installed, float(d.caps.loc[zone].get(tech, 0.0)))
    return min(1.08 * peak, installed) if installed > 0 else 1.08 * peak


def mustrun_floor(zone: str, tech: str, q: float) -> pd.Series:
    """Floor in MW by calendar month, from 2023 output only."""
    t = year_data(2023).tables[zone][tech]
    return t.groupby(t.index.month).quantile(q)


def physical_ntc(year: int) -> dict[tuple[str, str], float]:
    """99th percentile of the hourly physical flow in each direction, a proxy for exchange capacity."""
    fl = year_data(year).flows
    out = {}
    for a, b in BORDERS:
        for x, y in ((a, b), (b, a)):
            s = fl.get((x, y))
            out[(x, y)] = float(s.quantile(0.99)) if s is not None else 0.0
    return out


def links_from(ntc: dict) -> pd.DataFrame:
    rows = [(f"{a}>{b}", a, b, float(p), LINK_COST) for (a, b), p in ntc.items() if p > 0]
    return pd.DataFrame(rows, columns=["name", "from", "to", "p_nom", "cost"]).set_index("name")


class Builder:
    def __init__(self, index: pd.DatetimeIndex):
        self.index = index
        self.meta, self.pmax, self.pmin, self.storage = {}, {}, {}, {}

    def gen(self, zone, carrier, p_nom, cost, p_max=None, p_min=None, e_budget=np.nan, suffix=""):
        if p_nom <= 1.0:
            return
        name = f"{zone} {carrier}{suffix}"
        n = len(self.index)
        hi = np.full(n, float(p_nom)) if p_max is None else np.broadcast_to(np.asarray(p_max, float), (n,))
        lo = np.zeros(n) if p_min is None else np.broadcast_to(np.asarray(p_min, float), (n,))
        lo = np.minimum(lo, hi)
        self.meta[name] = {"zone": zone, "carrier": carrier, "p_nom": float(p_nom), "cost": float(cost),
                           "e_budget": float(e_budget)}
        self.pmax[name], self.pmin[name] = hi, lo

    def flexible_load(self, zone, carrier, p_nom, willingness):
        """Demand that buys up to p_nom MW while the price is below `willingness` (negative generator)."""
        self.gen(zone, carrier, p_nom, willingness, p_max=0.0, p_min=None)
        name = f"{zone} {carrier}"
        if name in self.pmin:
            self.pmin[name] = np.full(len(self.index), -float(p_nom))

    def store(self, zone, name, p_nom, hours, eta_s, eta_d, cost=0.5):
        if p_nom > 1.0 and hours > 0:
            self.storage[f"{zone} {name}"] = {"zone": zone, "p_nom": float(p_nom), "hours": float(hours),
                                              "eta_store": eta_s, "eta_dispatch": eta_d, "cost": cost}

    def system(self, demand: pd.DataFrame, links: pd.DataFrame) -> System:
        gens = pd.DataFrame.from_dict(self.meta, orient="index")
        cols = ["zone", "p_nom", "hours", "eta_store", "eta_dispatch", "cost"]
        storage = pd.DataFrame.from_dict(self.storage, orient="index", columns=cols)
        return System(self.index, ZONES, demand, gens, pd.DataFrame(self.pmax, index=self.index),
                      pd.DataFrame(self.pmin, index=self.index), storage=storage, links=links)


def fuel_cost(tech: str, eff: float, gas: float, coal: float, co2: float, zone: str) -> float:
    """Short-run marginal cost in EUR per MWh of electricity."""
    if tech == "nuclear":
        return NUCLEAR_FUEL / eff + VOM[tech]
    th = {"gas": gas, "coal": coal, "lignite": LIGNITE_FUEL.get(zone, LIGNITE_DEFAULT), "oil": OIL_FUEL}[tech]
    return (th + CO2_T_PER_MWH_TH[tech] * co2) / eff + VOM[tech]


def thermal(b: Builder, z: str, tech: str, cap: float, floor: float, avail: float, gas, coal, co2):
    """Efficiency tranches; the must-run floor is an inflexible block of the same technology."""
    if cap <= 1.0:
        return
    floor = min(floor, cap * avail)
    if floor > 1.0:
        b.gen(z, tech, floor, fuel_cost(tech, TRANCHES[tech][0][1], gas, coal, co2, z),
              p_max=floor, p_min=floor, suffix=" mustrun")
    rest = cap * avail - floor
    for i, (share, eff) in enumerate(TRANCHES[tech]):
        b.gen(z, tech, rest * share, fuel_cost(tech, eff, gas, coal, co2, z), suffix=f" {i + 1}")


def ps_inflow(t: pd.DataFrame) -> float:
    """Energy that pumped-storage plants release beyond what they pumped (natural inflow)."""
    return max(0.0, float(t["ps_gen"].sum() - PS_EFF * t["ps_load"].sum()))


def backtest_system(year: int, month: int, p: Params, fuels: pd.DataFrame) -> System:
    d = year_data(year)
    mask = d.tables["DE"].index.month == month
    index = d.tables["DE"].index[mask]
    f = fuels.loc[pd.Period(f"{year}-{month:02d}", freq="M")]
    b = Builder(index)
    demand = {}
    for z in ZONES:
        full = d.tables[z]
        t = full[mask]
        demand[z] = t["demand"].to_numpy()
        for k, bid in RES_BID.items():
            b.gen(z, k, float(full[k].max()), bid, p_max=t[k].to_numpy())
        b.gen(z, "ror", float(full["ror"].max()), -2.0, p_max=t["ror"].to_numpy())
        other = float(t["other"].mean())
        b.gen(z, "other", other, 5.0, p_max=other, p_min=0.7 * other)
        nuc = float(t["nuclear"].quantile(0.99))
        b.gen(z, "nuclear", nuc, fuel_cost("nuclear", 0.33, 0, 0, 0, z), p_min=0.6 * nuc)
        for tech in ("lignite", "coal", "gas", "oil"):
            floor = float(mustrun_floor(z, tech, p.mustrun_q).loc[month]) if tech != "oil" else 0.0
            thermal(b, z, tech, thermal_capacity(z, tech), floor, p.availability,
                    float(f["gas_eur_mwh"]), float(f["coal_eur_mwh"]), float(f["co2_eur_t"]))
        res_cap = float(full["hydro_res"].quantile(0.999))
        energy = float(t["hydro_res"].sum()) + ps_inflow(t)
        # the monthly water budget gives reservoir output its opportunity value
        b.gen(z, "hydro_res", max(res_cap * p.hydro_factor, 1.2 * energy / len(index)), 1.0, e_budget=energy)
        ps = float(max(full["ps_gen"].quantile(0.999), full["ps_load"].quantile(0.999)))
        b.store(z, "pumped", ps * p.hydro_factor, PS_HOURS.get(z, PS_HOURS_DEFAULT), PS_EFF**0.5, PS_EFF**0.5)
    return b.system(pd.DataFrame(demand, index=index), links_from({k: v * p.ntc_factor for k, v in physical_ntc(year).items()}))
