"""Download prices, load, generation, installed capacity and physical flows for 2023-2025."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from de2030 import entsoe as E  # noqa: E402

RAW = ROOT / "data" / "raw" / "entsoe"
YEARS = tuple(int(a) for a in sys.argv[1:]) or (2023, 2024, 2025)
INTERNAL = [("DE", "FR"), ("DE", "NL"), ("DE", "BE"), ("DE", "AT"), ("DE", "CH"), ("DE", "CZ"), ("DE", "PL"),
            ("DE", "DK"), ("FR", "BE"), ("FR", "CH"), ("NL", "BE"), ("NL", "DK"), ("AT", "CH"), ("AT", "CZ"),
            ("CZ", "PL")]
EXTERNAL = [("DE", "NO2"), ("DE", "SE4"), ("FR", "ES"), ("FR", "GB"), ("FR", "IT"), ("NL", "GB"), ("NL", "NO2"),
            ("BE", "GB"), ("AT", "IT"), ("AT", "HU"), ("AT", "SI"), ("CH", "IT"), ("CZ", "SK"), ("PL", "SE4"),
            ("PL", "SK"), ("PL", "LT"), ("DK", "NO2"), ("DK", "SE3"), ("DK", "SE4"), ("DK", "GB")]

failed = []


def run(name, params, year, monthly=False):
    try:
        d = E.fetch_year(RAW / f"{name}_{year}.parquet", params, year, monthly)
        print(name, year, len(d), flush=True)
    except Exception as exc:
        failed.append((name, year))
        print("FAIL", name, year, exc, flush=True)


def eics(z):
    return E.ZONES.get(z) or [E.OUTSIDE[z]]


for y in YEARS:
    for z, codes in E.ZONES.items():
        for i, c in enumerate(codes):
            s = f"{z}{i}"
            run(f"da_{s}", {"documentType": "A44", "in_Domain": c, "out_Domain": c}, y)
            run(f"load_{s}", {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": c}, y)
            run(f"gen_{s}", {"documentType": "A75", "processType": "A16", "in_Domain": c}, y, monthly=True)
            run(f"cap_{s}", {"documentType": "A68", "processType": "A33", "in_Domain": c}, y)
    for a, b in INTERNAL + EXTERNAL:
        for i, ca in enumerate(eics(a)):
            for j, cb in enumerate(eics(b)):
                run(f"flow_{a}{i}_{b}{j}", {"documentType": "A11", "out_Domain": ca, "in_Domain": cb}, y)
                run(f"flow_{b}{j}_{a}{i}", {"documentType": "A11", "out_Domain": cb, "in_Domain": ca}, y)
print("failed:", failed)
sys.exit(1 if failed else 0)
