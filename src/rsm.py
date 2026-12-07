"""Step 8: response surface regression (RSM), one model per zone per response.

Model (full second-order / quadratic surface in two factors, as in the NCSS reference):
    Y = b0 + b1*T + b2*L + b11*T^2 + b22*L^2 + b12*T*L + error
where T = daily mean temperature and L = daily peak load share, both "coded" to -1..+1.

Inputs:  data/processed/daily_features.parquet
Outputs: outputs/rsm_summary.csv      one row per response x zone x variant (fit, surface type, stationary point)
         outputs/rsm_coefficients.csv every coefficient with HAC standard errors
         outputs/rsm_scenarios.csv    predicted Y on cold / mild / hot days
         outputs/rsm_models.txt       full statsmodels printouts
         figures/rsm_contour_<response>.png
"""

import matplotlib

matplotlib.use("Agg")  # draw to files, not a screen

import matplotlib.pyplot as plt  # plotting
import numpy as np  # math
import pandas as pd  # tables
import statsmodels.formula.api as smf  # regression with R-style formulas
from matplotlib.path import Path  # used to test "is this point inside the data cloud?"
from scipy.spatial import ConvexHull, cKDTree  # outline around the data; fast nearest-neighbour search
from statsmodels.stats.outliers_influence import variance_inflation_factor

import config

ZONES = config.LOAD_ZONES
NAMES = {z: z.replace("LZ_", "").title() for z in ZONES}
FIG = config.ROOT / "figures"
OUT = config.OUTPUTS

# The two factors (inputs) for every model.
X_T = "temp_mean"  # daily mean temperature, °F
X_L = "load_pct_max"  # daily highest load as a share of the zone's yearly peak (0-1)

# The responses (what we try to explain). The first is the main one.
RESPONSES = [
    {"y": "spread", "label": "Daily mean DA − RT spread ($/MWh)", "short": "spread", "diverging": True},
    {"y": "log_spread_std", "label": "log of within-day spread std (log $/MWh)", "short": "spread_vol", "diverging": False},
    {"y": "imhr_da", "label": "Daily mean DA implied heat rate (MMBtu/MWh)", "short": "imhr_da", "diverging": False},
]

# Days around the January 2026 cold snap (gas spike Jan 23-29) for the "without the cold snap" check.
COLD_SNAP = (pd.Timestamp("2026-01-23"), pd.Timestamp("2026-01-29"))

# Newey-West (HAC) standard errors: today's error is correlated with the last few days' errors,
# which makes ordinary standard errors too small. 7 lags = one week.
HAC_LAGS = 7

FORMULA = "y ~ T + L + I(T**2) + I(L**2) + T:L"  # the full quadratic surface
LINEAR = "y ~ T + L"  # straight-plane model, for comparison
NO_CROSS = "y ~ T + L + I(T**2) + I(L**2)"  # curved but without the interaction


# How to code T and L before fitting:
#   "midrange" (default, NCSS): middle of the range -> 0, ends -> -1 and +1
#   "mean":                     the average -> 0, one standard deviation -> 1 (a "z-score")
# Both describe exactly the same fitted surface; only the coefficients and VIFs differ.
CODING = "midrange"


def code(x, how=CODING):
    """Center and scale a factor. Returns the coded values plus the center and scale used,
    so results can be converted back to real units (real = center + coded * scale)."""
    if how == "midrange":
        center = (x.max() + x.min()) / 2  # middle of the range
        scale = (x.max() - x.min()) / 2  # half of the range
    elif how == "mean":
        center = x.mean()  # the average day
        scale = x.std()  # one standard deviation
    else:
        raise ValueError(f"unknown coding: {how}")
    return (x - center) / scale, center, scale


def winsorize(s, q=(0.01, 0.99)):
    """Pull the most extreme 1% at each end in to the 1st / 99th percentile (robustness check only)."""
    lo, hi = s.quantile(q)
    return s.clip(lo, hi)


def canonical(res):
    """Find the surface's stationary point (where it is flat) and say if it is a max, min or saddle."""
    p = res.params
    b = np.array([p["T"], p["L"]])  # the straight-line (first-order) terms
    B = np.array([[p["I(T ** 2)"], p["T:L"] / 2],  # the curvature matrix
                  [p["T:L"] / 2, p["I(L ** 2)"]]])
    eig = np.linalg.eigvalsh(B)  # eigenvalues = curvature along the surface's main axes
    xs = -0.5 * np.linalg.solve(B, b)  # stationary point, in coded units
    ys = p["Intercept"] + 0.5 * xs @ b  # predicted Y at the stationary point
    if (eig < 0).all():
        kind = "maximum"  # curves down in every direction (a hill)
    elif (eig > 0).all():
        kind = "minimum"  # curves up in every direction (a bowl)
    else:
        kind = "saddle"  # up one way, down the other (a horse saddle)
    return xs, ys, eig, kind


def inside_hull(points, hull_pts):
    """True for each point that lies inside the outline of the observed data."""
    hull = ConvexHull(hull_pts)
    return Path(hull_pts[hull.vertices]).contains_points(points)


# A grid point counts as "where real data exists" if a real day is within this ellipse around it.
NEAR_TEMP_F = 5.0
NEAR_LOAD = 0.05


def near_data(temps, loads, d):
    """True for each (temp, load) point that has a real day within ±5 °F / ±0.05 load share (ellipse).
    Stricter than the convex hull, which also covers the empty middle of the V-shaped data cloud."""
    tree = cKDTree(np.column_stack([d[X_T] / NEAR_TEMP_F, d[X_L] / NEAR_LOAD]))  # rescale so radius 1 = the ellipse
    dist, _ = tree.query(np.column_stack([temps / NEAR_TEMP_F, loads / NEAR_LOAD]))
    return dist <= 1.0


def fit_one(d, y, coding=CODING):
    """Fit the full, linear and no-interaction models on one zone's days.
    In the returned scale dict, *_mid is the center and *_half the scale, whichever coding is used."""
    d = d.copy()
    d["y"] = d[y]
    d["T"], t_mid, t_half = code(d[X_T], coding)  # coded temperature
    d["L"], l_mid, l_half = code(d[X_L], coding)  # coded load share
    hac = {"cov_type": "HAC", "cov_kwds": {"maxlags": HAC_LAGS}}
    full = smf.ols(FORMULA, d).fit(**hac)
    lin = smf.ols(LINEAR, d).fit(**hac)
    nocross = smf.ols(NO_CROSS, d).fit(**hac)
    scale = {"t_mid": t_mid, "t_half": t_half, "l_mid": l_mid, "l_half": l_half}
    return d, full, lin, nocross, scale


def summarize(zone, resp, variant, d, full, lin, nocross, scale):
    """One summary row: fit quality, what the second-order terms add, and the surface shape."""
    xs, ys, eig, kind = canonical(full)
    t_s = scale["t_mid"] + xs[0] * scale["t_half"]  # stationary point back in °F
    l_s = scale["l_mid"] + xs[1] * scale["l_half"]  # and back in load share
    obs = np.column_stack([d["T"], d["L"]])
    in_data = bool(inside_hull(xs.reshape(1, -1), obs)[0])  # is the stationary point where we have data?

    # Wald test (with HAC errors): are the three second-order terms jointly zero?
    wald = full.wald_test("I(T ** 2) = 0, I(L ** 2) = 0, T:L = 0", scalar=True)

    # Sequential sums of squares, as in the NCSS ANOVA table: what share of the variation
    # each block of terms explains when added in order (linear, then squares, then cross term).
    tss = full.centered_tss
    ss_lin = lin.ess
    ss_quad = nocross.ess - lin.ess
    ss_cross = full.ess - nocross.ess

    vif_x = full.model.exog  # design matrix of the full model (with intercept column)
    vifs = [variance_inflation_factor(vif_x, i) for i in range(1, vif_x.shape[1])]

    return {
        "response": resp["short"], "zone": NAMES[zone], "variant": variant, "n_days": int(full.nobs),
        "r2": full.rsquared, "adj_r2": full.rsquared_adj, "r2_linear_only": lin.rsquared,
        "pct_ss_linear": 100 * ss_lin / tss, "pct_ss_squares": 100 * ss_quad / tss,
        "pct_ss_cross": 100 * ss_cross / tss,
        "second_order_wald_p": float(wald.pvalue),
        "surface": kind, "eig_1": eig[0], "eig_2": eig[1],
        "stat_temp_f": t_s, "stat_load_pct": l_s, "stat_y": ys, "stat_point_in_data": in_data,
        "max_vif": max(vifs),
        "resid_lag1_autocorr": pd.Series(full.resid).autocorr(1),  # leftover day-to-day pattern in errors
    }


def coef_rows(zone, resp, variant, full):
    """Every coefficient with its HAC standard error and p-value."""
    names = {"Intercept": "b0", "T": "T", "L": "L", "I(T ** 2)": "T^2", "I(L ** 2)": "L^2", "T:L": "T*L"}
    return [{"response": resp["short"], "zone": NAMES[zone], "variant": variant, "term": names[k],
             "coef": full.params[k], "hac_se": full.bse[k], "p_value": full.pvalues[k]} for k in names]


def scenarios(zone, resp, d, full, scale):
    """Predicted Y on typical cold, mild and hot days, using the average T and L of real days in each group.
    Using real (T, L) pairs avoids impossible combos like 'freezing but record summer load'."""
    rows = []
    groups = {
        "cold (coldest 5% of days)": d[X_T] <= d[X_T].quantile(0.05),
        "mild (60-70 °F)": d[X_T].between(60, 70),
        "hot (hottest 5% of days)": d[X_T] >= d[X_T].quantile(0.95),
    }
    for name, mask in groups.items():
        t, l = d.loc[mask, X_T].mean(), d.loc[mask, X_L].mean()
        point = pd.DataFrame({"T": [(t - scale["t_mid"]) / scale["t_half"]],
                              "L": [(l - scale["l_mid"]) / scale["l_half"]]})
        pred = full.get_prediction(point).summary_frame(alpha=0.05).iloc[0]
        rows.append({"response": resp["short"], "zone": NAMES[zone], "scenario": name,
                     "temp_f": t, "load_pct": l, "predicted": pred["mean"],
                     "ci_low": pred["mean_ci_lower"], "ci_high": pred["mean_ci_upper"],
                     "actual_mean": d.loc[mask, resp["y"]].mean(), "n_days": int(mask.sum())})
    return rows


def contour(resp, fits):
    """Fitted surface per zone as a contour map, only drawn where real data exists."""
    fig, axes = plt.subplots(2, 2, figsize=(12, 10))
    # Shared color scale across zones so colors mean the same thing in every panel.
    preds_all = []
    grids = {}
    for zone in ZONES:
        d, full, scale = fits[zone]
        t = np.linspace(d[X_T].min(), d[X_T].max(), 120)  # grid of temperatures
        l = np.linspace(d[X_L].min(), d[X_L].max(), 120)  # grid of load shares
        TT, LL = np.meshgrid(t, l)
        g = pd.DataFrame({"T": ((TT - scale["t_mid"]) / scale["t_half"]).ravel(),
                          "L": ((LL - scale["l_mid"]) / scale["l_half"]).ravel()})
        Z = full.predict(g).to_numpy().copy()  # copy so we are allowed to edit it
        inside = near_data(TT.ravel(), LL.ravel(), d)
        Z[~inside] = np.nan  # hide the surface away from real days (no extrapolation, no empty gaps)
        grids[zone] = (TT, LL, Z.reshape(TT.shape))
        preds_all.append(Z[inside])
    allz = np.concatenate(preds_all)
    if resp["diverging"]:
        m = np.nanpercentile(np.abs(allz), 98)
        levels, cmap = np.linspace(-m, m, 21), "RdBu_r"  # red = positive, blue = negative, white = 0
    else:
        levels, cmap = np.linspace(*np.nanpercentile(allz, [1, 99]), 21), "viridis"
    for ax, zone in zip(axes.flat, ZONES):
        d, full, scale = fits[zone]
        TT, LL, Z = grids[zone]
        cf = ax.contourf(TT, LL, Z, levels=levels, cmap=cmap, extend="both")
        ax.contour(TT, LL, Z, levels=levels[::2], colors="k", linewidths=0.4, alpha=0.5)
        ax.scatter(d[X_T], d[X_L], s=6, color="k", alpha=0.35, label="observed days")
        xs, _, _, kind = canonical(full)
        ts, ls_ = scale["t_mid"] + xs[0] * scale["t_half"], scale["l_mid"] + xs[1] * scale["l_half"]
        if d[X_T].min() <= ts <= d[X_T].max() and d[X_L].min() <= ls_ <= d[X_L].max():
            ax.plot(ts, ls_, marker="*", ms=16, color="gold", mec="k", label=f"stationary point ({kind})")
        ax.set_title(f"{NAMES[zone]}  (R² = {full.rsquared:.2f})")
        ax.set_xlabel("Daily mean temperature (°F)")
        ax.set_ylabel("Daily max load share of yearly peak")
        ax.legend(fontsize=8, loc="upper left")
    fig.colorbar(cf, ax=axes, shrink=0.8, label=resp["label"])
    fig.suptitle(f"Fitted response surface: {resp['label']}\n(shaded only within ±5 °F and ±0.05 load share of a real day)", fontsize=12)
    fig.savefig(FIG / f"rsm_contour_{resp['short']}.png", dpi=130, bbox_inches="tight")
    plt.close(fig)
    print(f"saved figures/rsm_contour_{resp['short']}.png")


def zone_comparison(summary, scen):
    """One row per response x zone: how well it fits, whether it survives the checks, and cold / mild / hot predictions."""
    wide = summary.pivot_table(index=["response", "zone"], columns="variant", values="r2").reset_index()
    wide = wide.rename(columns={"main": "r2", "winsorized_1_99": "r2_winsorized", "excl_cold_snap": "r2_no_cold_snap"})
    main = summary[summary["variant"] == "main"].set_index(["response", "zone"])
    wide = wide.join(main[["second_order_wald_p", "surface"]], on=["response", "zone"])
    pred = scen.pivot_table(index=["response", "zone"], columns="scenario", values="predicted").reset_index()
    pred.columns = ["response", "zone", "pred_cold", "pred_hot", "pred_mild"]
    out = wide.merge(pred, on=["response", "zone"])
    order = {r["short"]: i for i, r in enumerate(RESPONSES)}  # keep responses in the order defined above
    out = out.sort_values(["response", "zone"], key=lambda s: s.map(order) if s.name == "response" else s)
    cols = ["response", "zone", "r2", "r2_winsorized", "r2_no_cold_snap", "second_order_wald_p", "surface",
            "pred_cold", "pred_mild", "pred_hot"]
    return out[cols].round(3)


def main():
    daily = pd.read_parquet(config.PROCESSED / "daily_features.parquet")
    daily["log_spread_std"] = np.log(daily["spread_std"])  # log because volatility is very right-skewed
    assert (daily["spread_std"] > 0).all()

    summary, coefs, scen, text = [], [], [], []
    for resp in RESPONSES:
        main_fits = {}
        for zone in ZONES:
            base = daily[daily["location"] == zone].sort_values("op_date")
            variants = {
                "main": base,
                "winsorized_1_99": base.assign(**{resp["y"]: winsorize(base[resp["y"]])}),
                "excl_cold_snap": base[~base["op_date"].between(*COLD_SNAP)],
            }
            for variant, d in variants.items():
                d, full, lin, nocross, scale = fit_one(d, resp["y"])
                summary.append(summarize(zone, resp, variant, d, full, lin, nocross, scale))
                coefs += coef_rows(zone, resp, variant, full)
                if variant == "main":
                    main_fits[zone] = (d, full, scale)
                    scen += scenarios(zone, resp, d, full, scale)
                    text.append(f"\n{'=' * 90}\n{resp['short']} | {NAMES[zone]} | {variant}\n{full.summary()}")
        contour(resp, main_fits)

    summary = pd.DataFrame(summary)
    OUT.mkdir(exist_ok=True)
    summary.round(4).to_csv(OUT / "rsm_summary.csv", index=False)
    pd.DataFrame(coefs).round(4).to_csv(OUT / "rsm_coefficients.csv", index=False)
    pd.DataFrame(scen).round(3).to_csv(OUT / "rsm_scenarios.csv", index=False)
    (OUT / "rsm_models.txt").write_text("\n".join(text))
    comparison = zone_comparison(summary, pd.DataFrame(scen))
    comparison.to_csv(OUT / "rsm_zone_comparison.csv", index=False)

    pd.set_option("display.width", 220)
    print(comparison.to_string(index=False) + "\n")
    cols = ["response", "zone", "variant", "n_days", "r2", "r2_linear_only", "second_order_wald_p",
            "surface", "stat_temp_f", "stat_load_pct", "stat_point_in_data", "max_vif", "resid_lag1_autocorr"]
    print(summary[cols].round(3).to_string(index=False))
    print("\n" + pd.DataFrame(scen).round(2).to_string(index=False))


def compare_coding():
    """Refit every zone with both codings; save VIFs and the 'should be identical' checks side by side.
    Run with:  python src/rsm.py --compare-coding   (does not touch the main output files)."""
    daily = pd.read_parquet(config.PROCESSED / "daily_features.parquet")
    daily["log_spread_std"] = np.log(daily["spread_std"])
    terms = {"T": "T", "L": "L", "I(T ** 2)": "T^2", "I(L ** 2)": "L^2", "T:L": "T*L"}
    rows = []
    for resp in RESPONSES[:2]:  # mean spread and volatility
        for zone in ZONES:
            base = daily[daily["location"] == zone].sort_values("op_date")
            for coding in ("midrange", "mean"):
                d, full, _, _, scale = fit_one(base, resp["y"], coding)
                xs, _, eig, kind = canonical(full)
                X = full.model.exog  # design matrix: intercept, then the 5 terms
                names = full.model.exog_names
                vifs = {f"vif_{terms[n]}": variance_inflation_factor(X, i) for i, n in enumerate(names) if n in terms}
                # Curvature in real units (per °F and per unit load share): divide coded curvature by the scales.
                # These eigenvalues must match across codings; the coded ones need not (the axes are stretched differently).
                p = full.params
                B = np.array([[p["I(T ** 2)"], p["T:L"] / 2], [p["T:L"] / 2, p["I(L ** 2)"]]])
                s = np.array([scale["t_half"], scale["l_half"]])
                eig_real = np.linalg.eigvalsh(B / np.outer(s, s))
                rows.append({
                    "response": resp["short"], "zone": NAMES[zone], "coding": coding, "r2": full.rsquared,
                    "stat_temp_f": scale["t_mid"] + xs[0] * scale["t_half"],
                    "stat_load_pct": scale["l_mid"] + xs[1] * scale["l_half"],
                    "surface": kind, "eig_coded_1": eig[0], "eig_coded_2": eig[1],
                    "eig_real_1": eig_real[0], "eig_real_2": eig_real[1],
                    **vifs,
                    **{f"coef_{terms[n]}": p[n] for n in terms},
                })
    out = pd.DataFrame(rows)
    out.to_csv(OUT / "coding_comparison.csv", index=False)

    pd.set_option("display.width", 220)
    vif_cols = [c for c in out.columns if c.startswith("vif_")]
    vif = out[out["response"] == "spread"].pivot(index="zone", columns="coding", values=vif_cols)  # VIF ignores Y
    vif = vif.reindex(columns=[(v, c) for v in vif_cols for c in ("midrange", "mean")]).round(1)
    print("VIF per term (same for both Ys - VIF only depends on the inputs):\n" + vif.to_string() + "\n")

    check = out.pivot_table(index=["response", "zone"], columns="coding",
                            values=["r2", "stat_temp_f", "stat_load_pct", "eig_real_1", "eig_real_2"])
    diffs = pd.DataFrame({k: (check[(k, "mean")] - check[(k, "midrange")]).abs()
                          for k in ["r2", "stat_temp_f", "stat_load_pct", "eig_real_1", "eig_real_2"]})
    same_shape = out.pivot_table(index=["response", "zone"], columns="coding", values="surface", aggfunc="first")
    diffs["same_surface"] = same_shape["mean"] == same_shape["midrange"]
    print("Absolute difference, mean coding vs midrange coding (should be ~0):\n" + diffs.to_string() + "\n")
    eig = out.pivot_table(index=["response", "zone"], columns="coding", values=["eig_coded_1", "eig_coded_2"]).round(3)
    print("Eigenvalues in coded units (these DO change - the axes are rescaled):\n" + eig.to_string())
    return out


if __name__ == "__main__":
    import sys

    if "--compare-coding" in sys.argv:
        compare_coding()
    else:
        main()
