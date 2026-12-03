"""Figures for the README and the memo, drawn from the files in results/."""
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from de2030 import assemble as A  # noqa: E402

RES, FIG = ROOT / "results", ROOT / "figures"
BLUE, ORANGE, GREY = "#1f5f99", "#d9822b", "#8a8a8a"
NAMES = {"gas_low": "Gas 22 EUR/MWh", "gas_high": "Gas 55 EUR/MWh", "co2_low": "CO2 70 EUR/t",
         "co2_high": "CO2 140 EUR/t", "res_delayed": "Renewables delayed", "availability_hist": "Thermal availability 80%",
         "demand_low": "Demand -10%", "demand_high": "Demand +8%", "flex_low": "Less flexibility",
         "flex_high": "More flexibility", "grid_low": "Interconnection -30%", "coal_exit_de": "German coal exit",
         "flh_low": "Wind and solar yield -10%"}


def save(fig, name):
    if not fig.legends:
        fig.tight_layout()
    for suffix in ("pdf", "png"):
        fig.savefig(FIG / f"{name}.{suffix}", dpi=160)
    plt.close(fig)


def backtest():
    fig, axes = plt.subplots(1, 3, figsize=(9.5, 3.0), sharey=True)
    for ax, year in zip(axes, (2023, 2024, 2025)):
        model = pd.read_parquet(RES / f"backtest_price_{year}.parquet")["DE"]
        actual = A.year_data(year).tables["DE"]["price"].dropna()
        for series, label, colour in ((actual, "actual", GREY), (model, "model", BLUE)):
            ax.plot(np.linspace(0, 100, len(series)), np.sort(series.to_numpy(float))[::-1], label=label, color=colour)
        ax.set_title(str(year) + (" (calibration)" if year == 2023 else " (out of sample)"), fontsize=10)
        ax.set_ylim(-50, 250)
        ax.set_xlabel("share of hours, %")
    axes[0].set_ylabel("German day-ahead price, EUR/MWh")
    axes[0].legend(frameon=False)
    save(fig, "backtest_duration")


def sensitivities(d):
    mean = d.groupby("scenario")["price_mean"].mean()
    delta = (mean.drop("central") - mean["central"]).sort_values(key=np.abs)
    fig, ax = plt.subplots(figsize=(7.5, 4.2))
    ax.barh([NAMES[k] for k in delta.index], delta, color=[ORANGE if v > 0 else BLUE for v in delta])
    for i, v in enumerate(delta):
        ax.text(v + (1 if v > 0 else -1), i, f"{v:+.0f}", va="center", ha="left" if v > 0 else "right", fontsize=8)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlim(delta.min() - 12, delta.max() + 12)
    ax.set_xlabel(f"change in mean German price against central ({mean['central']:.0f} EUR/MWh)")
    save(fig, "sensitivities")


def capture(d):
    actual = pd.read_csv(RES / "backtest_capture_DE.csv")
    c = d[d["scenario"] == "central"]
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.3), sharey=True)
    for ax, tech, title in zip(axes, ("solar", "wind_on"), ("Solar", "Onshore wind")):
        a = actual[actual["tech"] == tech]
        ax.bar([str(y) for y in a["year"]], a["capture_rate_actual"], color=GREY, label="actual")
        labels = [f"2030\nwy {y}" for y in c["weather_year"]]
        x = np.arange(len(labels)) + 3
        ax.bar(x - 0.2, c[f"capture_{tech}"] / c["price_mean"], width=0.4, color=BLUE, label="2030 model")
        ax.bar(x + 0.2, c[f"capture_{tech}_mu"] / c["price_mean_mu"], width=0.4, color=ORANGE,
               label="2030 with mark-up")
        ax.set_xticks(list(range(6)), [str(y) for y in a["year"]] + labels, fontsize=8)
        ax.set_title(title, fontsize=10)
    axes[0].set_ylabel("capture rate")
    fig.legend(*axes[0].get_legend_handles_labels(), loc="lower center", ncol=3, frameon=False, fontsize=8)
    fig.subplots_adjust(bottom=0.2)
    save(fig, "capture_rates")


def day_profile():
    now = A.year_data(2025).tables["DE"]["price"]
    future = pd.concat([pd.read_parquet(RES / f"central2030_price_wy{y}.parquet")["DE"] for y in (2023, 2024, 2025)])
    fig, axes = plt.subplots(1, 2, figsize=(8.5, 3.0), sharey=True)
    for ax, months, title in zip(axes, ((12, 1, 2), (5, 6, 7)), ("December to February", "May to July")):
        for series, label, colour in ((now, "2025 actual", GREY), (future, "2030 central", BLUE)):
            s = series[series.index.month.isin(months)]
            ax.plot(s.groupby(s.index.hour).median(), label=label, color=colour)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("hour (UTC)")
    axes[0].set_ylabel("median price, EUR/MWh")
    axes[0].legend(frameon=False)
    save(fig, "day_profile")


def main():
    FIG.mkdir(exist_ok=True)
    d = pd.read_csv(RES / "scenarios_2030.csv")
    d = d[d["zone"] == "DE"]
    backtest()
    sensitivities(d)
    capture(d)
    day_profile()


if __name__ == "__main__":
    main()
