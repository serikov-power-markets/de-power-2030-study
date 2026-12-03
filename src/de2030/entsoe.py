"""ENTSO-E Transparency Platform downloads, one parquet file per series and year.

The token is read from ENTSOE_TOKEN or ~/.entsoe_token and is never written to disk or logged.
"""
from __future__ import annotations

import io
import os
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pandas as pd
import requests

URL = "https://web-api.tp.entsoe.eu/api"
ZONES = {
    "DE": ["10Y1001A1001A82H"], "FR": ["10YFR-RTE------C"], "NL": ["10YNL----------L"],
    "BE": ["10YBE----------2"], "AT": ["10YAT-APG------L"], "CH": ["10YCH-SWISSGRIDZ"],
    "CZ": ["10YCZ-CEPS-----N"], "PL": ["10YPL-AREA-----S"],
    "DK": ["10YDK-1--------W", "10YDK-2--------M"],
}
OUTSIDE = {
    "NO2": "10YNO-2--------T", "SE3": "10Y1001A1001A46L", "SE4": "10Y1001A1001A47J",
    "GB": "10YGB----------A", "ES": "10YES-REE------0", "IT": "10Y1001A1001A73I",
    "HU": "10YHU-MAVIR----U", "SI": "10YSI-ELES-----O", "SK": "10YSK-SEPS-----K",
    "LT": "10YLT-1001A0008Q",
}
PSR = {"B01": "biomass", "B02": "lignite", "B03": "coal_gas", "B04": "gas", "B05": "coal", "B06": "oil",
       "B07": "oil_shale", "B08": "peat", "B09": "geothermal", "B10": "hydro_ps", "B11": "hydro_ror",
       "B12": "hydro_res", "B13": "marine", "B14": "nuclear", "B15": "other_re", "B16": "solar",
       "B17": "waste", "B18": "wind_off", "B19": "wind_on", "B20": "other", "B25": "battery"}
STEP = {"PT15M": 15, "PT30M": 30, "PT60M": 60, "P7D": 10080, "P1Y": 525600}


def _token() -> str:
    return os.environ.get("ENTSOE_TOKEN") or (Path.home() / ".entsoe_token").read_text().strip()


def parse(xml: bytes) -> list[tuple]:
    """Rows (ts_utc, series, value). Repeated values omitted by the A03 curve type are filled in."""
    root = ET.fromstring(xml)
    ns = {"n": root.tag.split("}")[0].strip("{")}
    rows: list[tuple] = []
    for ts in root.findall("n:TimeSeries", ns):
        psr = ts.find(".//n:MktPSRType/n:psrType", ns)
        key = PSR.get(psr.text, psr.text) if psr is not None else ""
        if ts.find("n:outBiddingZone_Domain.mRID", ns) is not None and psr is not None:
            key += "_consumption"
        # day-ahead documents of some zones also carry a second, separate auction (sequence 2): skip it
        seq = ts.find("n:classificationSequence_AttributeInstanceComponent.position", ns)
        if seq is not None and seq.text != "1" and ts.find(".//n:price.amount", ns) is not None:
            continue
        curve = ts.find("n:curveType", ns)
        for p in ts.findall("n:Period", ns):
            start = pd.Timestamp(p.find("n:timeInterval/n:start", ns).text)
            end = pd.Timestamp(p.find("n:timeInterval/n:end", ns).text)
            res = p.find("n:resolution", ns).text
            pts = {}
            for pt in p.findall("n:Point", ns):
                el = pt.find("n:price.amount", ns)
                if el is None:
                    el = pt.find("n:quantity", ns)
                pts[int(pt.find("n:position", ns).text)] = float(el.text)
            if res == "P1Y":
                rows.append((start, key, pts[1]))
                continue
            step = STEP[res]
            n = int(round((end - start).total_seconds() / 60 / step))
            a03 = curve is not None and curve.text == "A03"
            last = None
            for pos in range(1, n + 1):
                if pos in pts:
                    last = pts[pos]
                elif not a03:
                    continue
                if last is not None:
                    rows.append((start + pd.Timedelta(minutes=step * (pos - 1)), key, last))
    return rows


def _get(params: dict, retries: int = 6) -> list[bytes]:
    err = None
    for i in range(retries):
        try:
            r = requests.get(URL, params={**params, "securityToken": _token()}, timeout=240)
        except requests.RequestException as exc:  # the message may contain the URL, so keep the type only
            err = type(exc).__name__
            time.sleep(10 * (i + 1))
            continue
        if r.status_code == 200:
            if r.content[:2] == b"PK":
                z = zipfile.ZipFile(io.BytesIO(r.content))
                return [z.read(n) for n in z.namelist()]
            return [r.content]
        if r.status_code == 400 and b"No matching data" in r.content:
            return []
        err = f"HTTP {r.status_code}"
        time.sleep(15 * (i + 1))
    raise RuntimeError(f"ENTSO-E request failed ({err}) for document {params.get('documentType')}")


def fetch_year(path: Path, params: dict, year: int, monthly: bool = False) -> pd.DataFrame:
    if path.exists():
        return pd.read_parquet(path)
    edges = pd.date_range(f"{year}-01-01", f"{year + 1}-01-01", freq="MS" if monthly else "YS")
    rows: list[tuple] = []
    for a, b in zip(edges[:-1], edges[1:]):
        for doc in _get({**params, "periodStart": a.strftime("%Y%m%d0000"), "periodEnd": b.strftime("%Y%m%d0000")}):
            rows += parse(doc)
    df = pd.DataFrame(rows, columns=["ts_utc", "series", "value"])
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)
    time.sleep(0.4)
    return df
