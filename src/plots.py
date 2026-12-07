"""Step 7: summary table and early plots. Everything is saved to figures/.

Inputs: data/processed/{hourly,daily,peak}_features.parquet
"""

import matplotlib

matplotlib.use("Agg")  # draw to files, not to a screen window

import matplotlib.pyplot as plt  # plotting
import numpy as np  # math helpers
import pandas as pd  # tables

import config  # folder paths and zone list

FIG = config.ROOT / "figures"  # where the pictures go
ZONES = config.LOAD_ZONES  # the 4 zones, always in the same order
NAMES = {z: z.replace("LZ_", "").title() for z in ZONES}  # "LZ_HOUSTON" -> "Houston" for titles
COLORS = dict(zip(ZONES, ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e"]))  # one fixed color per zone
COLD_SNAP = (pd.Timestamp("2026-01-25"), pd.Timestamp("2026-01-27"))  # Jan 25-26 shaded (end is exclusive)


def load():
    """Read the three feature tables made in step 6."""
    hourly = pd.read_parquet(config.PROCESSED / "hourly_features.parquet")
    daily = pd.read_parquet(config.PROCESSED / "daily_features.parquet")
    peak = pd.read_parquet(config.PROCESSED / "peak_features.parquet")
    return hourly, daily, peak


def save(fig, name):
    """Save a figure as a PNG and close it so memory is freed."""
    fig.tight_layout()  # stop labels from overlapping
    fig.savefig(FIG / name, dpi=130)  # 130 dots per inch = sharp but not huge
    plt.close(fig)
    print("saved figures/" + name)


def summary_table(hourly):
    """1. Mean, median, std, min, max and % negative for key columns, per zone."""
    rows = []
    for zone, g in hourly.groupby("location"):  # loop over the 4 zones
        for col in ["spread", "da_price", "rt_price", "load_gw", "temp_f"]:  # loop over the 5 variables
            s = g[col]
            rows.append({
                "zone": NAMES[zone], "variable": col,
                "mean": s.mean(), "median": s.median(), "std": s.std(),
                "min": s.min(), "max": s.max(),
                "pct_negative": 100 * (s < 0).mean(),  # share of hours below zero, in percent
            })
    table = pd.DataFrame(rows).round(2)
    table.to_csv(FIG / "summary_stats.csv", index=False)
    print("saved figures/summary_stats.csv")
    print(table.to_string(index=False))
    return table


def time_series(daily):
    """2. Daily mean spread, load and temperature over the year: rows = zones, columns = variables."""
    cols = [("spread", "Daily mean spread ($/MWh)"), ("load_gw", "Daily mean load (GW)"),
            ("temp_mean", "Daily mean temp (°F)")]
    fig, axes = plt.subplots(4, 3, figsize=(16, 12), sharex=True)  # 4 rows x 3 columns, same x axis
    for i, zone in enumerate(ZONES):
        g = daily[daily["location"] == zone]  # this zone's days
        for j, (col, label) in enumerate(cols):
            ax = axes[i, j]
            ax.plot(g["op_date"], g[col], color=COLORS[zone], lw=0.9)  # the line over the year
            ax.axvspan(*COLD_SNAP, color="#6baed6", alpha=0.35, label="Jan 25–26 cold snap")  # shade the cold snap
            if col == "spread":
                ax.axhline(0, color="grey", lw=0.6)  # zero line so positive / negative is easy to see
                lo, hi = g[col].quantile([0.01, 0.99])  # clip the view, not the data
                ax.set_ylim(lo - 5, hi + 5)
            ax.set_title(f"{NAMES[zone]}: {label}", fontsize=10)
            ax.set_ylabel(label, fontsize=8)
    axes[0, 0].legend(fontsize=8, loc="upper left")
    fig.suptitle("ERCOT load zones, Oct 2025 – Sep 2026 (spread y-axis clipped to 1st–99th percentile)", fontsize=12)
    save(fig, "timeseries_spread_load_temp.png")


def binned_mean(x, y, width):
    """Average y inside equal-width bins of x, so the overall shape shows through the cloud of dots."""
    bins = np.floor(x / width) * width + width / 2  # put every x into a bin and use the bin's middle
    out = pd.DataFrame({"bin": bins, "y": y}).groupby("bin")["y"].agg(["mean", "size"])
    return out[out["size"] >= 5]  # skip bins with fewer than 5 points (too noisy to trust)


def scatter_grid(df, x, y, width, xlabel, ylabel, title, fname, alpha, unit):
    """3/4/6. Four panels (one per zone): dots, plus a red line of binned means."""
    fig, axes = plt.subplots(2, 2, figsize=(12, 9), sharey=True)  # 2x2 grid, shared y axis for fair comparison
    lo, hi = df[y].quantile([0.01, 0.99])  # 1st-99th percentile across all zones (view only)
    for ax, zone in zip(axes.flat, ZONES):
        g = df[df["location"] == zone]
        ax.scatter(g[x], g[y], s=4, alpha=alpha, color=COLORS[zone])  # one dot per hour or day
        b = binned_mean(g[x], g[y], width)  # binned averages use ALL data, including spikes
        ax.plot(b.index, b["mean"], color="black", lw=2, label=f"Mean per {width:g}{unit} bin")
        ax.axhline(0, color="grey", lw=0.6)
        ax.set_ylim(lo, hi)
        ax.set_title(NAMES[zone])
        ax.set_xlabel(xlabel)
        ax.set_ylabel(ylabel)
        ax.legend(fontsize=8)
    fig.suptitle(title + "\n(y-axis clipped to 1st–99th percentile; data and bin means unchanged)", fontsize=11)
    save(fig, fname)


def temp_vs_load(hourly):
    """5. Temperature vs load per zone, with the correlation number in each title."""
    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    corr = {}
    for ax, zone in zip(axes.flat, ZONES):
        g = hourly[hourly["location"] == zone]
        r = g["temp_f"].corr(g["load_gw"])  # Pearson correlation: -1 to +1, measures a straight-line link
        corr[zone] = r
        ax.scatter(g["temp_f"], g["load_gw"], s=3, alpha=0.15, color=COLORS[zone])
        ax.set_title(f"{NAMES[zone]}: correlation r = {r:.2f}")
        ax.set_xlabel("Temperature (°F)")
        ax.set_ylabel("Load (GW)")
    fig.suptitle("Hourly temperature vs load by zone", fontsize=12)
    save(fig, "temp_vs_load.png")
    return corr


def histograms(hourly):
    """7. How hourly spreads are spread out, per zone."""
    lo, hi = hourly["spread"].quantile([0.01, 0.99])  # same view window for all zones
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), sharex=True, sharey=True)
    for ax, zone in zip(axes.flat, ZONES):
        s = hourly.loc[hourly["location"] == zone, "spread"]
        ax.hist(s.clip(lo, hi), bins=80, color=COLORS[zone])  # clip only for drawing: the tails pile into the end bars
        ax.axvline(0, color="black", lw=0.8)
        ax.axvline(s.median(), color="grey", ls="--", lw=1, label=f"median {s.median():.2f}")
        ax.set_title(f"{NAMES[zone]}: {100 * (s > 0).mean():.0f}% of hours positive")
        ax.set_xlabel("Hourly DA − RT spread ($/MWh)")
        ax.set_ylabel("Number of hours")
        ax.legend(fontsize=8)
    fig.suptitle("Hourly spread distribution (clipped to 1st–99th percentile; end bars hold the tails)", fontsize=11)
    save(fig, "hist_spread_hourly.png")


def main():
    FIG.mkdir(exist_ok=True)
    hourly, daily, peak = load()

    summary_table(hourly)  # 1
    time_series(daily)  # 2

    # 3 and 4: hourly scatters
    scatter_grid(hourly, "temp_f", "spread", 2, "Temperature (°F)", "DA − RT spread ($/MWh)",
                 "Hourly spread vs temperature", "scatter_spread_vs_temp_hourly.png", 0.08, "°F")
    scatter_grid(hourly, "load_pct", "spread", 0.05, "Load as share of zone's yearly peak", "DA − RT spread ($/MWh)",
                 "Hourly spread vs load share", "scatter_spread_vs_load_hourly.png", 0.08, " share")

    corr = temp_vs_load(hourly)  # 5

    # 6: the same scatters using one point per day
    scatter_grid(daily, "temp_mean", "spread", 2, "Daily mean temperature (°F)", "Daily mean spread ($/MWh)",
                 "Daily mean spread vs daily mean temperature", "scatter_spread_vs_temp_mean_daily.png", 0.5, "°F")
    scatter_grid(daily, "temp_max", "spread", 2, "Daily max temperature (°F)", "Daily mean spread ($/MWh)",
                 "Daily mean spread vs daily max temperature", "scatter_spread_vs_temp_max_daily.png", 0.5, "°F")
    scatter_grid(daily, "load_pct_max", "spread", 0.05, "Daily max load share of yearly peak",
                 "Daily mean spread ($/MWh)", "Daily mean spread vs daily max load share",
                 "scatter_spread_vs_load_daily.png", 0.5, " share")

    histograms(hourly)  # 7

    # Noise check: how much do the spreads bounce around at each level of averaging?
    noise = pd.DataFrame({
        "hourly_std": hourly.groupby("location")["spread"].std(),
        "daily_std": daily.groupby("location")["spread"].std(),
        "peak_std": peak.groupby("location")["spread"].std(),
        "hourly_IQR": hourly.groupby("location")["spread"].quantile(0.75) - hourly.groupby("location")["spread"].quantile(0.25),
        "daily_IQR": daily.groupby("location")["spread"].quantile(0.75) - daily.groupby("location")["spread"].quantile(0.25),
        "peak_IQR": peak.groupby("location")["spread"].quantile(0.75) - peak.groupby("location")["spread"].quantile(0.25),
    }).round(2)
    noise.to_csv(FIG / "noise_by_level.csv")
    print("\nNoise (std and interquartile range of spread, $/MWh):\n" + noise.to_string())
    print("\nTemp-load correlation:", {NAMES[z]: round(r, 2) for z, r in corr.items()})


if __name__ == "__main__":
    main()
