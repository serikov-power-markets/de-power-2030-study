"""2030 scenarios: ERAA 2025 capacities and prices on observed weather years.

The system is built from four groups that can each be switched between the weather year itself ("base",
i.e. the back-test system) and 2030, which gives the decomposition of the price change:
    prices  - fuel and CO2 prices
    supply  - generation capacities
    demand  - annual demand
    flex    - storage, flexible demand, demand response and exchange capacities
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import assemble as A, eraa
from .model import System

GJ = 3.6                                   # GJ per MWh
# ERAA 2025, Annex 1, Table 8, target year 2030, EUR2024
CENTRAL_GAS = 9.23 * GJ                    # EUR/MWh_th
CENTRAL_COAL = 4.10 * GJ
CENTRAL_CO2 = 97.47
HYDROGEN = 15.82 * GJ
ELECTROLYSER_EFF = 0.68
DSR_PRICE = 500.0
# full-load hours of the 2030 fleet (assumption of this study; the hourly shape is observed)
FLH = {
    "solar": {"DE": 950, "FR": 1150, "NL": 900, "BE": 950, "AT": 1000, "CH": 1050, "CZ": 1000, "PL": 1000, "DK": 950},
    "wind_on": {"DE": 2000, "FR": 2100, "NL": 2400, "BE": 2200, "AT": 2100, "CH": 1700, "CZ": 2000, "PL": 2300,
                "DK": 2700},
    "wind_off": {"DE": 3300, "FR": 3400, "NL": 3600, "BE": 3300, "DK": 3800, "PL": 3500},
}
SHAPE_PROXY = {("wind_off", "PL"): "DK", ("wind_off", "FR"): "BE", ("wind_on", "CH"): "AT"}
GROUPS = ("prices", "supply", "demand", "flex")


@dataclass(frozen=True)
class Scenario:
    name: str = "central"
    gas: float = CENTRAL_GAS
    coal: float = CENTRAL_COAL
    co2: float = CENTRAL_CO2
    res: dict = field(default_factory=dict)       # tech -> factor on 2030 capacity, all zones
    res_de: dict = field(default_factory=dict)    # tech -> German capacity in MW
    demand: float = 1.0
    battery: float = 1.0
    home_share: float = 0.5                       # share of home batteries that react to the market
    flex_load: float = 1.0                        # electrolysers and power-to-heat
    ntc: float = 1.0
    coal_de: float = 1.0                          # factor on German coal and lignite
    flh: float = 1.0                              # factor on renewable full-load hours
    hist_availability: bool = False   # True: availability calibrated on 2023 instead of ERAA outages


def capacity_growth(zone: str, tech: str, year: int) -> float:
    """Relative growth of installed capacity within `year`, used to take the trend out of the hourly shape."""
    a = A.year_data(year).caps.loc[zone].get(tech, 0.0)
    nxt = year + 1 if year < 2025 else year
    prev = year if year < 2025 else year - 1
    a, b = A.year_data(prev).caps.loc[zone].get(tech, 0.0), A.year_data(nxt).caps.loc[zone].get(tech, 0.0)
    return float(np.clip(b / a - 1.0, 0.0, 0.4)) if a > 100 else 0.0


_SHAPES: dict = {}


def shape(zone: str, tech: str, year: int) -> pd.Series:
    """Hourly output profile with mean one."""
    key = (zone, tech, year)
    if key not in _SHAPES:
        source = SHAPE_PROXY.get((tech, zone), zone)
        s = A.year_data(year).tables[source][tech]
        if s.mean() < 20.0:
            s = A.year_data(year).tables["DE"][tech]
            source = "DE"
        g = capacity_growth(source, tech, year)
        position = np.linspace(0.0, 1.0, len(s))
        s = s / (1.0 + g * (position - 0.5))
        _SHAPES[key] = s / s.mean()
    return _SHAPES[key]


def capacity_factor(zone: str, tech: str, year: int, factor: float = 1.0) -> pd.Series:
    return (shape(zone, tech, year) * FLH[tech][zone] * factor / 8760.0).clip(upper=1.0)


IDSR_HOURS = 4.0                  # own assumption: hours of shiftable EV and heat pump load


def availability_2030(data: dict, zone: str, tech: str, month: int, mw: float) -> float:
    """Share of installed capacity available: ERAA maintenance of the month and ERAA forced outage rate."""
    planned = float(data["maint"].get((zone, tech, month), 0.0))
    share = max(0.0, 1.0 - planned / mw) if mw > 0 else 0.0
    return share * (1.0 - eraa.FORCED_OUTAGE[tech])


def system(wy: int, month: int, sc: Scenario, p: A.Params, fuels: pd.DataFrame,
           use2030: frozenset = frozenset(GROUPS), data: dict | None = None) -> System:
    data = data or eraa.load()
    cap = data["cap"]
    d = A.year_data(wy)
    mask = d.tables["DE"].index.month == month
    index = d.tables["DE"].index[mask]
    if "prices" in use2030:
        gas, coal, co2 = sc.gas, sc.coal, sc.co2
    else:
        f = fuels.loc[pd.Period(f"{wy}-{month:02d}", freq="M")]
        gas, coal, co2 = float(f["gas_eur_mwh"]), float(f["coal_eur_mwh"]), float(f["co2_eur_t"])
    b = A.Builder(index)
    demand = {}
    for z in A.ZONES:
        full = d.tables[z]
        t = full[mask]
        c = cap.loc[z]
        # demand
        if "demand" in use2030:
            scale = data["demand"][z] * 1e6 * sc.demand / full["load"].sum()
            demand[z] = (t["load"] * scale + t["net_export_outside"]).clip(lower=0.0).to_numpy()
        else:
            demand[z] = t["demand"].to_numpy()
        # renewables
        for k, bid in A.RES_BID.items():
            if "supply" in use2030:
                if z == "DE" and k in sc.res_de:
                    mw = sc.res_de[k]                      # German override replaces the factor
                else:
                    mw = c[k] * sc.res.get(k, 1.0)
                if mw > 1.0:
                    b.gen(z, k, mw, bid, p_max=mw * capacity_factor(z, k, wy, sc.flh)[mask].to_numpy())
            else:
                b.gen(z, k, float(full[k].max()), bid, p_max=t[k].to_numpy())
        b.gen(z, "ror", float(full["ror"].max()), -2.0, p_max=t["ror"].to_numpy())
        other = float(t["other"].mean())
        b.gen(z, "other", other, 5.0, p_max=other, p_min=0.7 * other)
        # nuclear: monthly availability of the weather year applied to the capacity
        nuc_now = float(t["nuclear"].quantile(0.99))
        nuc = nuc_now
        if "supply" in use2030:
            reference = A.thermal_capacity(z, "nuclear")
            ratio = float(np.clip(nuc_now / reference, 0.4, 0.95)) if reference > 100 else 0.8
            nuc = float(c["nuclear"]) * ratio
        b.gen(z, "nuclear", nuc, A.fuel_cost("nuclear", 0.33, 0, 0, 0, z), p_min=0.6 * nuc)
        # thermal
        for tech in ("lignite", "coal", "gas", "oil"):
            now = A.thermal_capacity(z, tech)
            floor = float(A.mustrun_floor(z, tech, p.mustrun_q).loc[month]) if tech != "oil" else 0.0
            mw = now
            if "supply" in use2030:
                mw = float(c[tech])
                if z == "DE" and tech in ("coal", "lignite"):
                    mw *= sc.coal_de
                if tech != "gas":
                    floor *= min(1.0, mw / now) if now > 0 else 0.0
            available = p.availability
            if "supply" in use2030 and not sc.hist_availability:
                available = availability_2030(data, z, tech, month, mw)
            A.thermal(b, z, tech, mw, floor, available, gas, coal, co2)
        if "supply" in use2030:
            h2 = float(c["hydrogen"])
            share = p.availability if sc.hist_availability else availability_2030(data, z, "hydrogen", month, h2)
            b.gen(z, "hydrogen", h2 * share, HYDROGEN / 0.5 + 1.6)
        # reservoir hydro
        energy = float(t["hydro_res"].sum()) + A.ps_inflow(t)
        res_cap = float(full["hydro_res"].quantile(0.999))
        if "supply" in use2030:
            res_cap = max(res_cap, float(c["reservoir"]))
        b.gen(z, "hydro_res", max(res_cap * p.hydro_factor, 1.2 * energy / len(index)), 1.0, e_budget=energy)
        # storage and flexibility
        ps = float(max(full["ps_gen"].quantile(0.999), full["ps_load"].quantile(0.999)))
        if "flex" in use2030:
            ps = float(c["pumped"])
            for kind, share in (("market", 1.0), ("home", sc.home_share)):
                if (z, kind) in data["bat"].index:
                    row = data["bat"].loc[(z, kind)]
                    power = float(row["power_MW"])
                    if power > 1:
                        b.store(z, f"battery {kind}", power * share * sc.battery,
                                min(float(row["energy_MWh"]) / power, 8.0), 0.94, 0.94)
            b.flexible_load(z, "electrolyser", float(c["electrolyser"]) * sc.flex_load, HYDROGEN * ELECTROLYSER_EFF)
            b.flexible_load(z, "p2h", float(c["p2h"]) * sc.flex_load, (gas + A.CO2_T_PER_MWH_TH["gas"] * co2) / 0.9)
            b.gen(z, "dsr", float(c["dsr"]), DSR_PRICE)
            if float(c["idsr"]) * sc.flex_load > 1:
                b.store(z, "idsr", float(c["idsr"]) * sc.flex_load, IDSR_HOURS, 0.99, 0.99)
        b.store(z, "pumped", ps * p.hydro_factor, A.PS_HOURS.get(z, A.PS_HOURS_DEFAULT), A.PS_EFF**0.5, A.PS_EFF**0.5)
    ntc = {k: v * p.ntc_factor for k, v in A.physical_ntc(wy).items()}
    if "flex" in use2030:
        ntc = {k: v * sc.ntc for k, v in data["ntc"].items()}
    return b.system(pd.DataFrame(demand, index=index), A.links_from(ntc))


def scenarios() -> list[Scenario]:
    de_delay = {"solar": 175_000.0, "wind_on": 85_000.0, "wind_off": 20_000.0}
    delayed = {"solar": 0.85, "wind_on": 0.85, "wind_off": 0.8}
    return [
        Scenario("central"),
        Scenario("gas_low", gas=22.0),
        Scenario("gas_high", gas=55.0),
        Scenario("co2_low", co2=70.0),
        Scenario("co2_high", co2=140.0),
        Scenario("res_delayed", res=delayed, res_de=de_delay),
        Scenario("availability_hist", hist_availability=True),
        Scenario("demand_low", demand=0.9),
        Scenario("demand_high", demand=1.08),
        Scenario("flex_low", battery=0.4, home_share=0.0, flex_load=0.3),
        Scenario("flex_high", battery=1.5, home_share=1.0, flex_load=1.3),
        Scenario("grid_low", ntc=0.7),
        Scenario("coal_exit_de", coal_de=0.0),
        Scenario("flh_low", flh=0.9),
    ]
