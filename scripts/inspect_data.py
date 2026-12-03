"""Coverage and plausibility report of the processed inputs, written to results/data_quality.csv."""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from de2030 import data as D  # noqa: E402

rows = []
for y in (2023, 2024, 2025):
    tables, cap, fl = D.build(y)
    for z, t in tables.items():
        gen = t[["wind_on", "wind_off", "solar", "ror", "other", "nuclear", "lignite", "coal", "gas", "oil", "hydro_res", "ps_gen"]]
        rows.append({"year": y, "zone": z, "load_TWh": t.load.sum() / 1e6, "gen_TWh": gen.sum().sum() / 1e6,
                     "correction_TWh": t.correction.sum() / 1e6, "export_outside_TWh": t.net_export_outside.sum() / 1e6,
                     "price_mean": t.price.mean(), "price_missing_h": int(t.price.isna().sum()),
                     "load_missing_h": int(t.load.isna().sum()),
                     **{f"{k}_TWh": gen[k].sum() / 1e6 for k in ("nuclear", "lignite", "coal", "gas", "solar", "wind_on", "hydro_res", "ps_gen")},
                     "solar_cap_GW": cap.loc[z].get("solar", 0) / 1e3, "gas_cap_GW": cap.loc[z].get("gas", 0) / 1e3,
                     "gas_max_GW": t.gas.max() / 1e3})
r = pd.DataFrame(rows).round(2)
r.to_csv(ROOT / "results" / "data_quality.csv", index=False)
pd.set_option("display.width", 300)
print(r.to_string(index=False))
