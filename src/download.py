"""Download raw data for config.START..config.END into data/raw (cached; delete a file to re-fetch).

Sources:
  1-3. gridstatus.io API (key in .env as GRIDSTATUS_API_KEY)
       - ercot_spp_day_ahead_hourly   day-ahead load zone prices, hourly
       - ercot_spp_real_time_15_min   real-time load zone prices, 15-minute
       - ercot_load_by_weather_zone   actual load, hourly, 8 weather zones
  4.   Open-Meteo archive API (ERA5 reanalysis), hourly 2 m temperature, no account
  5.   U.S. EIA Henry Hub daily spot price (series RNGWHHD), no account
"""

import logging
import os

import pandas as pd
import requests
from dotenv import load_dotenv

import config

log = logging.getLogger(__name__)

EIA_HENRY_HUB_URL = "https://www.eia.gov/dnav/ng/hist_xls/RNGWHHDd.xls"
OPEN_METEO_URL = "https://archive-api.open-meteo.com/v1/archive"


def _client():
    from gridstatusio import GridStatusClient

    load_dotenv(config.ROOT / ".env")
    return GridStatusClient(api_key=os.environ["GRIDSTATUS_API_KEY"])


def _cached(name, fetch):
    path = config.RAW / name
    if path.exists():
        log.info("cached  %s", path.name)
        return pd.read_parquet(path)
    log.info("fetch   %s", path.name)
    df = fetch()
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path)
    return df


def _zone_prices(dataset):
    df = _client().get_dataset(
        dataset,
        start=config.START,
        end=config.END,
        timezone="market",
        filter_column="location",
        filter_value=config.LOAD_ZONES,
        filter_operator="in",
        verbose=False,
    )
    # Real-time also returns energy-weighted zones (LZ_*_EW); keep the plain load zone price,
    # which is the same price type as the day-ahead series.
    df = df[(df["location_type"] == "Load Zone") & df["location"].isin(config.LOAD_ZONES)]
    return df.reset_index(drop=True)


def dam_prices():
    return _cached("ercot_dam_spp.parquet", lambda: _zone_prices("ercot_spp_day_ahead_hourly"))


def rtm_prices():
    return _cached("ercot_rtm_spp.parquet", lambda: _zone_prices("ercot_spp_real_time_15_min"))


def load_by_weather_zone():
    def fetch():
        return _client().get_dataset(
            "ercot_load_by_weather_zone", start=config.START, end=config.END,
            timezone="market", verbose=False,
        )

    return _cached("ercot_load_weather_zone.parquet", fetch)


def temperatures():
    def fetch():
        # Request in UTC (no DST gaps/duplicates), padded a day each side, then trim to the window.
        start = (pd.Timestamp(config.START) - pd.Timedelta(days=1)).date()
        end = pd.Timestamp(config.END).date()
        frames = []
        for zone, (name, lat, lon) in config.WEATHER_POINTS.items():
            r = requests.get(OPEN_METEO_URL, timeout=60, params={
                "latitude": lat,
                "longitude": lon,
                "start_date": str(start),
                "end_date": str(end),
                "hourly": "temperature_2m",
                "temperature_unit": "fahrenheit",
                "timezone": "GMT",
            })
            r.raise_for_status()
            h = r.json()["hourly"]
            frames.append(pd.DataFrame({
                "interval_start_utc": pd.to_datetime(h["time"], utc=True),
                "location": zone,
                "station": name,
                "temp_f": h["temperature_2m"],
            }))
        df = pd.concat(frames, ignore_index=True)
        df["interval_start_local"] = df["interval_start_utc"].dt.tz_convert(config.TZ)
        lo = pd.Timestamp(config.START, tz=config.TZ)
        hi = pd.Timestamp(config.END, tz=config.TZ)
        return df[(df["interval_start_local"] >= lo) & (df["interval_start_local"] < hi)].reset_index(drop=True)

    return _cached("temperature.parquet", fetch)


def henry_hub():
    def fetch():
        xls = config.RAW / "henry_hub_daily.xls"
        r = requests.get(EIA_HENRY_HUB_URL, timeout=60)
        r.raise_for_status()
        xls.write_bytes(r.content)
        df = pd.read_excel(xls, sheet_name="Data 1", skiprows=2, engine="calamine")
        df.columns = ["trade_date", "gas_price"]
        df["trade_date"] = pd.to_datetime(df["trade_date"])
        # Keep a few weeks before START so the first days can be forward-filled.
        lo = pd.Timestamp(config.START) - pd.Timedelta(days=14)
        df = df[(df["trade_date"] >= lo) & (df["trade_date"] < pd.Timestamp(config.END))]
        return df.dropna().reset_index(drop=True)

    return _cached("henry_hub_daily.parquet", fetch)


def download_all():
    return {
        "dam": dam_prices(),
        "rtm": rtm_prices(),
        "load": load_by_weather_zone(),
        "temp": temperatures(),
        "gas": henry_hub(),
    }


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for k, v in download_all().items():
        print(f"{k:5s} {v.shape}")
