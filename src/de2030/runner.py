"""Run monthly problems with on-disk checkpoints; waits for free memory and retries after failures."""
from __future__ import annotations

import ctypes
import gc
import time
from pathlib import Path

import pandas as pd

from . import model as M

MIN_FREE_GB = 1.2
KEYS = ("price", "gen", "storage", "flow")


def free_gb() -> float:
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "avail", "tpf", "apf", "tv", "av", "aev")]

    if not hasattr(ctypes, "windll"):
        return 99.0
    s = Status()
    s.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return s.avail / 2**30


def wait_for_memory(need: float = MIN_FREE_GB) -> None:
    waited = 0
    while free_gb() < need:
        if waited % 600 == 0:
            print(f"waiting for memory: {free_gb():.1f} GB free, need {need}", flush=True)
        time.sleep(30)
        waited += 30


def _load(directory: Path, month: int) -> dict[str, pd.DataFrame]:
    return {k: pd.read_parquet(directory / f"{month:02d}_{k}.parquet") for k in KEYS}


def month_result(build, directory: Path, month: int) -> dict[str, pd.DataFrame]:
    """Solve or load one month; `<month>.done` marks a complete result and holds the objective value."""
    directory.mkdir(parents=True, exist_ok=True)
    done = directory / f"{month:02d}.done"
    if done.exists():
        return _load(directory, month)
    for attempt in range(60):
        wait_for_memory()
        try:
            r = M.solve(build(month))
            break
        except Exception as exc:
            text = f"{type(exc).__name__}: {exc}"
            memory = isinstance(exc, MemoryError) or any(w in text.lower() for w in ("memory", "alloc"))
            if not memory and attempt >= 1:
                raise
            print(f"retry {attempt + 1} for {directory.name} month {month}: {text[:200]}", flush=True)
            gc.collect()
            time.sleep(60 if memory else 5)
    else:
        raise RuntimeError("still failing for lack of memory after 60 attempts")
    for k in KEYS:
        df = r[k].astype("float32")
        df.columns = [str(c) for c in df.columns]
        df.to_parquet(directory / f"{month:02d}_{k}.parquet")
    done.write_text(f"{r['objective']:.2f}")
    gc.collect()
    return _load(directory, month)


def year_result(build, directory: Path) -> dict[str, pd.DataFrame]:
    """`build(month)` returns the System of that month."""
    parts = [month_result(build, directory, m) for m in range(1, 13)]
    return {k: pd.concat([p[k] for p in parts]).fillna(0.0) for k in KEYS}
