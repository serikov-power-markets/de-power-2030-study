"""Independent formulations of the dispatch problem in Pyomo and in GAMS, for verification against PyPSA.

Both are written from the equations, not generated from the PyPSA model; they share only the input data
object `System`. The GAMS model is kept within the size limits of the demo licence.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pyomo.environ as pyo

from .model import DUMP_PRICE, VOLL, System


class GamsLicenceError(RuntimeError):
    pass


def reduce(s: System, zones: list[str], hours: int, start: int = 0) -> System:
    """A small extract: some zones, some hours, monthly water budgets scaled to the window."""
    idx = s.index[start:start + hours]
    gens = s.gens[s.gens["zone"].isin(zones)].copy()
    gens["e_budget"] = gens["e_budget"] * hours / len(s.index)
    storage = s.storage[s.storage["zone"].isin(zones)]
    links = s.links[s.links["from"].isin(zones) & s.links["to"].isin(zones)]
    return System(idx, list(zones), s.demand.loc[idx, zones], gens, s.p_max.loc[idx, gens.index],
                  s.p_min.loc[idx, gens.index], storage=storage, links=links)


def solve_pyomo(s: System) -> dict:
    T = range(len(s.index))
    G, S, L, Z = list(s.gens.index), list(s.storage.index), list(s.links.index), s.zones
    hi, lo = {g: s.p_max[g].to_numpy() for g in G}, {g: s.p_min[g].to_numpy() for g in G}
    st, lk, gd = s.storage, s.links, s.gens
    m = pyo.ConcreteModel()
    m.p = pyo.Var(G, T, bounds=lambda m, g, t: (float(lo[g][t]), float(hi[g][t])))
    m.shed = pyo.Var(Z, T, bounds=(0, 1e6))
    m.dump = pyo.Var(Z, T, bounds=(0, 1e6))
    m.ch = pyo.Var(S, T, bounds=lambda m, k, t: (0, float(st.at[k, "p_nom"])))
    m.dis = pyo.Var(S, T, bounds=lambda m, k, t: (0, float(st.at[k, "p_nom"])))
    m.soc = pyo.Var(S, T, bounds=lambda m, k, t: (0, float(st.at[k, "p_nom"] * st.at[k, "hours"])))
    m.f = pyo.Var(L, T, bounds=lambda m, j, t: (0, float(lk.at[j, "p_nom"])))
    m.obj = pyo.Objective(expr=sum(gd.at[g, "cost"] * m.p[g, t] for g in G for t in T)
                          + sum(VOLL * m.shed[z, t] - DUMP_PRICE * m.dump[z, t] for z in Z for t in T)
                          + sum(st.at[k, "cost"] * m.dis[k, t] for k in S for t in T)
                          + sum(lk.at[j, "cost"] * m.f[j, t] for j in L for t in T))

    def balance(m, z, t):
        return (sum(m.p[g, t] for g in G if gd.at[g, "zone"] == z) + m.shed[z, t] - m.dump[z, t]
                + sum(m.dis[k, t] - m.ch[k, t] for k in S if st.at[k, "zone"] == z)
                + sum(m.f[j, t] for j in L if lk.at[j, "to"] == z)
                - sum(m.f[j, t] for j in L if lk.at[j, "from"] == z) == float(s.demand[z].iloc[t]))

    m.balance = pyo.Constraint(Z, T, rule=balance)
    last = len(s.index) - 1
    m.state = pyo.Constraint(S, T, rule=lambda m, k, t: m.soc[k, t] == m.soc[k, t - 1 if t else last]
                             + st.at[k, "eta_store"] * m.ch[k, t] - m.dis[k, t] / st.at[k, "eta_dispatch"])
    budget = [g for g in G if np.isfinite(gd.at[g, "e_budget"])]
    m.budget = pyo.Constraint(budget, rule=lambda m, g: sum(m.p[g, t] for t in T) <= float(gd.at[g, "e_budget"]))
    m.dual = pyo.Suffix(direction=pyo.Suffix.IMPORT)
    res = pyo.SolverFactory("appsi_highs").solve(m)
    if res.solver.termination_condition != pyo.TerminationCondition.optimal:
        raise RuntimeError(f"Pyomo: {res.solver.termination_condition}")
    price = pd.DataFrame({z: [m.dual[m.balance[z, t]] for t in T] for z in Z}, index=s.index)
    return {"objective": float(pyo.value(m.obj)), "price": price}


def _table(name: str, rows: dict) -> str:
    body = "\n".join(f"{k} {float(v):.8f}" for k, v in rows.items())
    return f"Parameter {name} /\n{body}\n/;\n"


def write_gams(s: System, path: Path) -> None:
    gname = {g: f"g{i}" for i, g in enumerate(s.gens.index)}
    sname = {k: f"s{i}" for i, k in enumerate(s.storage.index)}
    lname = {j: f"l{i}" for i, j in enumerate(s.links.index)}
    T = [f"t{i}" for i in range(len(s.index))]
    out = ["$title zonal dispatch, verification of the PyPSA model", "$offlisting",
           "Set t / t0*t%d /;" % (len(T) - 1), "Set z / %s /;" % ", ".join(s.zones),
           "Set g / %s /;" % ", ".join(gname.values())]
    out.append("Set s / %s /;" % ", ".join(sname.values()))
    out.append("Set l / %s /;" % ", ".join(lname.values()))
    out.append("Set gz(g,z) / %s /;" % ", ".join(f"{gname[g]}.{s.gens.at[g, 'zone']}" for g in s.gens.index))
    out.append("Set sz(s,z) / %s /;" % ", ".join(f"{sname[k]}.{s.storage.at[k, 'zone']}" for k in s.storage.index))
    out.append("Set lfrom(l,z) / %s /;" % ", ".join(f"{lname[j]}.{s.links.at[j, 'from']}" for j in s.links.index))
    out.append("Set lto(l,z) / %s /;" % ", ".join(f"{lname[j]}.{s.links.at[j, 'to']}" for j in s.links.index))
    out.append(_table("c(g)", {gname[g]: s.gens.at[g, "cost"] for g in s.gens.index}))
    out.append(_table("hi(g,t)", {f"{gname[g]}.{T[i]}": v for g in s.gens.index for i, v in enumerate(s.p_max[g])}))
    out.append(_table("lo(g,t)", {f"{gname[g]}.{T[i]}": v for g in s.gens.index for i, v in enumerate(s.p_min[g])}))
    out.append(_table("d(z,t)", {f"{z}.{T[i]}": v for z in s.zones for i, v in enumerate(s.demand[z])}))
    for par, col in (("pst(s)", "p_nom"), ("hrs(s)", "hours"), ("es(s)", "eta_store"), ("ed(s)", "eta_dispatch"),
                     ("cs(s)", "cost")):
        out.append(_table(par, {sname[k]: s.storage.at[k, col] for k in s.storage.index}))
    out.append(_table("ntc(l)", {lname[j]: s.links.at[j, "p_nom"] for j in s.links.index}))
    out.append(_table("cl(l)", {lname[j]: s.links.at[j, "cost"] for j in s.links.index}))
    budget = {gname[g]: s.gens.at[g, "e_budget"] for g in s.gens.index if np.isfinite(s.gens.at[g, "e_budget"])}
    out.append("Set gb(g) / %s /;" % ", ".join(budget))
    out.append(_table("bud(g)", budget))
    out.append(f"""Scalar voll / {VOLL} /, dumpprice / {DUMP_PRICE} /;
Free variable cost;
Variable p(g,t);
Positive variables shed(z,t), dump(z,t), ch(s,t), dis(s,t), soc(s,t), f(l,t);
p.lo(g,t) = lo(g,t);
p.up(g,t) = hi(g,t);
ch.up(s,t) = pst(s);
dis.up(s,t) = pst(s);
soc.up(s,t) = pst(s)*hrs(s);
f.up(l,t) = ntc(l);
Equations obj, balance(z,t), state(s,t), budget(g);
obj.. cost =e= sum((g,t), c(g)*p(g,t)) + sum((z,t), voll*shed(z,t) - dumpprice*dump(z,t))
             + sum((s,t), cs(s)*dis(s,t)) + sum((l,t), cl(l)*f(l,t));
balance(z,t).. sum(g$gz(g,z), p(g,t)) + shed(z,t) - dump(z,t) + sum(s$sz(s,z), dis(s,t) - ch(s,t))
             + sum(l$lto(l,z), f(l,t)) - sum(l$lfrom(l,z), f(l,t)) =e= d(z,t);
state(s,t).. soc(s,t) =e= soc(s,t--1) + es(s)*ch(s,t) - dis(s,t)/ed(s);
budget(g)$gb(g).. sum(t, p(g,t)) =l= bud(g);
Model dispatch / all /;
Solve dispatch using lp minimizing cost;
abort$(dispatch.modelstat <> 1) "not optimal";
File res / "result.csv" /;
res.pc = 5; res.nd = 6; res.pw = 255;
put res;
put "objective", "all", cost.l /;
loop((z,t), put z.tl, t.tl, balance.m(z,t) /;);
putclose res;
""")
    path.write_text("\n".join(out), encoding="ascii")


def solve_gams(s: System, workdir: Path, gams_exe: Path) -> dict:
    workdir.mkdir(parents=True, exist_ok=True)
    write_gams(s, workdir / "dispatch.gms")
    run = subprocess.run([str(gams_exe), "dispatch.gms", "lo=2"], cwd=workdir, capture_output=True, text=True,
                         timeout=600)
    (workdir / "gams_console.log").write_text(run.stdout, encoding="utf-8")
    if run.returncode == 7:
        raise GamsLicenceError("GAMS licence missing or expired")
    if run.returncode != 0:
        raise RuntimeError(f"GAMS return code {run.returncode}; see {workdir / 'gams_console.log'}")
    raw = pd.read_csv(workdir / "result.csv", header=None, names=["a", "b", "v"])
    objective = float(raw.loc[raw["a"].str.strip() == "objective", "v"].iloc[0])
    body = raw[raw["a"].str.strip() != "objective"].copy()
    body["t"] = body["b"].str.strip().str[1:].astype(int)
    price = body.assign(z=body["a"].str.strip()).pivot(index="t", columns="z", values="v")
    price.index = s.index
    return {"objective": objective, "price": price[s.zones].astype(float)}
