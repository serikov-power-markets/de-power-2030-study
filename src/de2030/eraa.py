"""2030 assumptions read from the ERAA 2025 public data (ENTSO-E, final version, National Estimates).

`extract` reads the raw downloads once and writes small tables to data/assumptions/, which are committed,
so that the scenarios can be re-run without the raw files.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "eraa2025"
OUT = ROOT / "data" / "assumptions"
DASH = RAW / "Dashboard_RawData" / "ERAA_2025_DashboardRawData1" / "Dashboard Raw Data"
NODES = {"DE00": "DE", "FR00": "FR", "NL00": "NL", "NLLL": "NL", "BE00": "BE", "BEOF": "BE", "AT00": "AT",
         "CH00": "CH", "CZ00": "CZ", "PL00": "PL", "DKW1": "DK", "DKE1": "DK"}
TECH = {"Solar PV rooftop industrial": "solar", "Solar PV rooftop residential": "solar",
        "Solar PV utility non-tracking": "solar", "Solar PV utility tracking": "solar", "Solar (PV)": "solar",
        "Wind onshore": "wind_on", "Wind offshore fixed": "wind_off", "Wind offshore floating": "wind_off",
        "Natural gas": "gas", "Hard coal": "coal", "Lignite": "lignite", "Light oil": "oil", "Heavy oil": "oil",
        "Nuclear": "nuclear", "Hydrogen": "hydrogen", "DSR": "dsr", "Electrolyser": "electrolyser",
        "Power to heat": "p2h", "EV - iDSR": "idsr", "HP - iDSR": "idsr", "Reservoir": "reservoir", "Pondage": "reservoir",
        "Open loop pumping": "pumped", "Closed loop pumping": "pumped", "Run of river": "ror"}
# border name in the NTC workbook -> model zone
NTC_NODES = {**NODES, "PLI0": "PL", "PLE0": "PL"}


def _final(df: pd.DataFrame, year_col: str) -> pd.DataFrame:
    version = next(c for c in df.columns if c.replace(" ", "_").lstrip("﻿") == "data_version")
    return df[(df[version] == "ERAA 2025 final") & (df[year_col] == 2030)]


def capacities() -> pd.DataFrame:
    g = _final(pd.read_csv(DASH / "GenerationCapacities.csv", encoding="utf-8-sig", encoding_errors="replace"),
               "Target year")
    g = g[g["Market_Node"].isin(NODES) & g["Technology"].isin(TECH)]
    g = g[g["Operational_Status"].fillna("Available on market").str.startswith("Available on market")
          | g["Technology"].str.startswith("Solar")]
    g = g.assign(zone=g["Market_Node"].map(NODES), tech=g["Technology"].map(TECH))
    return g.pivot_table(index="zone", columns="tech", values="Value", aggfunc="sum").fillna(0.0).round(1)


def demand() -> pd.Series:
    a = pd.read_csv(DASH / "Aggregated_Demand.csv", encoding="utf-8-sig")
    a.columns = [c.strip() for c in a.columns]
    a = _final(a, "Target_Year")
    a = a[a["Market_Node"].isin(NODES) & (a["Measure"] == "Annual Demand (TWh)") & (a["Measure_Type"] == "AVG")]
    return a.assign(zone=a["Market_Node"].map(NODES)).groupby("zone")["Value"].sum().rename("demand_TWh").round(2)


def batteries() -> pd.DataFrame:
    b = pd.read_csv(DASH / "Batteries additional information.csv", encoding_errors="replace")
    b = b[(b["data_version"] == "ERAA 2025 final") & (b["TARGET_YEAR"] == 2030) & b["MARKET_NODE"].isin(NODES)]
    b = b.assign(zone=b["MARKET_NODE"].map(NODES),
                 kind=b["OP_STAT"].str.startswith("Available").map({True: "market", False: "home"}))
    b = b[(b["kind"] == "market") | b["OP_STAT"].str.contains("battery dispatch")]
    t = b.groupby(["zone", "kind"])[["MAX LOAD CAP (MW)", "STORAGE CAPACITY (MWh)"]].sum()
    return t.rename(columns={"MAX LOAD CAP (MW)": "power_MW", "STORAGE CAPACITY (MWh)": "energy_MWh"}).round(1)


def ntc() -> pd.DataFrame:
    import openpyxl

    wb = openpyxl.load_workbook(RAW / "NTCs" / "NTCs" / "NTCs Consolidated TY2030.xlsx", read_only=True,
                                data_only=True)
    totals: dict[tuple[str, str], float] = {}
    for sheet in ("HVAC", "HVDC"):
        rows = list(wb[sheet].iter_rows(values_only=True))
        header = next(r for r in rows if r[0] == "Interconnection")
        start = next(i for i, r in enumerate(rows) if r[0] == "Date")
        values = pd.DataFrame([r[2:] for r in rows[start + 1:]]).apply(pd.to_numeric, errors="coerce")
        for j, name in enumerate(header[2:]):
            if not name:
                continue
            a, b = name.split("-")[0], name.split("-")[-1]
            if a in NTC_NODES and b in NTC_NODES and NTC_NODES[a] != NTC_NODES[b]:
                mean = float(values[j].mean())
                if mean > 0:
                    key = (NTC_NODES[a], NTC_NODES[b])
                    totals[key] = totals.get(key, 0.0) + mean
    return pd.DataFrame([(a, b, round(v)) for (a, b), v in sorted(totals.items())], columns=["from", "to", "MW"])


# average forced outage rates for target year 2030, ERAA 2025 Annex 1, Table 5
FORCED_OUTAGE = {"coal": 0.087, "gas": 0.062, "nuclear": 0.047, "lignite": 0.073, "oil": 0.071, "hydrogen": 0.062}
MAINTENANCE = {"Gas": "gas", "Hard coal": "coal", "Lignite": "lignite", "Light oil": "oil", "Heavy oil": "oil",
               "Hydrogen": "hydrogen"}


def maintenance() -> pd.DataFrame:
    """Mean capacity in planned maintenance by zone, technology and month of 2030."""
    m = pd.read_csv(DASH / "Maintenance_profile.csv", encoding="utf-8-sig")
    m = m[m["Bidding Zone"].isin(NODES) & m["Technology"].isin(MAINTENANCE)]
    m = m.assign(date=pd.to_datetime(m["Date"], format="%d/%m/%Y"))
    m = m[m["date"].dt.year == 2030]
    m = m.assign(zone=m["Bidding Zone"].map(NODES), tech=m["Technology"].map(MAINTENANCE), month=m["date"].dt.month)
    daily = m.groupby(["zone", "tech", "month", "date"])["Maintenance (GW)"].sum()
    return (daily.groupby(["zone", "tech", "month"]).mean() * 1000.0).rename("maintenance_MW").round(1).reset_index()


def extract() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    capacities().to_csv(OUT / "eraa2025_capacity_2030_MW.csv")
    demand().to_csv(OUT / "eraa2025_demand_2030.csv")
    batteries().to_csv(OUT / "eraa2025_batteries_2030.csv")
    ntc().to_csv(OUT / "eraa2025_ntc_2030.csv", index=False)
    maintenance().to_csv(OUT / "eraa2025_maintenance_2030_MW.csv", index=False)


def load() -> dict:
    return {"cap": pd.read_csv(OUT / "eraa2025_capacity_2030_MW.csv", index_col="zone"),
            "demand": pd.read_csv(OUT / "eraa2025_demand_2030.csv", index_col="zone")["demand_TWh"],
            "bat": pd.read_csv(OUT / "eraa2025_batteries_2030.csv").set_index(["zone", "kind"]),
            "maint": pd.read_csv(OUT / "eraa2025_maintenance_2030_MW.csv").set_index(
                ["zone", "tech", "month"])["maintenance_MW"],
            "ntc": {(r["from"], r["to"]): float(r["MW"])
                    for _, r in pd.read_csv(OUT / "eraa2025_ntc_2030.csv").iterrows()}}
