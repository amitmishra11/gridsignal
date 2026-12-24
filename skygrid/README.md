# SkyGrid – reliable weather data product for districts, states and any point

A reproducible pipeline that turns gridded weather data (ERA5 reanalysis + ECMWF IFS forecast runs) into
**trustworthy district- and state-level daily weather tables**, a **point-query** capability, a
**forecast-vs-actual** view and an **"as-of" (what did we know then?)** view – with provenance, quality flags,
idempotent reruns, late-forecast handling and reanalysis corrections.

* Regions: **Maharashtra Konkan / Mumbai coast (state-level region `MH` + 7 districts)**, **Goa (state + 2 districts)**, **Sikkim (state + 4 districts)** and **Tripura (state + 8 districts)** – **25 regions (4 states + 21 districts)**. Maharashtra is limited to its seven coastal districts (Mumbai City/Suburban, Thane, Palghar, Raigad, Ratnagiri, Sindhudurg) because the whole state would need ~800 grid nodes per run.
* Actuals: declared window **2026-12-07 … 2026-12-13 IST** of ERA5. Because hourly data are stored in UTC, the stored IST days run **2026-12-07 … 2026-12-14** and the edge days are flagged `PARTIAL_DAY`. **2,200 actual gold rows.**
* Forecasts: **nine 00 UTC IFS 0.25° runs (2026-12-05 … 2026-12-13)**, 4 forecast days each, **12,375 forecast gold rows**; every vintage is kept.
* Metrics: **7 variables → 11 daily metrics** (temperature mean/min/max, dewpoint mean, 10 m wind mean/max, 100 m wind mean/max, precipitation sum, cloud cover mean, radiation mean).
* Everything runs offline from the bundled sample files (`data/samples/raw`, ~0.2 MB; 10 bronze files in the built warehouse).

## 1. Sources and why

| Need | Source | Notes |
|---|---|---|
| Observed / "actual" weather | **ERA5 reanalysis, 0.25°, hourly** via Open-Meteo archive API (`archive-api.open-meteo.com`, `models=era5`) | Open, gap-free, consistent history. ERA5 is a *reanalysis*, not station data – it is a model-assimilated estimate, smoother than point observations (see limitations). |
| Forecasts | **ECMWF IFS 0.25°, one file per model run** via Open-Meteo *single-runs* API (`models=ecmwf_ifs025&run=…`) | Lets us keep every run separately (issue time, lead time) instead of only a continuously overwritten "latest forecast". |
| District / state geometry | **geoBoundaries gbOpen India ADM1 + ADM2** (CC BY 4.0, simplified) | ADM2 polygons carry no parent state; districts are assigned to a state by a representative point lying in the ADM1 polygon. Cut to Goa, Tripura, Sikkim and the seven coastal districts of Maharashtra in `data/boundaries/regions.geojson`. |
| Second forecast provider (comparison only) | **NOAA GFS 0.25° (GRIB2)** | Real GRIB2 read via byte ranges and cfgrib/xarray (`src/wx/gfs.py`), one bundled cropped run; see section 9. |

Why Open-Meteo rather than raw GRIB/NetCDF? It serves ERA5/IFS values for explicit grid nodes with harmonised units, needs no account, and is easy to reproduce. Trade-off: it is a third-party re-distribution layer – the raw responses are archived in bronze together with request URL, model and fetch time so that this dependency is auditable.

Variables: `temperature_2m` (°C), `dew_point_2m` (°C), `wind_speed_10m` (km/h), `wind_speed_100m` (km/h), `precipitation` (mm, **accumulated over the preceding hour**), `shortwave_radiation` (W/m², mean over the preceding hour), `cloud_cover` (%).

## 2. Architecture

```
manifest.jsonl + raw/*.json.gz ─► BRONZE bronze_file (sha256, product, issue_ts, known_ts, fetch_ts, status, error) + immutable copy of the payload
                               ─► SILVER silver_grid           node × hour × variable, per file  (for point queries)
                                         silver_region_hourly  area-weighted region × hour × variable, per file
                               ─► GOLD   gold_actual_daily     region × IST-day × metric   (best version, provenance, flag, version_no)
                                         gold_forecast_daily   region × run × IST-day × metric (lead days)
                                         gold_change_log       every insert / correction / late arrival / refresh
                                         dq_result, pipeline_run (+ fingerprint)
```

Code (`src/wx`): `config.py` (scope, units, ranges), `geo.py` (regions, nodes, weights), `acquire.py`, `pipeline.py`, `query.py` (region/point/as-of/verification), `analysis.py`, `agent.py`, `cli.py`, `demo.py`.

### 2.1 From grid to district/state
1. A **grid node** is a 0.25° point; its **cell** is the 0.25° square around it. The nodes requested are all nodes whose cell touches a state polygon (coverage is checked at ≥ 99 %).
2. **Weights:** for each region (state *and* district) and each cell, weight = area(cell ∩ region) × cos(latitude), normalised to 1. Only the part of a cell inside the region counts, so coastal cells that are mostly sea contribute in proportion to their land share. Small districts that fit inside one or two cells simply inherit those cells' values (and are therefore not independent of their neighbours – a resolution limit, not a bug).
3. **Hourly regional value** = weighted mean of the nodes with valid data; requires ≥ 90 % of the weight to be valid, otherwise the hour is dropped (no silent extrapolation).
4. **Daily metrics** are computed on the **IST civil day** (UTC+5:30) from the hourly areal mean: temperature mean/min/max, dewpoint mean, wind mean/max, precipitation **sum**, radiation mean, cloud mean. A day with < 24 valid hours is flagged `PARTIAL_DAY` and excluded from verification (the first/last day of a UTC-based request is partial in IST).
5. State values are computed from the state polygon directly (not as an average of districts), so they don't double count.
6. **Point query** (`python -m wx point lat lon variable valid_ts`): bilinear interpolation of the 4 surrounding nodes, returning value, region, and the nodes/weights/product/known-time used. Points outside the loaded grid raise an error rather than extrapolating. `silver_grid` carries an index (`ix_sg_point` on lat, lon, variable, valid_ts; created after each run) so a point lookup takes ~0.03 s.

## 3. Reliability design

### 3.1 Versions and "what is true now" vs "what did we know then"
Every file has an **issue time** (model run, forecasts only) and a **known time** (`known_ts` – when the data became available to us). Silver keeps *all* versions; gold picks the winner deterministically:

| Kind | Rule |
|---|---|
| **Actual** (per region, hour, variable) | Higher-tier product wins (`ERA5_FINAL` > `ERA5_PRELIM`); within a tier the later `known_ts` wins. |
| **Forecast** (per run, region, hour, variable) | Latest `known_ts` for that run wins (a re-delivered run replaces itself, runs never overwrite each other). |
| **"Latest forecast" for a date** | The most recently **issued** eligible run, *not* the most recently **arrived** one. |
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
pip install -r requirements.txt           # numpy, shapely, pytest (+ duckdb, fastapi, uvicorn)
export PYTHONPATH=src                     # PowerShell: $env:PYTHONPATH="src"
python -m wx demo                         # full scenario in isolated warehouse/demo  (output: docs/demo_output.txt)
python -m wx run                          # load data/samples into warehouse/weather.db
python -m wx report                       # docs/example_results.md
python -m wx ask "How accurate is the 2-day temperature forecast?"
python -m wx ask "Point query at 15.4909, 73.8278 on 10 Dec 2026 06:00 UTC"
python -m wx point 15.4909 73.8278 temperature_2m 2026-12-10T06:00
python -m wx acquire --era5 2026-12-07 2026-12-13 --runs 2026-12-05T00:00 2026-12-13T00:00   # needs internet
python -m wx export                       # Parquet through DuckDB
pytest                                    # 7 tests
```

Operationally: schedule `acquire` (new runs each day + ERA5 for recent days) then `run`; idempotency makes over-running safe.

## 5. Demo walkthrough (`python -m wx demo`, saved in `docs/demo_output.txt`)

1. **First run** – 7 forecast runs, a *preliminary* ERA5 snapshot and one corrupt file are delivered (the 12-12 run is absent): 9 files loaded, corrupt file quarantined, actual rows flagged `PRELIMINARY`, default forecast for Tripura on 14-Dec comes from the 12-13 run (19.52 °C, lead 1 day).
2. **Rerun** – 0 new files, 0 inserts/updates, same fingerprint, 0 duplicate keys.
3. **Late run** – the 12-12 run arrives 32 h late (after the 12-13 run): 1,375 forecast rows inserted flagged `LATE_ARRIVAL`; "latest forecast for 14-Dec" still comes from the 12-13 run; the as-of view at 12-12 12:00 correctly shows the 12-11 run.
4. **Correction** – final ERA5 replaces the preliminary snapshot: Tripura 10-Dec mean temperature 19.56 → 18.76 °C, flagged `REVISED`, version 2; the as-of view at 15-Dec 00:00 still returns 19.56.
5. **Rerun** – idempotent.

**Honesty note:** the preliminary ERA5 snapshot is *synthetic* (final values +0.8 °C, rain ×1.3, wind ×1.05) because no real preliminary data was captured; and the sample `known_ts` values are *nominal* (runs: issue + 7 h; final ERA5: 2026-12-19) since all files were back-filled on 2026-12-23 (real fetch time kept in `fetch_ts`). Live acquisition uses the true fetch time.

## 6. Example results (`docs/example_results.md`)

Daily state temperatures, per-district 7-day summaries, forecast skill by lead (mean-temperature MAE about 0.7–0.8 °C, IFS vs ERA5 – note both are model products, so this measures agreement, not truth), and a point query for Panaji.

## 7. The agent

`python -m wx ask "<question>"` – a deterministic, rule-based parser (region or district, metric, date or range, intent) that reads the curated gold tables and prints the answer, the rows used, their quality flags and a standing caveat. Intents: daily value or range, average/total, ranking, default forecast, as-of replay ("as of 11 Dec 2026"), forecast-vs-reanalysis skill ("How accurate is the 2-day temperature forecast?"), and point queries ("Point query at 15.4909, 73.8278 on 10 Dec 2026 06:00 UTC"). It adds a Sikkim caution where relevant and never invents a value for a missing day. The same `respond()` function backs the web app at `/api/weather/ask`; an LLM tool call could use it as its tool.

## 8. Tests (`tests/test_pipeline.py`)

Weights/coverage/location; rerun idempotency; corrupt file and unit-change quarantine; final-replaces-preliminary + as-of; late run does not displace newer run; bilinear point query and out-of-grid error. 7 tests.

## 9. Second forecast provider: NOAA GFS (GRIB2)

`src/wx/gfs.py` downloads only the needed GRIB2 messages (2 m temperature and dewpoint, 10 m and 100 m u/v wind) from NOAA's public AWS bucket via byte ranges, decodes them with cfgrib/xarray, derives wind speed and direction from u/v, and area-weights them onto the same regions. The cropped result of the 2026-12-07 00Z run is bundled (`data/samples/gfs`), and the Analyses page / `docs/example_results.md` compare it with ERA5. Install `requirements-gfs.txt` to rebuild it with `python -m wx.gfs_cli`. It is not yet a full pipeline product with versioning.

## 10. Assumptions, limitations, trade-offs

* **Scope**: 4 states, 21 districts, 7 declared IST days, 7 variables, 9 forecast runs; code is generic in `config.STATES` / boundaries.
* **ERA5 is not observation**: it underestimates local extremes and convective rain at 0.25° (~25 km); coastal and hilly districts suffer most. No station/IMD validation was done.
* **Sikkim**: the grid is coarse over the Himalaya (large forecast bias, cold night-time values), so its values and errors need caution.
* **Resolution**: districts smaller than a few cells share values; weights are planar-area × cos(lat), not geodesic.
* **Open-Meteo dependency**: units/accumulation are harmonised by the provider; unit drift is caught by validation, but provider changes in methodology are not.
* **Time zones**: hourly storage is UTC; daily metrics are IST days (edge days partial). Daily figures cover the stored days 2026-12-07 … 2026-12-14 unless a date filter is applied.
* **Precipitation daily maxima / wind gusts** are taken from areal-mean hourly series, so they understate point extremes.
* **Not done**: population weighting, operational multi-provider blend, true station data, 6-hourly cycles, scheduler config.

## Web UIs

* **GridSignal app (current)** – from the repository root: `python -m app` serves the React dashboard and `/api/weather/*` at <http://127.0.0.1:8000> (see the root README). Tabs: Explore, Map & point, Forecast skill, Analyses, Reliability lab, Ask the data, Sources.
* **Legacy static dashboard** – `PYTHONPATH=src python -m wx.api` serves `web/index.html` (Chart.js from CDN) and the earlier JSON endpoints (`/api/meta`, `/api/series`, `/api/verification`, `/api/point`, `/api/quality`, `/api/changes`, `/api/regions.geojson`) at <http://127.0.0.1:8002>.
