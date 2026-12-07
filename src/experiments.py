"""Side experiment: do methods built for messy data change the response surface results?

NOT part of the main findings (those stay OLS + HAC in rsm.py). Same daily data, same coded inputs
(T, L in -1..+1), same quadratic model, for two responses (mean spread, volatility) and 4 zones.

Methods compared with OLS:
  huber : robust regression (Huber M-estimator) - shrinks the pull of outlier days like the cold snap
  wls   : weighted least squares - downweights days whose error variance is predicted to be large
  ridge : ridge regression - shrinks coefficients to cope with the temperature-load overlap,
          with the penalty chosen by block CV (unseen seasons) and by shuffled CV (unseen days)

Outputs: outputs/messy_data_experiment.csv, figures/messy_data_stationary_points.png
"""

from types import SimpleNamespace

import matplotlib

matplotlib.use("Agg")  # draw to files, not a screen

import matplotlib.pyplot as plt  # plotting
import numpy as np  # math
import pandas as pd  # tables
import statsmodels.api as sm  # robust regression norms
import statsmodels.formula.api as smf  # formula-based models
from sklearn.linear_model import LinearRegression, RidgeCV  # plain OLS (for CV) and ridge with built-in CV
from sklearn.model_selection import KFold, cross_val_score  # how to split the data; out-of-sample scoring

import config
from rsm import FORMULA, HAC_LAGS, NAMES, X_L, X_T, ZONES, canonical, fit_one, near_data

OUT = config.OUTPUTS
FIG = config.ROOT / "figures"

RESPONSES = {"spread": "Mean spread", "log_spread_std": "Volatility (log spread std)"}
TERMS = ["Intercept", "T", "L", "I(T ** 2)", "I(L ** 2)", "T:L"]  # statsmodels names for the 6 coefficients
SHORT = {"Intercept": "b0", "T": "b1_T", "L": "b2_L", "I(T ** 2)": "b11_T2", "I(L ** 2)": "b22_L2", "T:L": "b12_TL"}
CURVATURE_TEST = "I(T ** 2) = 0, I(L ** 2) = 0, T:L = 0"  # are all three curvature terms zero?
HAC = {"cov_type": "HAC", "cov_kwds": {"maxlags": HAC_LAGS}}

# Ridge: try penalties from tiny to huge and pick the best by 5-fold cross-validation (CV).
# Two ways to split the year, because they answer different questions:
#   block    = 5 contiguous chunks (~a season each): can the surface predict a season it never saw?
#   shuffled = random days: can it predict days inside the conditions it has seen? (a bit optimistic,
#              because neighbouring days are correlated and leak information)
RIDGE_ALPHAS = np.logspace(-4, 6, 80)
CV_SPLITS = {"block": KFold(n_splits=5, shuffle=False), "shuffled": KFold(n_splits=5, shuffle=True, random_state=0)}


def fit_ols(d):
    """The main model, exactly as in rsm.py."""
    res = smf.ols(FORMULA, d).fit(**HAC)
    p = float(res.wald_test(CURVATURE_TEST, scalar=True).pvalue)
    return res.params, res.rsquared, "R2", p, {}


def fit_huber(d):
    """Huber robust regression: big residuals count linearly instead of squared, so outliers pull less."""
    res = smf.rlm(FORMULA, d, M=sm.robust.norms.HuberT()).fit()
    w = res.weights  # final weight per day (1 = normal, below 1 = treated as an outlier)
    ybar = np.average(d["y"], weights=w)
    # Pseudo-R2 = weighted R2 using the robust weights: how well the fit explains the "normal" days.
    r2 = 1 - np.sum(w * res.resid ** 2) / np.sum(w * (d["y"] - ybar) ** 2)
    p = float(res.wald_test(CURVATURE_TEST, scalar=True).pvalue)
    return res.params, r2, "pseudo-R2 (robust-weighted)", p, {"days_downweighted": int((w < 0.99).sum())}


def fit_wls(d):
    """Weighted least squares (feasible GLS): estimate how noisy each day is, then trust noisy days less."""
    first = smf.ols(FORMULA, d).fit()  # first pass: plain OLS
    aux = d.assign(r2=first.resid ** 2)
    var = smf.ols(FORMULA.replace("y ~", "r2 ~"), aux).fit().fittedvalues  # predict squared residual from same terms
    floor = 0.01 * aux["r2"].mean()  # the linear fit can predict <= 0 variance; floor it at 1% of the mean
    n_floored = int((var < floor).sum())
    var = var.clip(lower=floor)
    res = smf.wls(FORMULA, d, weights=1 / var).fit(**HAC)  # weights = 1 / fitted variance
    p = float(res.wald_test(CURVATURE_TEST, scalar=True).pvalue)
    return res.params, res.rsquared, "weighted R2", p, {"variance_floored_days": n_floored}


def design(d):
    """The 5 model terms as a plain matrix (sklearn adds the intercept itself)."""
    return np.column_stack([d["T"], d["L"], d["T"] ** 2, d["L"] ** 2, d["T"] * d["L"]])


def make_ridge(split):
    """Ridge: adds a penalty on coefficient size, which steadies estimates when inputs overlap."""
    def fit_ridge(d):
        X = design(d)
        model = RidgeCV(alphas=RIDGE_ALPHAS, cv=CV_SPLITS[split], fit_intercept=True).fit(X, d["y"])  # intercept not penalized
        params = pd.Series([model.intercept_, *model.coef_], index=TERMS)
        r2 = model.score(X, d["y"])  # in-sample R2
        at_max = bool(np.isclose(model.alpha_, RIDGE_ALPHAS.max()))  # True = shrunk all the way to a flat surface
        return params, r2, "R2", np.nan, {"ridge_alpha": float(model.alpha_), "ridge_alpha_at_max": at_max}
    return fit_ridge


def ols_cv_r2(d):
    """Out-of-sample R2 of the plain OLS surface under both CV splits (below 0 = worse than a flat average)."""
    X = design(d)
    return {f"ols_cv_r2_{k}": cross_val_score(LinearRegression(), X, d["y"], cv=cv, scoring="r2").mean()
            for k, cv in CV_SPLITS.items()}


METHODS = {"ols": fit_ols, "huber": fit_huber, "wls": fit_wls,
           "ridge_block": make_ridge("block"), "ridge_shuffled": make_ridge("shuffled")}


def stationary(params, scale, d):
    """Stationary point in real units, its shape, and how many real days sit near it."""
    xs, ys, eig, kind = canonical(SimpleNamespace(params=params))
    t = scale["t_mid"] + xs[0] * scale["t_half"]  # back to °F
    l = scale["l_mid"] + xs[1] * scale["l_half"]  # back to load share
    near = ((d[X_T] - t).abs() <= 5) & ((d[X_L] - l).abs() <= 0.05)  # same "nearby" box as diagnostics.py
    small, big = sorted(np.abs(eig))
    return {"shape": {"minimum": "bowl", "maximum": "hill", "saddle": "saddle"}[kind],
            "stat_temp_f": t, "stat_load_pct": l, "days_nearby": int(near.sum()), "eig_ratio": small / big}


def run():
    daily = pd.read_parquet(config.PROCESSED / "daily_features.parquet")
    daily["log_spread_std"] = np.log(daily["spread_std"])  # same transform as rsm.py
    rows = []
    for y, y_label in RESPONSES.items():
        for zone in ZONES:
            base = daily[daily["location"] == zone].sort_values("op_date")
            d, _, _, _, scale = fit_one(base, y)  # reuse rsm.py's coding so T and L are identical
            cv = ols_cv_r2(d)  # same for every method row of this Y x zone
            for method, fit in METHODS.items():
                params, r2, r2_type, p, extra = fit(d)
                extra = {**extra, **cv}
                row = {"y": y_label, "zone": NAMES[zone], "method": method,
                       **{SHORT[k]: params[k] for k in TERMS},
                       "fit": r2, "fit_type": r2_type, "curvature_p": p,
                       **stationary(params, scale, d), **extra}
                rows.append(row)
    out = pd.DataFrame(rows)

    # Compare every method with OLS for the same Y and zone.
    ols = out[out["method"] == "ols"].set_index(["y", "zone"])
    key = out.set_index(["y", "zone"]).index
    out["same_shape_as_ols"] = out["shape"].to_numpy() == ols.loc[key, "shape"].to_numpy()
    out["shift_temp_f"] = out["stat_temp_f"].to_numpy() - ols.loc[key, "stat_temp_f"].to_numpy()
    out["shift_load_pct"] = out["stat_load_pct"].to_numpy() - ols.loc[key, "stat_load_pct"].to_numpy()
    out["curvature_significant"] = np.where(out["curvature_p"].isna(), "n/a",
                                            np.where(out["curvature_p"] < 0.05, "yes", "no"))
    out.round(4).to_csv(OUT / "messy_data_experiment.csv", index=False)
    return out, daily


def figure(out, daily):
    """Stationary points of each method over the real days: rows = Y, columns = zones."""
    style = {"ols": ("*", "gold", 18), "huber": ("o", "tab:red", 10), "wls": ("s", "tab:cyan", 10),
             "ridge_block": ("v", "tab:purple", 11), "ridge_shuffled": ("^", "tab:green", 11)}
    fig, axes = plt.subplots(2, 4, figsize=(20, 10))
    for i, y_label in enumerate(RESPONSES.values()):
        for j, zone in enumerate(ZONES):
            ax = axes[i, j]
            g = daily[daily["location"] == zone]
            ax.scatter(g[X_T], g[X_L], s=6, color="grey", alpha=0.4, label="real days")
            off = []
            for _, r in out[(out["y"] == y_label) & (out["zone"] == NAMES[zone])].iterrows():
                inside = (g[X_T].min() - 10 <= r["stat_temp_f"] <= g[X_T].max() + 10) and \
                         (g[X_L].min() - 0.1 <= r["stat_load_pct"] <= g[X_L].max() + 0.1)
                m, c, s = style[r["method"]]
                if inside:
                    ax.plot(r["stat_temp_f"], r["stat_load_pct"], marker=m, color=c, ms=s, mec="k", ls="",
                            label=f"{r['method']}: {r['shape']}")
                else:
                    off.append(f"{r['method']} ({r['shape']})")  # too far outside the data to draw
            title = f"{NAMES[zone]} - {y_label}"
            if off:
                title += "\noff-chart: " + ", ".join(off)
            ax.set_title(title, fontsize=9)
            ax.set_xlabel("Daily mean temperature (°F)")
            ax.set_ylabel("Daily max load share")
            ax.legend(fontsize=7, loc="upper left")
    fig.suptitle("Side experiment: stationary point by method (OLS = main result)", fontsize=13)
    fig.tight_layout()
    fig.savefig(FIG / "messy_data_stationary_points.png", dpi=120)
    plt.close(fig)
    print("saved figures/messy_data_stationary_points.png")


def main():
    out, daily = run()
    figure(out, daily)
    pd.set_option("display.width", 250)
    cols = ["y", "zone", "method", "fit", "curvature_significant", "curvature_p", "shape", "stat_temp_f",
            "stat_load_pct", "days_nearby", "eig_ratio", "shift_temp_f", "shift_load_pct",
            "days_downweighted", "variance_floored_days", "ridge_alpha", "ridge_alpha_at_max",
            "ols_cv_r2_block", "ols_cv_r2_shuffled"]
    print(out[cols].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
