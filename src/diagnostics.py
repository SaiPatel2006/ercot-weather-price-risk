"""Step 9: checks on the fitted surfaces.

1. Are there real days near each stationary point?  -> figures/stationary_points_vs_data.png,
                                                       outputs/stationary_point_support.csv
2. Raw temperature-load correlation per zone          -> outputs/temp_load_correlation.csv
3. Coding check: correlation of T with T^2 under range-midpoint vs mean centering
                                                       -> outputs/coding_t_vs_t2.csv
Run after rsm.py (it reads outputs/rsm_summary.csv).
"""

import matplotlib

matplotlib.use("Agg")  # draw to files, not a screen

import matplotlib.pyplot as plt  # plotting
import numpy as np  # math
import pandas as pd  # tables

import config
from rsm import NAMES, X_L, X_T, ZONES

FIG = config.ROOT / "figures"
OUT = config.OUTPUTS

# "Near" = within 5 °F and 5 percentage points of load share of the stationary point.
NEAR_TEMP_F = 5.0
NEAR_LOAD = 0.05

MARKERS = {"spread": ("o", "tab:red"), "spread_vol": ("*", "gold"), "imhr_da": ("s", "tab:cyan")}


def stationary_support(daily, summary):
    """Count real days close to each stationary point and plot the points over the data."""
    main = summary[summary["variant"] == "main"]
    rows = []
    fig, axes = plt.subplots(2, 2, figsize=(12, 10))
    for ax, zone in zip(axes.flat, ZONES):
        g = daily[daily["location"] == zone]  # this zone's 365 days
        ax.scatter(g[X_T], g[X_L], s=8, color="grey", alpha=0.5, label="real days")
        for _, r in main[main["zone"] == NAMES[zone]].iterrows():  # one row per response
            near = ((g[X_T] - r["stat_temp_f"]).abs() <= NEAR_TEMP_F) & \
                   ((g[X_L] - r["stat_load_pct"]).abs() <= NEAR_LOAD)  # days inside the small box
            eig_small, eig_big = sorted([abs(r["eig_1"]), abs(r["eig_2"])])
            rows.append({
                "response": r["response"], "zone": NAMES[zone], "surface": r["surface"],
                "stat_temp_f": r["stat_temp_f"], "stat_load_pct": r["stat_load_pct"],
                "inside_data_outline": r["stat_point_in_data"], "days_nearby": int(near.sum()),
                "eig_small": eig_small, "eig_big": eig_big,
                # Small / big curvature: near 0 means the surface is almost flat along one direction,
                # so the stationary point can slide along that line without changing Y much.
                "eig_ratio": eig_small / eig_big,
            })
            m, c = MARKERS[r["response"]]
            inside_view = (g[X_T].min() - 10 <= r["stat_temp_f"] <= g[X_T].max() + 10) and \
                          (g[X_L].min() - 0.1 <= r["stat_load_pct"] <= g[X_L].max() + 0.1)
            if inside_view:  # stationary points far outside the data would squash the plot, so skip them
                ax.plot(r["stat_temp_f"], r["stat_load_pct"], marker=m, ms=14, color=c, mec="k", ls="",
                        label=f"{r['response']} ({r['surface']}, {int(near.sum())} days nearby)")
        ax.set_title(NAMES[zone])
        ax.set_xlabel("Daily mean temperature (°F)")
        ax.set_ylabel("Daily max load share of yearly peak")
        ax.legend(fontsize=7, loc="upper left")
    fig.suptitle("Stationary points of each fitted surface vs real days\n"
                 f"('nearby' = within ±{NEAR_TEMP_F:g} °F and ±{NEAR_LOAD:g} load share; points far outside the data not drawn)",
                 fontsize=11)
    fig.tight_layout()
    fig.savefig(FIG / "stationary_points_vs_data.png", dpi=130)
    plt.close(fig)
    out = pd.DataFrame(rows).round(3)
    out.to_csv(OUT / "stationary_point_support.csv", index=False)
    return out


def correlations(daily, hourly):
    """Plain Pearson correlation between temperature and load, per zone (not VIF)."""
    rows = []
    for zone in ZONES:
        d = daily[daily["location"] == zone]
        h = hourly[hourly["location"] == zone]
        rows.append({
            "zone": NAMES[zone],
            "daily_temp_mean_vs_load_pct_max": d[X_T].corr(d[X_L]),  # the two model inputs
            "hourly_temp_vs_load": h["temp_f"].corr(h["load_gw"]),
        })
    out = pd.DataFrame(rows).round(3)
    out.to_csv(OUT / "temp_load_correlation.csv", index=False)
    return out


def coding_check(daily):
    """How strongly T and T^2 move together under the two ways of centering temperature."""
    rows = []
    for zone in ZONES:
        t = daily.loc[daily["location"] == zone, X_T]
        mid = (t - (t.max() + t.min()) / 2) / ((t.max() - t.min()) / 2)  # range-midpoint coding (used)
        mean = (t - t.mean()) / t.std()  # mean-centered alternative
        rows.append({"zone": NAMES[zone], "temp_mean_f": t.mean(), "temp_range_mid_f": (t.max() + t.min()) / 2,
                     "corr_T_T2_midpoint": mid.corr(mid ** 2), "corr_T_T2_mean": mean.corr(mean ** 2)})
    out = pd.DataFrame(rows).round(3)
    out.to_csv(OUT / "coding_t_vs_t2.csv", index=False)
    return out


def main():
    daily = pd.read_parquet(config.PROCESSED / "daily_features.parquet")
    hourly = pd.read_parquet(config.PROCESSED / "hourly_features.parquet")
    summary = pd.read_csv(OUT / "rsm_summary.csv")
    pd.set_option("display.width", 200)
    print(stationary_support(daily, summary).to_string(index=False), "\n")
    print(correlations(daily, hourly).to_string(index=False), "\n")
    print(coding_check(daily).to_string(index=False))


if __name__ == "__main__":
    main()
