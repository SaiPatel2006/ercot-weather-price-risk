"""Shared settings for the ERCOT temperature / load / price RSM study."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
OUTPUTS = ROOT / "outputs"

# One year, Central Prevailing Time. END is exclusive.
START = "2025-10-01"
END = "2026-10-01"
TZ = "US/Central"

LOAD_ZONES = ["LZ_HOUSTON", "LZ_NORTH", "LZ_SOUTH", "LZ_WEST"]

# gridstatus.io weather-zone load columns -> load zone.
WEATHER_TO_LOAD_ZONE = {
    "coast": "LZ_HOUSTON",
    "north": "LZ_NORTH",
    "north_central": "LZ_NORTH",
    "east": "LZ_NORTH",
    "southern": "LZ_SOUTH",
    "south_central": "LZ_SOUTH",
    "west": "LZ_WEST",
    "far_west": "LZ_WEST",
}

# One representative airport per load zone: (name, lat, lon).
WEATHER_POINTS = {
    "LZ_HOUSTON": ("Houston IAH", 29.98, -95.34),
    "LZ_NORTH": ("Dallas-Fort Worth", 32.90, -97.04),
    "LZ_SOUTH": ("San Antonio", 29.53, -98.47),
    "LZ_WEST": ("Midland", 31.94, -102.19),
}
