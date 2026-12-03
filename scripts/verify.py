"""PyPSA against independent Pyomo and GAMS formulations on extracts of the real 2030 system."""
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from de2030 import eraa, fuels, future as F, model as M, verify as V  # noqa: E402
from backtest import chosen  # noqa: E402

GAMS = Path(os.environ.get("GAMS_EXE", str(Path.home() / "tools" / "GAMS" / "54" / "gams.exe")))


def main():
    f = fuels.monthly_prices(ROOT / "data" / "raw" / "fuels")
    p, data = chosen(), eraa.load()
    rows = []
    cases = [("3 zones, 48 h, January", ["DE", "FR", "AT"], 1, 48, 240),
             ("3 zones, 48 h, July", ["DE", "NL", "PL"], 7, 48, 240),
             ("9 zones, 168 h, January", F.A.ZONES, 1, 168, 0)]
    for label, zones, month, hours, start in cases:
        s = V.reduce(F.system(2025, month, F.Scenario(), p, f, data=data), list(zones), hours, start)
        a, b = M.solve(s), V.solve_pyomo(s)
        diff = (a["price"][s.zones].to_numpy() - b["price"][s.zones].to_numpy())
        row = {"case": label, "pypsa_objective": a["objective"], "pyomo_objective": b["objective"],
               "pyomo_relative_difference": abs(a["objective"] - b["objective"]) / abs(a["objective"]),
               "hours_with_price_difference_above_0.01": int((np.abs(diff) > 0.01).any(axis=1).sum()),
               "mean_price_difference": float(diff.mean()), "gams": "not run"}
        if len(zones) == 3:
            try:
                c = V.solve_gams(s, ROOT / "data" / "processed" / "gams" / f"m{month:02d}", GAMS)
                row["gams"] = "run"
                row["gams_objective"] = c["objective"]
                row["gams_relative_difference"] = abs(a["objective"] - c["objective"]) / abs(a["objective"])
            except V.GamsLicenceError as exc:
                row["gams"] = str(exc)
            except FileNotFoundError:
                row["gams"] = "GAMS not installed"
        rows.append(row)
        print(row, flush=True)
    pd.DataFrame(rows).to_csv(ROOT / "results" / "verification.csv", index=False)


if __name__ == "__main__":
    main()
