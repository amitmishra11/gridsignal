# SkyGrid – reliable weather data product for districts, states and any point

SkyGrid turns gridded weather data (ERA5 reanalysis + ECMWF IFS forecast runs) into **trustworthy district- and
state-level daily weather tables**, **hourly regional series**, a **point-query** capability, a **forecast-vs-actual** view and an **as-of
(what did we know then?)** view. Every value carries its source, version and quality flag; reruns are safe, late
runs and reanalysis corrections are handled, and a rule-based agent answers with rows and caveats.

**Part of GridSignal:** the full-stack dashboard and API live at the repository root (`python -m app`,
<http://127.0.0.1:8000>). This folder holds the product pipeline, tests, samples and product CLI.

**Project guide:** [`GUIDE.md`](GUIDE.md) explains every file in this folder and its role.

## 1. What it does

- **Acquire / parse:** hourly ERA5 reanalysis and one file per ECMWF IFS 0.25° model run from Open-Meteo;
  district/state polygons from geoBoundaries; optional NOAA GFS 0.25° GRIB2 comparison sample.
- **Grid → region:** area weights (cell ∩ polygon × cos(lat)), 0.25° nodes, ≥ 99% coverage check, ≥ 90% valid
  weight per hour; hourly values are aggregated to IST civil days (11 daily metrics from 7 variables).
- **Bronze → silver → gold on SQLite:** raw payloads are kept byte-for-byte (SHA-256 keyed); silver keeps the
  grid nodes (for point queries) and region-hourly series; gold holds actual and forecast daily rows with version,
  flags, known time and provenance.
- **Reliability:** idempotent reruns with a fingerprint; every forecast vintage kept; latest *issued* run (not
  latest *arrived*) is the default forecast; as-of replay; preliminary → final ERA5 correction; late forecast runs
  flagged and logged; corrupt or unit-changed files quarantined; out-of-range values dropped and counted.
- **Point queries:** bilinear interpolation of the four surrounding 0.25° nodes; returns value, region, nodes,
  weights and provenance; points outside the loaded grid raise an error instead of extrapolating.
- **Analyses:** district temperatures, state trends and diurnal cycle, forecast skill by lead, wind, precipitation,
  solar (GHI), GFS comparison and a Panaji point-query example (`docs/example_results.md` and the web app).
- **Rule-based Q&A agent:** answers from gold only, lists the rows used and their flags, adds a standing caveat,
  and never invents a value for a missing day (no LLM, no API key).
- **Reproducible demo:** first run, idempotent rerun, late run, preliminary → final correction, rerun — in an
  isolated warehouse (`warehouse/demo/`); the main warehouse is not touched.
- **Web dashboard + API:** tabs Explore (daily rows **and hourly rows** for one region, variable and IST day),
  Map & point, Forecast skill, Analyses, Reliability lab, Ask the data, Sources at
  <http://127.0.0.1:8000/#/weather/explore>; JSON under `/api/weather/*` (including `/api/weather/hourly`);
  Swagger at `/docs`.

## 2. Scope

| Item | Value |
|---|---|
| Regions | **54 regions: 4 states + 50 districts — all districts of the four states.** Goa (`GA` + 2 districts), Tripura (`TR` + 8), Maharashtra (`MH` + 36 districts, the whole state) and Sikkim (`SK` + 4; the ADM2 release lists 4 — Pakyong and Soreng, created in 2021, are not in it). The 0.25° grid has **566 nodes** around these states; coverage is 1.0 for every state |
| Declared window | **2026-12-07 … 2026-12-13 IST** (7 IST days). Hourly data are stored in UTC, so the stored IST days run 2026-12-07 … 2026-12-14; the edge days are `PARTIAL_DAY` (7 Dec: 19 valid hours, 14 Dec: 5 valid hours) |
| Actuals | **4,752 actual gold rows** = 54 regions × 11 metrics × 8 stored IST days; flags: 3,564 `OK`, 1,188 `PARTIAL_DAY` |
| Forecasts | **Ten 00 UTC IFS 0.25° runs (2026-12-04 … 2026-12-13)** — one run per day, starting three days before the 7 Dec period. Each run delivers 96 UTC hours (4 days); on IST civil days it spans 5 dates (lead 0–4), with the first and last date `PARTIAL_DAY`. Every vintage is kept: **29,700 forecast gold rows** = 10 × 54 × 11 × 5 |
| Metrics | **7 variables → 11 daily metrics** (temperature mean/min/max, dewpoint mean, 10 m wind mean/max, 100 m wind mean/max, precipitation sum, cloud cover mean, radiation mean) |
| Bronze files | **11** in the built warehouse: 1 ERA5 final + 10 IFS runs; plus one cropped GFS run for comparison |
| Warehouse | `warehouse/weather.db` (SQLite; git-ignored; built on first run) — 4,457,648 silver grid rows, 425,202 silver region-hourly rows, 4,752 actual gold rows, 29,700 forecast gold rows |
| Offline | Yes — everything runs from the bundled sample files |

## 3. Datasets

### 3.1 Bundled files

| Path | What it contains |
|---|---|
| `data/samples/raw/` | 11 gzip-JSON files (4.4 MB): `era5_2026-12-07_2026-12-13.json.gz` (final ERA5, hourly, 0.25°) and `ifs025_run_2026-12-04T0000.json.gz` … `ifs025_run_2026-12-13T0000.json.gz` (ten 00 UTC runs) |
| `data/samples/manifest.jsonl` | One record per file: `file_name, product, issue_ts, known_ts, fetch_ts, source, model, start/end, forecast_days` |
| `data/boundaries/regions.geojson` | 54 region polygons (4 states + 50 districts) plus a top-level `metadata` block: source, boundary IDs (`IND-ADM1-93758946`, year 2011, CC BY 2.5 IN; `IND-ADM2-76128533`, year 2021, ODbL 1.0), source organisations, download URLs, retrieval date and scope |
| `data/samples/gfs/gfs_cropped.json` | Cropped NOAA GFS 0.25° run 2026-12-07 00Z (2 m temperature, dewpoint, 10/100 m wind), comparison only |
| `warehouse/` (git-ignored) | `weather.db` (main warehouse), `bronze_files/` (immutable payload copies), `demo/` (demo warehouse) |

### 3.2 Sources and why

| Need | Source | Notes |
|---|---|---|
| Observed / "actual" weather | **ERA5 reanalysis, 0.25°, hourly** via Open-Meteo archive API (`archive-api.open-meteo.com`, `models=era5`) | Open, gap-free, consistent history. ERA5 is a *reanalysis*, not station data – it is a model-assimilated estimate, smoother than point observations (see limitations). |
| Forecasts | **ECMWF IFS 0.25°, one file per model run** via Open-Meteo *single-runs* API (`models=ecmwf_ifs025&run=…`) | Lets us keep every run separately (issue time, lead time) instead of only a continuously overwritten "latest forecast". |
| District / state geometry | **geoBoundaries gbOpen India ADM1 + ADM2** (ADM1: CC BY 2.5 IN, DataMeet; ADM2: ODbL 1.0, Pathways Data Pvt. Ltd. / lgdirectory.gov.in) | ADM2 polygons carry no parent state; districts are assigned to a state by a representative point lying in the ADM1 polygon. Cut to all districts and the states of Goa, Tripura, Maharashtra and Sikkim in `data/boundaries/regions.geojson`; the boundary version, year, licence and retrieval date are stored in the file's `metadata` block. |
| Second forecast provider (comparison only) | **NOAA GFS 0.25° (GRIB2)** | Real GRIB2 read via byte ranges and cfgrib/xarray (`src/wx/gfs.py`), one bundled cropped run; see section 10. |

Why Open-Meteo rather than raw GRIB/NetCDF? It serves ERA5/IFS values for explicit grid nodes with harmonised
units, needs no account, and is easy to reproduce. Trade-off: it is a third-party re-distribution layer – the raw
responses are archived in bronze together with request URL, model and fetch time so that this dependency is
auditable.

**Variables and units:** `temperature_2m` (°C), `dew_point_2m` (°C), `wind_speed_10m` (km/h), `wind_speed_100m`
(km/h), `precipitation` (mm, accumulated over the preceding hour), `shortwave_radiation` (W/m², mean over the
preceding hour), `cloud_cover` (%).

**Daily metrics (11):** `temperature_2m_mean/min/max`, `dew_point_2m_mean`, `wind_speed_10m_mean/max`,
`wind_speed_100m_mean/max`, `precipitation_sum`, `shortwave_radiation_mean`, `cloud_cover_mean`.

### 3.3 Time conventions and partial days

- Hourly values are stored in **UTC**; daily metrics are computed on the **IST civil day** (UTC+5:30).
- The ERA5 request covers 2026-12-07 00:00 UTC … 2026-12-13 23:00 UTC (168 hours). Converted to IST days, this
  gives 2026-12-07 (19 valid hours), 2026-12-08 … 2026-12-13 (24 hours each) and 2026-12-14 (5 valid hours).
- Days with fewer than 24 valid hours are flagged `PARTIAL_DAY`; **14 Dec lies outside the declared window**.
  Forecast verification excludes `PARTIAL_DAY` rows (both actual and forecast), and the example analyses and web
  Analytics use the **six full IST days (8–13 Dec 2026)** for averages and totals; the state trend chart shows all
  7 declared IST days and marks 7 Dec as partial.
- Each IFS run is requested as 96 UTC hours (4 days). On IST civil days it therefore spans 5 dates (lead 0–4),
  with the first and last date `PARTIAL_DAY`.

### 3.4 Verified data facts

- **Counts:** 54 regions × 11 metrics × 8 IST days = 4,752 actual rows; 10 runs × 54 regions × 11 metrics × 5 IST
  dates = 29,700 forecast rows; 11 bronze files (all loaded, 0 failed); 566 grid nodes; 312 distinct UTC hours.
- **Forecast runs by lead:** every run covers dates from issue date (lead 0) to issue + 4 days (lead 4).
- **Flags in the main warehouse:** actual rows: 3,564 `OK`, 1,188 `PARTIAL_DAY`; forecast rows: 17,796 `OK`, 11,904
  `PARTIAL_DAY` (no late runs or preliminary values are present in the main warehouse — those live in the demo).
  24 of the `PARTIAL_DAY` forecast rows are full-date rows where the IFS source had missing precipitation hours;
  they stay flagged and are excluded from verification.
- **Missing source hours:** each IFS response has a null at the issue hour (00 UTC) for precipitation and shortwave
  radiation (accumulated fields), and a few precipitation hours are null over the hills. Hours with < 90 % valid
  weight are dropped instead of extrapolated, so silver holds 425,202 region-hour rows (1,182 fewer than the
  426,384 expected from 54 regions × (168 + 10 × 96) hours × 7 variables).
- **Forecast skill (mean temperature, leads 1–3, 6 pairs per region):** MAE across all 54 regions is
  **0.64–0.66 °C** per lead (lead 1: 0.664, lead 2: 0.654, lead 3: 0.640; mean bias −0.33 … −0.24 °C); state areas:
  GA **0.37–0.43 °C**, MH **0.23–0.30 °C**, TR **0.35–0.39 °C**; Sikkim is **1.64–1.97 °C** (cold, hilly, coarse
  grid); district range 0.15–2.78 °C. Forecast error is forecast-vs-ERA5 agreement, not truth against weather
  stations.
- **Synthetic / nominal in samples:** the preliminary ERA5 snapshot used in the demo is synthetic (final values
  +0.8 °C, rain ×1.3, wind ×1.05) and clearly labelled; sample `known_ts` values are nominal (forecast runs:
  issue + 7 h; final ERA5: 2026-12-19) because all weather samples were back-filled on 2026-12-23/24. The real fetch
  time is kept in `fetch_ts`.

## 4. Architecture

```
manifest.jsonl + raw/*.json.gz ─► BRONZE bronze_file (sha256, product, issue_ts, known_ts, fetch_ts, status, error) + immutable copy of the payload
                               ─► SILVER silver_grid           node × hour × variable, per file  (for point queries)
                                         silver_region_hourly  area-weighted region × hour × variable, per file
                               ─► GOLD   gold_actual_daily     region × IST-day × metric   (best version, provenance, flag, version_no)
                                         gold_forecast_daily   region × run × IST-day × metric (lead days)
                                         gold_change_log       every insert / correction / late arrival / refresh
                                         dq_result, pipeline_run (+ fingerprint)
```

Code (`src/wx`): `config.py` (scope, units, ranges), `geo.py` (regions, nodes, weights), `acquire.py`,
`pipeline.py`, `query.py` (region/point/as-of/verification), `analysis.py`, `agent.py`, `cli.py`, `demo.py`,
`gfs.py` + `gfs_cli.py` (GFS comparison), `export.py`, `api.py` (legacy dashboard).

### 4.1 From grid to district/state

1. A **grid node** is a 0.25° point; its **cell** is the 0.25° square around it. The nodes requested are all nodes
   whose cell touches a state polygon (coverage is checked at ≥ 99 %).
2. **Weights:** for each region (state *and* district) and each cell, weight = area(cell ∩ region) × cos(latitude),
   normalised to 1. Only the part of a cell inside the region counts, so coastal cells that are mostly sea
   contribute in proportion to their land share. Small districts that fit inside one or two cells simply inherit
   those cells' values (and are therefore not independent of their neighbours – a resolution limit, not a bug).
3. **Hourly regional value** = weighted mean of the nodes with valid data; requires ≥ 90 % of the weight to be
   valid, otherwise the hour is dropped (no silent extrapolation).
4. **Daily metrics** are computed on the **IST civil day** (UTC+5:30) from the hourly areal mean: temperature
   mean/min/max, dewpoint mean, wind mean/max, precipitation **sum**, radiation mean, cloud mean. A day with < 24
   valid hours is flagged `PARTIAL_DAY` and excluded from verification (the first/last day of a UTC-based request
   is partial in IST).
5. State values are computed from the state polygon directly (not as an average of districts), so they don't
   double count.
6. **Point query** (`python -m wx point lat lon variable valid_ts`): bilinear interpolation of the 4 surrounding
   nodes, returning value, region, and the nodes/weights/product/known-time used. Points outside the loaded grid
   raise an error rather than extrapolating. `silver_grid` carries an index (`ix_sg_point` on lat, lon, variable,
   valid_ts; created after each run) so a point lookup takes ~0.03 s.

## 5. Reliability design

### 5.1 Versions and "what is true now" vs "what did we know then"

Every file has an **issue time** (model run, forecasts only) and a **known time** (`known_ts` – when the data
became available to us). Silver keeps *all* versions; gold picks the winner deterministically:

| Kind | Rule |
|---|---|
| **Actual** (per region, hour, variable) | Higher-tier product wins (`ERA5_FINAL` > `ERA5_PRELIM`); within a tier the later `known_ts` wins. |
| **Forecast** (per run, region, hour, variable) | Latest `known_ts` for that run wins (a re-delivered run replaces itself, runs never overwrite each other). |
| **"Latest forecast" for a date** | The most recently **issued** eligible run, *not* the most recently **arrived** one. |
| **As-of view** | Re-evaluates the same rules ignoring everything with `known_ts` > the chosen time. |

### 5.2 Failure handling

| Concern | Handling |
|---|---|
| **Reruns / duplicates** | Files keyed by sha256 → skipped when already loaded; gold upserted by primary key and only rewritten on change; run **fingerprint** (hash of gold values + flags) is identical across reruns. |
| **Late forecast run** | A run delivered > 24 h after issue is stored normally but flagged `LATE_ARRIVAL` and logged. It does **not** displace a newer run in "latest forecast"; it **does** extend lead-time verification and as-of history. |
| **Reanalysis correction** | When final ERA5 arrives after a preliminary snapshot, gold rows are replaced (`PRELIMINARY` → `REVISED`, `version_no`+1), value changes recorded as `CORRECTION` (unchanged values as `PROMOTION`) in `gold_change_log`. The as-of view still returns the old value. |
| **Corrupt / structurally wrong file** | Own transaction; quarantined as `FAILED` with the reason; other files unaffected; retried on later runs. Checked: readable gzip/JSON, node count, **returned grid node = requested node** (±0.01°), **units unchanged** (e.g. °C→°F is rejected), every variable present with correct length. |
| **Bad values** | Out-of-range (per-variable physical limits) → dropped and counted in `dq_result`; nulls counted; hours with < 90 % spatial weight dropped. |
| **Provenance** | Every gold row carries product, known time, flag and version; change log has old/new value and reason. Bronze keeps the original payload + request metadata. |

Flags: `OK`, `PRELIMINARY`, `REVISED`, `PARTIAL_DAY`, `LATE_ARRIVAL` (combined with `|`).

## 6. How to run

### Option A – full GridSignal app (recommended)

From the **repository root**:

```bash
pip install -r requirements.txt        # FastAPI, uvicorn, numpy, shapely, duckdb, pytest
python -m app                          # builds missing warehouses, serves http://127.0.0.1:8000
```

- SkyGrid dashboard: <http://127.0.0.1:8000/#/weather/explore>
- Swagger API docs: <http://127.0.0.1:8000/docs>
- No Node is needed to run the app; Node 18+ is needed only to rebuild the React frontend
  (`cd frontend && npm ci && npm run build`, which writes `app/web`).

### Option B – product CLI

```bash
cd skygrid
pip install -r requirements.txt          # numpy, shapely, duckdb, pytest (+ fastapi, uvicorn)
export PYTHONPATH=src                    # PowerShell: $env:PYTHONPATH="src"

python -m wx run                          # load data/samples into warehouse/weather.db
python -m wx report                       # writes docs/example_results.md
python -m wx ask "How accurate is the 2-day temperature forecast?"
python -m wx ask "Point query at 15.4909, 73.8278 on 10 Dec 2026 06:00 UTC"
python -m wx point 15.4909 73.8278 temperature_2m 2026-12-10T06:00
python -m wx demo                         # full scenario in isolated warehouse/demo (output: docs/demo_output.txt)
python -m wx export                       # Parquet through DuckDB
python -m wx acquire --era5 2026-12-07 2026-12-13 --runs 2026-12-04T00:00 2026-12-13T00:00   # needs internet
pytest                                    # 8 tests
```

Operationally: schedule `acquire` (new runs each day + ERA5 for recent days) then `run`; idempotency makes
over-running safe.

### Option C – legacy static dashboard (optional)

`PYTHONPATH=src python -m wx.api` serves `web/index.html` (Chart.js from CDN) and the earlier JSON endpoints
(`/api/meta`, `/api/series`, `/api/verification`, `/api/point`, `/api/quality`, `/api/changes`,
`/api/regions.geojson`) at <http://127.0.0.1:8002>.

## 7. Demo walkthrough (`python -m wx demo`, saved in `docs/demo_output.txt`)

1. **First run** – 9 forecast runs (the 12-12 run is missing), a *preliminary* ERA5 snapshot and one corrupt file
   are delivered: 10 files loaded (9 runs + 1 preliminary snapshot), 26,730 forecast rows, corrupt file quarantined, actual rows flagged
   `PRELIMINARY`, default forecast for Tripura on 14-Dec comes from the 12-13 run (19.52 °C, lead 1 day).
2. **Rerun** – 0 new files, 0 inserts/updates, same fingerprint, 0 duplicate keys.
3. **Late run** – the 12-12 run arrives 32 h late (after the 12-13 run): 2,970 forecast rows inserted flagged
   `LATE_ARRIVAL`; "latest forecast for 14-Dec" still comes from the 12-13 run; the as-of view at 12-12 12:00
   correctly shows the 12-11 run.
4. **Correction** – final ERA5 replaces the preliminary snapshot: Tripura 10-Dec mean temperature 19.56 → 18.76 °C,
   flagged `REVISED`, version 2; the as-of view at 15-Dec 00:00 still returns 19.56.
5. **Rerun** – idempotent.

**Honesty note:** the preliminary ERA5 snapshot is *synthetic* (final values +0.8 °C, rain ×1.3, wind ×1.05)
because no real preliminary data was captured; and the sample `known_ts` values are *nominal* (runs: issue + 7 h;
final ERA5: 2026-12-19) since all files were back-filled on 2026-12-23/24 (real fetch time kept in `fetch_ts`). Live
acquisition uses the true fetch time.

## 8. Example results (`docs/example_results.md`)

Daily state temperatures, per-district six-full-day summaries for all 50 districts, forecast skill by lead, wind comparison,
precipitation distribution, solar resource, GFS comparison and a point query for Panaji. Highlights:

- **Forecast skill (mean temperature, leads 1–3):** MAE across all 54 regions is **0.64–0.66 °C**; state areas:
  GA **0.37–0.43 °C**, MH **0.23–0.30 °C**, TR **0.35–0.39 °C**, Sikkim **1.64–1.97 °C**. Forecast error is
  IFS-vs-ERA5 agreement, not truth against stations.
- **Wettest state:** Sikkim (56.6 mm over the six full IST days); GA and MH are dry in this window, TR has 2.5 mm.
- **Solar:** mean daily GHI about 5.5 kWh/m² (GA), 4.9 (MH), 4.0 (TR), 2.7 (SK), with mean cloud cover 1–69 %.
- **Point query:** Panaji (15.4909, 73.8278), 2026-12-10 06:00 UTC = **31.09 °C**, region `GA-NORTH_GOA`
  (bilinear from 4 nodes).
- All statistics use the six full IST days (8–13 Dec 2026); 7 Dec (19 h) and 14 Dec (5 h) are `PARTIAL_DAY`.

## 9. The agent

`python -m wx ask "<question>"` – a deterministic, rule-based parser (region or district, metric, date or range,
intent) that reads the curated gold tables and prints the answer, the rows used, their quality flags and a standing
caveat. Intents: daily value or range, average/total, ranking, default forecast, as-of replay ("as of 11 Dec
2026"), forecast-vs-reanalysis skill ("How accurate is the 2-day temperature forecast?"), and point queries ("Point
query at 15.4909, 73.8278 on 10 Dec 2026 06:00 UTC"). It adds a Sikkim caution where relevant and never invents a
value for a missing day. The same `respond()` function backs the web app at `/api/weather/ask`; an LLM tool call
could use it as its tool.

## 10. Tests (`tests/test_pipeline.py`)

Weights/coverage/location; rerun idempotency; corrupt file and unit-change quarantine; final-replaces-preliminary
+ as-of; late run does not displace newer run; bilinear point query and out-of-grid error; GFS wind and sample;
hourly winners and as-of replay (`region_hourly`).
8 tests, run with `pytest` from this folder.

## 11. Second forecast provider: NOAA GFS (GRIB2)

`src/wx/gfs.py` downloads only the needed GRIB2 messages (2 m temperature and dewpoint, 10 m and 100 m u/v wind)
from NOAA's public AWS bucket via byte ranges, decodes them with cfgrib/xarray, derives wind speed and direction
from u/v, and area-weights them onto the same regions. The cropped result of the 2026-12-07 00Z run is bundled
(`data/samples/gfs`), and the Analyses page / `docs/example_results.md` compare it with ERA5. Install
`requirements-gfs.txt` to rebuild it with `python -m wx.gfs_cli`. It is not yet a full pipeline product with
versioning.

## 12. Assumptions, limitations, trade-offs

- **Scope:** 4 states, 50 districts, 7 declared IST days, 7 variables, 10 forecast runs; code is generic in
  `config.STATES` / boundaries. Boundaries are a fixed snapshot (ADM1 2011, ADM2 2021); the ADM2 release has 4 Sikkim
  districts, so Pakyong and Soreng are not separate regions.
- **ERA5 is not observation:** it underestimates local extremes and convective rain at 0.25° (~25 km); coastal and
  hilly districts suffer most. No station/IMD validation was done.
- **Sikkim:** the grid is coarse over the Himalaya (large forecast bias, cold night-time values), so its values and
  errors need caution.
- **Resolution:** districts smaller than a few cells share values; weights are planar-area × cos(lat), not geodesic.
- **Open-Meteo dependency:** units/accumulation are harmonised by the provider; unit drift is caught by validation,
  but provider changes in methodology are not.
- **Time zones:** hourly storage is UTC; daily metrics are IST days. The declared window is 7–13 Dec 2026 IST; the
  stored 14 Dec (5 hours) is outside it, and the first and last UTC-bounded days are `PARTIAL_DAY`. Daily figures
  cover the stored days 2026-12-07 … 2026-12-14 unless a date filter is applied; statistics and verification exclude
  `PARTIAL_DAY` rows.
- **Precipitation daily maxima / wind gusts** are taken from areal-mean hourly series, so they understate point
  extremes.
- **Not done:** population weighting, operational multi-provider blend, true station data, 6-hourly cycles,
  scheduler config.
