"""Clean the raw files and join them into one hourly zone panel.

Output: data/processed/hourly_panel.parquet (+ .csv), one row per (hour, load zone).
Every fix is logged and written to outputs/cleaning_report.txt.
"""

import pandas as pd

import config
import download

REPORT = []


def note(msg):
    REPORT.append(msg)
    print(msg)


def expected_hours():
    lo = pd.Timestamp(config.START, tz=config.TZ).tz_convert("UTC")
    hi = pd.Timestamp(config.END, tz=config.TZ).tz_convert("UTC")
    return pd.date_range(lo, hi, freq="h", inclusive="left")


def clean_dam(dam):
    dups = dam.duplicated(["interval_start_utc", "location"]).sum()
    dam = dam.drop_duplicates(["interval_start_utc", "location"])
    note(f"[DA] {len(dam):,} zone-hours; dropped {dups} duplicates.")
    return dam[["interval_start_utc", "location", "spp"]].rename(columns={"spp": "da_price"})


def clean_rtm(rtm):
    dups = rtm.duplicated(["interval_start_utc", "location"]).sum()
    rtm = rtm.drop_duplicates(["interval_start_utc", "location"]).copy()
    rtm["hour_utc"] = rtm["interval_start_utc"].dt.floor("h")
    hourly = (
        rtm.groupby(["hour_utc", "location"])["spp"]
        .agg(rt_price="mean", rt_intervals="size", rt_price_max="max", rt_price_min="min")
        .reset_index()
        .rename(columns={"hour_utc": "interval_start_utc"})
    )
    partial = hourly[hourly["rt_intervals"] < 4]
    note(f"[RT] dropped {dups} duplicates; averaged {len(rtm):,} 15-min prices to {len(hourly):,} zone-hours.")
    note(f"[RT] {len(partial)} zone-hours built from <4 intervals (averaged what exists): "
         + ", ".join(sorted({t.tz_convert(config.TZ).strftime('%Y-%m-%d %H:00') for t in partial['interval_start_utc']})))
    return hourly


def clean_load(load):
    wz = list(config.WEATHER_TO_LOAD_ZONE)
    gap = (load[wz].sum(axis=1) - load["system_total"]).abs()
    note(f"[Load] 8 weather zones sum to ERCOT total within {gap.max():.1f} MW (max gap).")
    long = load.melt(id_vars="interval_start_utc", value_vars=wz, var_name="weather_zone", value_name="mw")
    long["location"] = long["weather_zone"].map(config.WEATHER_TO_LOAD_ZONE)
    out = long.groupby(["interval_start_utc", "location"], as_index=False)["mw"].sum()
    out["load_gw"] = out.pop("mw") / 1000
    nonpos = (out["load_gw"] <= 0).sum()
    note(f"[Load] mapped 8 weather zones -> 4 load zones; {nonpos} zero/negative values.")
    return out


def clean_temp(temp):
    dups = temp.duplicated(["interval_start_utc", "location"]).sum()
    temp = temp.drop_duplicates(["interval_start_utc", "location"])
    bad = ~temp["temp_f"].between(-20, 125)
    note(f"[Temp] dropped {dups} duplicates; {bad.sum()} readings outside -20..125 F; "
         f"range {temp['temp_f'].min():.1f} to {temp['temp_f'].max():.1f} F.")
    return temp.loc[~bad, ["interval_start_utc", "location", "temp_f"]]


def clean_gas(gas):
    # Gas traded on day D flows on D+1, and ERCOT's day-ahead market for D+1 clears on D.
    # So an operating day uses the latest trade-date price strictly before it; that also
    # carries Friday's price over the weekend and holidays.
    days = pd.date_range(config.START, config.END, freq="D", inclusive="left")
    gas = gas.sort_values("trade_date")
    daily = pd.merge_asof(
        pd.DataFrame({"op_date": days}),
        gas.assign(op_date=gas["trade_date"] + pd.Timedelta(days=1)),
        on="op_date",
        direction="backward",
    )
    filled = (daily["trade_date"] + pd.Timedelta(days=1) != daily["op_date"]).sum()
    note(f"[Gas] {len(gas)} trading days -> {len(daily)} operating days; "
         f"{filled} weekend/holiday days filled with the last traded price; "
         f"range ${daily['gas_price'].min():.2f}-${daily['gas_price'].max():.2f}/MMBtu.")
    return daily[["op_date", "gas_price"]]


def build():
    raw = download.download_all()
    dam = clean_dam(raw["dam"])
    rtm = clean_rtm(raw["rtm"])
    load = clean_load(raw["load"])
    temp = clean_temp(raw["temp"])
    gas = clean_gas(raw["gas"])

    hours = expected_hours()
    grid = pd.MultiIndex.from_product([hours, config.LOAD_ZONES], names=["interval_start_utc", "location"])
    panel = grid.to_frame(index=False)
    for part in (dam, rtm, load, temp):
        panel = panel.merge(part, on=["interval_start_utc", "location"], how="left")

    panel["interval_start_local"] = panel["interval_start_utc"].dt.tz_convert(config.TZ)
    panel["op_date"] = panel["interval_start_local"].dt.tz_localize(None).dt.normalize()
    panel = panel.merge(gas, on="op_date", how="left")
    panel["hour"] = panel["interval_start_local"].dt.hour

    per_day = panel.groupby("op_date")["interval_start_utc"].nunique()
    odd = per_day[per_day != 24]
    note(f"[Time] {len(hours):,} hours expected and present; DST days handled via UTC: "
         + ", ".join(f"{d.date()} = {n} h" for d, n in odd.items()))

    missing = panel.isna().sum()
    missing = missing[missing > 0]
    note(f"[Join] {len(panel):,} rows (= {len(hours):,} hours x 4 zones); "
         + ("no missing values." if missing.empty else f"missing: {missing.to_dict()}"))

    for col in ("da_price", "rt_price"):
        s = panel[col]
        note(f"[Spikes] {col}: {(s < 0).sum()} negative hours, {(s > 1000).sum()} hours > $1,000, "
             f"min ${s.min():,.2f}, max ${s.max():,.2f}. Kept (real market outcomes).")

    cols = ["interval_start_utc", "interval_start_local", "op_date", "hour", "location",
            "da_price", "rt_price", "rt_price_min", "rt_price_max", "rt_intervals",
            "load_gw", "temp_f", "gas_price"]
    panel = panel[cols].sort_values(["location", "interval_start_utc"]).reset_index(drop=True)

    config.PROCESSED.mkdir(parents=True, exist_ok=True)
    config.OUTPUTS.mkdir(parents=True, exist_ok=True)
    panel.to_parquet(config.PROCESSED / "hourly_panel.parquet")
    panel.to_csv(config.PROCESSED / "hourly_panel.csv", index=False)
    (config.OUTPUTS / "cleaning_report.txt").write_text("\n".join(REPORT) + "\n")
    return panel


if __name__ == "__main__":
    build()
