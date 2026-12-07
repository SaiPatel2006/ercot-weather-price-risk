"""Step 6: add new columns to the clean hourly table and build daily / peak tables.

Inputs:  data/processed/hourly_panel.parquet
Outputs: data/processed/hourly_features.(parquet|csv)
         data/processed/daily_features.(parquet|csv)
         data/processed/peak_features.(parquet|csv)
"""

import numpy as np  # numpy: math helpers (we use it to spot infinite values)
import pandas as pd  # pandas: tables of data

import config  # our shared settings (folder paths)

# Peak hours: ERCOT's on-peak block is hour-ending 7-22, which is hour-beginning 6-21
# (6:00 am start to 9:59 pm end) in Texas time, Monday-Friday, excluding NERC holidays.
PEAK_FIRST_HOUR = 6
PEAK_LAST_HOUR = 21

# NERC holidays that fall on a weekday inside our year (Oct 2025 - Sep 2026).
# July 4, 2026 is a Saturday; NERC does not move Saturday holidays, so it is already off-peak.
NERC_HOLIDAYS = pd.to_datetime([
    "2025-11-27",  # Thanksgiving
    "2025-12-25",  # Christmas
    "2026-01-01",  # New Year's Day
    "2026-05-25",  # Memorial Day
    "2026-09-07",  # Labor Day
])

# Columns we will check for blanks / infinite values and print min / max for.
NEW_COLS = ["spread", "imhr_da", "imhr_rt", "load_pct", "rt_range"]


def add_hourly_columns(df):
    """Add spread, heat rates, load share, price range and the peak flag to the hourly table."""
    df = df.copy()  # work on a copy so the original table is not changed by accident

    # Spread: day-ahead price minus real-time price. Positive = the day-ahead market paid more.
    df["spread"] = df["da_price"] - df["rt_price"]

    # Safety check: gas price must be above zero, otherwise dividing by it breaks.
    assert (df["gas_price"] > 0).all(), "gas_price has zero or negative values"

    # Implied market heat rate: power price divided by gas price (units: MMBtu per MWh).
    # It says how many units of gas the power price "buys"; high = power is expensive vs its fuel.
    df["imhr_da"] = df["da_price"] / df["gas_price"]  # day-ahead heat rate
    df["imhr_rt"] = df["rt_price"] / df["gas_price"]  # real-time heat rate

    # Load share: this hour's load divided by the zone's highest load of the whole year (0 to 1).
    # This puts big zones (North) and small zones (West) on the same 0-1 scale.
    zone_max = df.groupby("location")["load_gw"].transform("max")  # each row gets its zone's yearly max
    df["load_pct"] = df["load_gw"] / zone_max  # divide to get the share of the yearly peak

    # Real-time range: highest minus lowest 15-minute price inside the hour (a simple volatility measure).
    df["rt_range"] = df["rt_price_max"] - df["rt_price_min"]

    # Peak flag: True on Monday-Friday, hours 6 through 21, and not a NERC holiday.
    weekday = df["interval_start_local"].dt.day_of_week < 5  # Monday=0 ... Friday=4, so <5 means a weekday
    in_hours = df["hour"].between(PEAK_FIRST_HOUR, PEAK_LAST_HOUR)  # hour 6 up to and including 21
    holiday = df["op_date"].isin(NERC_HOLIDAYS)  # True on the 5 weekday holidays
    df["is_peak"] = weekday & in_hours & ~holiday  # all three must hold

    return df


def daily_table(df):
    """Squash hours into one row per zone per day."""
    out = (
        df.groupby(["location", "op_date"])  # one group for each zone and each day
        .agg(
            spread=("spread", "mean"),  # average spread over the day's hours
            spread_std=("spread", "std"),  # how much the spread bounced around within the day (volatility)
            da_price=("da_price", "mean"),  # average day-ahead price
            rt_price=("rt_price", "mean"),  # average real-time price
            imhr_da=("imhr_da", "mean"),  # average day-ahead heat rate
            imhr_rt=("imhr_rt", "mean"),  # average real-time heat rate
            load_gw=("load_gw", "mean"),  # average load
            load_pct_max=("load_pct", "max"),  # highest load share of the day (how close to the yearly peak)
            temp_mean=("temp_f", "mean"),  # average temperature
            temp_max=("temp_f", "max"),  # hottest hour
            temp_min=("temp_f", "min"),  # coldest hour
            gas_price=("gas_price", "first"),  # gas price is the same all day, so take the first
            rt_range=("rt_range", "mean"),  # average within-hour price range
            n_hours=("spread", "size"),  # how many hours went into the day (23, 24 or 25 with daylight saving)
        )
        .reset_index()  # turn the group labels back into normal columns
    )
    return out


def check(name, df, cols):
    """Print row count, blanks, infinite values and min / max for the chosen columns."""
    print(f"\n=== {name}: {len(df):,} rows ===")
    num = df[cols]  # just the columns we care about
    print("NaNs:", int(num.isna().sum().sum()), "| inf:", int(np.isinf(num.to_numpy()).sum()))
    print(num.describe().loc[["min", "max", "mean"]].round(2).to_string())  # min / max / mean per column


def main():
    hourly = pd.read_parquet(config.PROCESSED / "hourly_panel.parquet")  # load the cleaned table
    hourly = add_hourly_columns(hourly)  # add the new columns

    daily = daily_table(hourly)  # all hours -> one row per zone-day
    peak = daily_table(hourly[hourly["is_peak"]])  # peak hours only (weekdays, 6-21, no holidays) -> one row per zone-weekday

    check("hourly_features", hourly, NEW_COLS)
    print("is_peak share of hours:", round(hourly["is_peak"].mean(), 3))
    daily_cols = ["spread", "da_price", "rt_price", "load_gw", "load_pct_max", "temp_mean", "temp_max",
                  "temp_min", "gas_price", "rt_range"]
    check("daily_features", daily, daily_cols)
    print("hours per day:", daily["n_hours"].value_counts().to_dict())
    check("peak_features", peak, daily_cols)
    print("peak hours per day:", peak["n_hours"].value_counts().to_dict())

    # Save each table twice: parquet (fast, keeps types) and csv (opens in Excel).
    for name, table in [("hourly_features", hourly), ("daily_features", daily), ("peak_features", peak)]:
        table.to_parquet(config.PROCESSED / f"{name}.parquet")
        table.to_csv(config.PROCESSED / f"{name}.csv", index=False)


if __name__ == "__main__":
    main()
