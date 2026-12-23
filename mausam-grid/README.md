# Mausam Grid – reliable weather data product for Indian states and districts

A reproducible pipeline that turns gridded weather data (ERA5 reanalysis + ECMWF IFS forecast runs) into
**trustworthy district- and state-level daily weather tables**, a **point-query** capability, a
**forecast-vs-actual** view and an **"as-of" (what did we know then?)** view – with provenance, quality flags,
idempotent reruns, late-forecast handling and reanalysis corrections.

* Regions: **Maharashtra Konkan / Mumbai coast (state-level region + 7 districts)**, **Goa (state + 2 districts)**, **Sikkim (state + 4 districts)** and **Tripura (state + 8 districts)**. Maharashtra is limited to its seven coastal districts (Mumbai City/Suburban, Thane, Palghar, Raigad, Ratnagiri, Sindhudurg) because the whole state would need ~800 grid nodes per run; the region id is `MH`.
* Actuals: **7 days, 2026-12-07 … 2026-12-13** of ERA5. Forecasts: **nine 00 UTC IFS 0.25° runs (2026-12-05 … 2026-12-13)**, 4 forecast days each.
* Everything runs offline from the bundled sample files (`data/samples/raw`, ~0.2 MB).

## 1. Sources and why

| Need | Source | Notes |
|---|---|---|
| Observed / "actual" weather | **ERA5 reanalysis, 0.25°, hourly** via Open-Meteo archive API (`archive-api.open-meteo.com`, `models=era5`) | Open, gap-free, consistent history. ERA5 is a *reanalysis*, not station data – it is a model-assimilated estimate, smoother than point observations (see limitations). |
| Forecasts | **ECMWF IFS 0.25°, one file per model run** via Open-Meteo *single-runs* API (`models=ecmwf_ifs025&run=…`) | Lets us keep every run separately (issue time, lead time) instead of only a continuously overwritten "latest forecast". |
| District / state geometry | **geoBoundaries gbOpen India ADM1 + ADM2** (CC BY 4.0, simplified) | ADM2 polygons carry no parent state; districts are assigned to a state by their representative point lying in the ADM1 polygon. Cut to Goa + Tripura in `data/boundaries/regions.geojson` (89 kB). |

Why Open-Meteo rather than raw GRIB/NetCDF? It serves ERA5/IFS values for explicit grid nodes with harmonised units, needs no account, and is
easy to reproduce. Trade-off: it is a third-party re-distribution layer – the raw responses are archived in bronze together with request URL, model and fetch time so that this dependency is auditable.
(Note: the Python `urllib` of the build machine had an expired TLS trust chain, so `acquire.py` falls back to `curl`.)

Variables: `temperature_2m` (°C), `wind_speed_10m` (km/h), `precipitation` (mm, **accumulated over the preceding hour**), `shortwave_radiation` (W/m², mean over the preceding hour), `cloud_cover` (%).

## 2. Architecture

```
manifest.jsonl + raw/*.json.gz ─► BRONZE bronze_file (sha256, product, issue_ts, known_ts, fetch_ts, status, error) + immutable copy of the payload
                               ─► SILVER silver_grid           node × hour × variable, per file  (for point queries)
                                         silver_region_hourly  area-weighted region × hour × variable, per file
                               ─► GOLD   gold_actual_daily     region × IST-day × metric   (best version, provenance, flag, version_no)
                                         gold_forecast_daily   region × run × IST-day × metric (lead days)
                                         gold_change_log       every insert / correction / late arrival
                                         dq_result, pipeline_run (+ fingerprint)
```

Code (`src/wx`): `config.py` (scope, units, ranges), `geo.py` (regions, nodes, weights), `acquire.py`, `pipeline.py`, `query.py` (region/point/as-of/verification), `analysis.py`, `cli.py`, `demo.py`.

### 2.1 From grid to district/state
1. A **grid node** is a 0.25° point; its **cell** is the 0.25° square around it. The nodes requested are all nodes whose cell touches a state polygon (36 nodes for Goa + Tripura; coverage of both states is checked at 100 %).
2. **Weights:** for each region (state *and* district) and each cell, weight = area(cell ∩ region) × cos(latitude), normalised to 1. Only the part of a cell inside the region counts, so coastal cells that are mostly sea contribute in proportion to their land share. Small districts that fit inside one or two cells simply inherit those cells' values (and are therefore not independent of their neighbours – a resolution limit, not a bug). A region with no overlap would fall back to the nearest node rather than returning nothing.
3. **Hourly regional value** = weighted mean of the nodes with valid data; requires ≥ 90 % of the weight to be valid, otherwise the hour is dropped (no silent extrapolation).
4. **Daily metrics** are computed on the **IST civil day** (UTC+5:30) from the hourly areal mean: temperature mean/min/max, wind mean/max, precipitation **sum**, radiation mean, cloud mean. A day with < 24 valid hours is flagged `PARTIAL_DAY` and excluded from verification (the first/last day of a UTC-based request is partial in IST).
5. State values are computed from the state polygon directly (not as an average of districts), so they don't double count.
6. **Point query** (`python -m wx point lat lon variable valid_ts`): bilinear interpolation of the 4 surrounding nodes, returning value, region, and the nodes/weights/product/known-time used. Points outside the loaded grid raise an error rather than extrapolating.

## 3. Reliability design

### 3.1 Versions and "what is true now" vs "what did we know then"
Every file has an **issue time** (model run, forecasts only) and a **known time** (`known_ts` – when the data became available to us). Silver keeps *all* versions; gold picks the winner deterministically:

| Kind | Rule |
|---|---|
| **Actual** (per region, hour, variable) | Higher-tier product wins (`ERA5_FINAL` > `ERA5_PRELIM`); within a tier the later `known_ts` wins. |
| **Forecast** (per run, region, hour, variable) | Latest `known_ts` for that run wins (a re-delivered run replaces itself, runs never overwrite each other). |
| **"Latest forecast" for a date** | The most recently **issued** run, *not* the most recently **arrived** one. |
| **As-of view** | Re-evaluates the same rules ignoring everything with `known_ts` > the chosen time. |

### 3.2 Failure handling
| Concern | Handling |
|---|---|
| **Reruns / duplicates** | Files keyed by sha256 → skipped when already loaded; gold upserted by primary key and only rewritten on change; run **fingerprint** (hash of gold values + flags) is identical across reruns. |
| **Late forecast run** | A run delivered > 24 h after issue is stored normally but flagged `LATE_ARRIVAL` and logged. It does **not** displace a newer run in "latest forecast"; it **does** extend lead-time verification and as-of history. |
| **Reanalysis correction** | When final ERA5 arrives after a preliminary snapshot, gold rows are replaced (`PRELIMINARY` → `REVISED`, `version_no`+1), value changes recorded as `CORRECTION` (unchanged values as `PROMOTION`) in `gold_change_log`. The as-of view still returns the old value. |
| **Corrupt / structurally wrong file** | Own transaction; quarantined as `FAILED` with the reason; other files unaffected; retried on later runs. Checked: readable gzip/JSON, node count, **returned grid node = requested node** (±0.01°), **units unchanged** (e.g. °C→°F is rejected), every variable present with correct length. |
| **Bad values** | Out-of-range (per-variable physical limits) → dropped and counted in `dq_result`; nulls counted; hours with < 90 % spatial weight dropped. |
| **Provenance** | Every gold row carries product, known time, flag and version; change log has old/new value and reason. Bronze keeps the original payload + request metadata. |

Flags: `OK`, `PRELIMINARY`, `REVISED`, `PARTIAL_DAY`, `LATE_ARRIVAL` (combined with `|`).

## 4. Running it

```bash
pip install -r requirements.txt           # numpy, shapely, pytest
export PYTHONPATH=src                     # PowerShell: $env:PYTHONPATH="src"
python -m wx demo                         # full scenario in isolated warehouse/demo  (output: docs/demo_output.txt)
python -m wx run                          # load data/samples into warehouse/weather.db
python -m wx report                       # docs/example_results.md
python -m wx point 15.4909 73.8278 temperature_2m 2026-12-10T06:00
python -m wx acquire --era5 2026-12-07 2026-12-13 --runs 2026-12-05T00:00 2026-12-13T00:00   # needs internet
pytest                                    # 6 tests
```
Operationally: schedule `acquire` (new runs each day + ERA5 for recent days) then `run`; idempotency makes over-running safe.

## 5. Demo walkthrough (`docs/demo_output.txt`)
1. **First run** – 8 of 9 forecast runs (12-12 absent), a *preliminary* ERA5 snapshot, one corrupt file → 768 actual and 3 840 forecast gold rows, corrupt file quarantined, rows flagged `PRELIMINARY`.
2. **Rerun** – 0 new files, 0 inserts/updates, same fingerprint, 0 duplicate keys.
3. **Late run** – the 12-12 run arrives 32 h late (after the 12-13 run): 480 forecast rows inserted flagged `LATE_ARRIVAL`; "latest forecast for 14-Dec" still comes from the 12-13 run; the as-of view at 12-12 12:00 correctly shows the 12-11 run.
4. **Correction** – final ERA5 replaces the preliminary one: 768 updates, e.g. TR 10-Dec mean temperature 19.56 → 18.76 °C, flagged `REVISED`, version 2; as-of 15-Dec still returns 19.56.
5. **Rerun** – idempotent.
**Honesty note:** the preliminary ERA5 snapshot is *synthetic* (final values +0.8 °C, rain ×1.3, wind ×1.05) because no real preliminary data was captured; and the sample `known_ts` values are *nominal* (runs: issue + 7 h; final ERA5: 2026-12-19) since all files were back-filled on 2026-12-23 (real fetch time kept in `fetch_ts`). Live acquisition uses the true fetch time.

## 6. Example results (`docs/example_results.md`)
Daily state temperatures, per-district 7-day summaries (e.g. West Tripura had the most rain, 6.3 mm), forecast skill by lead (mean-temperature MAE 0.35–0.43 °C, Goa bias ≈ −0.4 °C for IFS vs ERA5 – note both are model products, so this measures agreement, not truth), and a point query for Panaji.

## 7. Tests (`tests/test_pipeline.py`)
Weights/coverage/location; rerun idempotency; corrupt file and unit-change quarantine; final-replaces-preliminary + as-of; late run does not displace newer run; bilinear point query and out-of-grid error.

## 8. Assumptions, limitations, trade-offs
* **Scope**: 2 states, 10 districts, 7 days, 5 variables; code is generic in `config.STATES` / boundaries.
* **ERA5 is not observation**: it underestimates local extremes and convective rain at 0.25° (~25 km); coastal and hilly districts suffer most. No station/IMD validation was done.
* **Resolution**: districts smaller than a few cells share values; weights are planar-area × cos(lat), not geodesic.
* **Open-Meteo dependency**: units/accumulation are harmonised by the provider; unit drift is caught by validation, but provider changes in methodology are not.
* **Time zones**: hourly storage is UTC; daily metrics are IST days (edge days partial).
* **Precipitation daily maxima / wind gusts** are taken from areal-mean hourly series, so they understate point extremes.
* **Not done**: population weighting, additional models (GFS), true station data, 6-hourly cycles, agent/Q&A layer (query functions are ready to back one), scheduler config.


## Second forecast provider: NOAA GFS (GRIB2)

wx/gfs.py downloads only the needed GRIB2 messages (2 m temperature and dewpoint, 10 m and 100 m u/v wind) from NOAA's public AWS bucket via byte ranges, decodes them with cfgrib/xarray, derives wind speed and direction from u/v, and area-weights them onto the same regions. The cropped result of the 2026-12-07 00Z run is bundled (data/samples/gfs), and section 7 of docs/example_results.md compares it with ERA5. Install equirements-gfs.txt to rebuild it with python -m wx.gfs_cli. It is not yet a full pipeline product with versioning.

## Web UI (full stack)

A FastAPI backend (src/wx/api.py) exposes daily series with as-of replay, forecast skill, point queries, DQ and change log; a static dashboard (web/index.html, Chart.js) consumes it.

```powershell
$env:PYTHONPATH='src'; python -m wx run; python -m wx.api   # http://127.0.0.1:8002
```

Endpoints: `/api/meta`, `/api/series`, `/api/verification`, `/api/point`, `/api/quality`, `/api/changes`, `/api/regions.geojson`. The dashboard has region/metric/as-of controls, observed-vs-forecast chart, skill chart, coverage map and a point-query form.

