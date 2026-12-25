"""Scope, variables, thresholds."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SAMPLES_DIR = DATA / "samples"
BOUNDARIES = DATA / "boundaries" / "regions.geojson"
WAREHOUSE = ROOT / "warehouse"
DB_PATH = WAREHOUSE / "weather.db"
BRONZE_DIR = WAREHOUSE / "bronze_files"

STEP = 0.25  # native grid spacing of ERA5 and ECMWF IFS 0.25 deg (Open-Meteo)
STATES = ["GA", "TR", "MH", "SK"]  # Goa, Tripura, Maharashtra, Sikkim — all districts of each state
# nodes requested = every 0.25 deg node whose cell touches a state polygon
VARIABLES = {
    # name: (unit as returned by Open-Meteo, lo, hi) plausible hourly range
    "temperature_2m": ("°C", -45.0, 50.0),
    "wind_speed_10m": ("km/h", 0.0, 200.0),
    "precipitation": ("mm", 0.0, 150.0),
    "shortwave_radiation": ("W/m²", 0.0, 1400.0),
    "cloud_cover": ("%", 0.0, 100.0),
    "dew_point_2m": ("°C", -50.0, 40.0),
    "wind_speed_100m": ("km/h", 0.0, 250.0),
}
# daily aggregation of the (areal-mean) hourly series -> list of (suffix, func)
DAILY_AGG = {
    "temperature_2m": ["mean", "min", "max"],
    "wind_speed_10m": ["mean", "max"],
    "precipitation": ["sum"],
    "shortwave_radiation": ["mean"],
    "cloud_cover": ["mean"],
    "dew_point_2m": ["mean"],
    "wind_speed_100m": ["mean", "max"],
}
# Products. tier decides which version wins; later fetch time breaks ties within a tier.
PRODUCTS = {
    "ERA5_PRELIM": {"kind": "actual", "tier": 1},   # preliminary (ERA5T-like) snapshot
    "ERA5_FINAL": {"kind": "actual", "tier": 2},    # final reanalysis
    "IFS025_RUN": {"kind": "forecast", "tier": 1},  # one ECMWF IFS 0.25 deg run
}
IST_OFFSET_MIN = 330          # daily aggregation is on the India (IST) civil day
MIN_HOURS_FULL_DAY = 24
GRID_TOL_DEG = 0.01           # returned grid node vs requested node
COVERAGE_MIN = 0.99           # share of a region's area covered by requested nodes


