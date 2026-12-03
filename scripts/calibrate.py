"""Grid search of the two free parameters on 2023 only; 2024 and 2025 stay out of sample."""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from de2030 import assemble as A, fuels, runner  # noqa: E402


def main():
    f = fuels.monthly_prices(ROOT / "data" / "raw" / "fuels")
    actual = A.year_data(2023).tables
    rows = []
    # round 1 (results/calibration_2023_round1.csv) fixed the availability at 0.80
    for q, nf, hf in itertools.product((0.15, 0.25), (0.6, 0.8, 1.0), (0.6, 1.0)):
            p = A.Params(q, 0.80, nf, hf)
            out = ROOT / "data" / "processed" / "calib" / p.tag
            r = runner.year_result(lambda m: A.backtest_system(2023, m, p, f), out)
            row = {"mustrun_q": q, "availability": 0.80, "ntc_factor": nf, "hydro_factor": hf}
            for z in A.ZONES:
                e = r["price"][z].to_numpy() - actual[z]["price"].to_numpy()
                row[f"mae_{z}"] = float(np.nanmean(np.abs(e)))
            e = r["price"]["DE"] - actual["DE"]["price"]
            row["bias_DE"] = float(e.mean())
            row["corr_DE"] = float(r["price"]["DE"].corr(actual["DE"]["price"]))
            row["mae_mean"] = float(np.mean([row[f"mae_{z}"] for z in A.ZONES]))
            rows.append(row)
            print({k: round(v, 2) for k, v in row.items()}, flush=True)
            pd.DataFrame(rows).round(3).to_csv(ROOT / "results" / "calibration_2023.csv", index=False)


if __name__ == "__main__":
    main()
