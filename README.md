# SkyGrid – hourly weather you can trace and trust

SkyGrid turns ERA5 reanalysis and ECMWF IFS forecast runs into **trustworthy district- and state-level weather data** for four Indian states, all 50 districts and any point. It ships as one full-stack app: a FastAPI JSON API, a React/Vite dashboard and a reproducible bronze → silver → gold pipeline on SQLite.

Every value carries its source, version and quality flag. Reruns are safe. Late forecast runs and reanalysis corrections follow explicit rules. A rule-based Q&A agent answers from gold data only and always states its rows and caveats.

**Scope of the bundled sample**

| Item | Value |
|---|---|
| Regions | 54 = 4 states (Goa, Maharashtra, Sikkim, Tripura) + 50 districts (GA 2, MH 36, SK 4, TR 8) |
| Period | 7 full IST days, 7–13 Dec 2026 |
| Weather variables | 7 variables, 11 daily metrics |
| Actual rows | 4,158 (54 regions × 11 metrics × 7 days, all `OK` with 24 valid hours) |
| Forecast rows | 29,700 (10 IFS 00Z runs × 54 regions × 11 metrics × 5 dates); edge dates are `PARTIAL_DAY` |
| Forecast skill | Temperature MAE at leads 1–3 days: 0.658 / 0.641 / 0.630 °C (all 54 regions vs ERA5) |
| Gold fingerprint | `0d7503d366397d01` |

The sample is bundled, so everything runs offline. Nothing in the app is a static mock.

## 1. Run SkyGrid locally

Requirements: Python 3.11+ and pip. Node 18+ is needed only to rebuild the React dashboard.

### Start the app (from the repository root)

```bash
python -m venv .venv

# Windows (Git Bash)
source .venv/Scripts/activate
# Windows (PowerShell)
# .venv\Scripts\Activate.ps1
# macOS / Linux
# source .venv/bin/activate

pip install -r requirements.txt
python -m app
```

Open these in a browser:

- Dashboard: <http://127.0.0.1:8000/> (Overview also works at `#/weather/overview`)
- API docs (Swagger): <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/api/health>

**First start:** the app builds `skygrid/warehouse/weather.db` from the bundled samples. This takes about 2–4 minutes and needs about 1.7 GB of disk. Later starts reuse the built warehouse. The warehouse is git-ignored. To start clean, delete `skygrid/warehouse` and run `python -m app` again.

### Rebuild the dashboard (optional)

```bash
cd frontend
npm ci
npm run build
cd ..
```

This writes `app/web`. The FastAPI app serves that folder. No Node is needed to run the app.

### Run checks

```bash
# From the repository root
pytest app/tests -q                       # 11 API tests, about 6 seconds

# SkyGrid pipeline tests (8 tests, about 7–8 minutes because they rebuild the grid)
cd skygrid
export PYTHONPATH=src                     # PowerShell: $env:PYTHONPATH="src"
pytest -q
```

### Use the SkyGrid command line (optional)

```bash
cd skygrid
export PYTHONPATH=src                     # PowerShell: $env:PYTHONPATH="src"

python -m wx run                          # load data/samples into warehouse/weather.db
python -m wx demo                         # 5-step reliability scenario in warehouse/demo
python -m wx report                       # writes docs/example_results.md
python -m wx ask "How accurate is the 2-day temperature forecast?"
python -m wx ask "Point query at 15.4909, 73.8278 on 10 Dec 2026 06:00 UTC"
python -m wx point 15.4909 73.8278 temperature_2m 2026-12-10T06:00
python -m wx export                       # Parquet through DuckDB
python -m wx acquire --era5 2026-12-07 2026-12-13 --runs 2026-12-04T00:00 2026-12-13T00:00
```

`acquire` needs internet access. `demo` uses an isolated `warehouse/demo/` and never touches the main warehouse.

## 2. What SkyGrid does

- **Acquire / parse:** hourly ERA5 reanalysis and one file per ECMWF IFS 0.25° run from Open-Meteo; district and state polygons from geoBoundaries; optional NOAA GFS 0.25° GRIB2 comparison sample.
- **Grid → region:** area weights (cell ∩ polygon × cos(lat)) on 566 0.25° grid nodes, with coverage and valid-weight checks. Hourly values are aggregated to IST civil days (11 daily metrics from 7 variables).
- **Exact IST window:** the ERA5 acquisition requests UTC dates around the period and trims to **6 Dec 2026 19:00 – 13 Dec 2026 18:00 UTC**. This is exactly seven IST days (168 hours). No 14 Dec data is stored.
- **Bronze → silver → gold on SQLite:** raw payloads are kept byte-for-byte (SHA-256 keyed); silver keeps grid nodes (for point queries) and region-hourly series; gold holds actual and forecast daily rows with version, flags, known time and provenance.
- **Reliability:** idempotent reruns with a fingerprint; every forecast vintage kept; the latest *issued* run (not latest *arrived*) is the default forecast; as-of replay; late runs flagged and logged; corrupt or unit-changed files quarantined; bad values counted.
- **Point queries:** bilinear interpolation of the four surrounding 0.25° grid nodes. Returns value, region, nodes, weights and provenance. Points outside the grid raise an error.
- **Analyses:** district temperatures, diurnal cycle, wind, rain, solar radiation, forecast skill and a GFS comparison.
- **Rule-based Q&A:** answers from gold only, lists the rows used and their flags, adds a standing caveat, and never invents a missing value. No LLM or API key.
- **Reproducible demo:** first run, idempotent rerun, late run, preliminary → final correction, and rerun after correction, on a fresh temporary warehouse.

## 3. Demo guide (about 8 minutes)

Start the app with `python -m app` and open <http://127.0.0.1:8000/>.

| # | Screen | What to do | What to point out |
|---|---|---|---|
| 1 | **Overview** | Change state tabs, variable, aggregation and forecast run. Click a district on the map. Try Data / Delta, Map / List and both heatmap tabs. | Model availability grid, multi-run hourly chart, 54-region map, deviation and disagreement heatmaps. Every value is live from the API. |
| 2 | **Explore** (`#/weather/explore`) | Pick a region and metric. Open the hourly card. Choose an as-of replay time. | Daily rows with source file, flag and version. 24 UTC hours per IST day with the winning run, lead and flag. As-of replay shows what was known then. |
| 3 | **Map & point** (`#/weather/map`) | Click a district. Run the point query for Panaji (15.4909, 73.8278) at 2026-12-10T06:00. | Choropleth of 54 regions. The point query returns 31.09 °C from four grid nodes with weights. Points outside the grid raise an error. |
| 4 | **Forecast skill** (`#/weather/skill`) | Look at bias and MAE by lead day. | Mean temperature MAE is 0.63–0.66 °C across all 54 regions (leads 1–3). Sikkim is higher (1.62–1.98 °C) because the grid is coarse over the Himalaya. |
| 5 | **Analyses** (`#/weather/analyses`) | Scroll through the six analyses. | District temperatures, diurnal cycle, wind, rain, solar (GHI), forecast error, plus the GFS comparison. |
| 6 | **Reliability lab** (`#/weather/reliability`) | Click **Run the reliability demo**. The first run takes about 4 minutes; later clicks return the cached result in seconds. | Nine runs + synthetic preliminary ERA5 test fixture + a corrupt file → rerun → late run flagged and kept → final ERA5 replaces the fixture (old fixture value still visible in as-of) → rerun. |
| 7 | **Ask the data** (`#/weather/agent`) | Ask "How accurate is the 2-day temperature forecast?" | The agent lists the rows used, their flags and a caveat. |
| 8 | **Sources** (`#/weather/sources`) | Look at the file tables and snapshot choice. | Source URLs, licences, boundary version and licence, and which files were rejected. |
| 9 | **API docs** (`/docs`) | Try one endpoint. | One OpenAPI document for SkyGrid. |

## 4. Two things to state clearly

- **Synthetic preliminary ERA5:** the preliminary snapshot in the Reliability lab is a **synthetic test fixture**, not a real preliminary ERA5 publication. It is generated by perturbing the final file (temperature +0.8 °C, rain ×1.3, wind ×1.05) to test correction handling. It exists only in the demo and is labelled there.
- **Boundary snapshot:** SkyGrid keeps the 2021 geoBoundaries ADM2 snapshot for all four states so every state uses one release. That release lists **4 Sikkim districts** (Pakyong and Soreng are not in it). The ADM2 data is ODbL 1.0 and ADM1 is CC BY 2.5 IN.

Forecast runs still have `PARTIAL_DAY` edge dates because each IFS run covers 96 UTC hours. Those forecast rows are excluded from verification. ERA5 is a reanalysis, not a station measurement; 0.25° (~25 km) is coarse for coastal and hill districts. Forecast error is IFS-vs-ERA5 agreement.

## 5. API endpoints

| Endpoint | Purpose |
|---|---|
| `GET /api/health` | `{status, weather_db}` liveness check |
| `GET /api/overview` | headline counts, window, latest run and lead-1 skill |
| `GET /api/weather/meta` | regions, states, dates, counts, fingerprint, latest run |
| `GET /api/weather/series?region=&metric=&start=&end=&as_of=` | daily actuals, forecasts and current values with as-of replay |
| `GET /api/weather/hourly?region=&variable=&date=&as_of=` | 24 UTC hours of one IST day with the winning forecast run |
| `GET /api/weather/vintages?region=&metric=&date=&as_of=` | every forecast run for one region-day |
| `GET /api/weather/verification?metric=` | bias, MAE and RMSE by lead day |
| `GET /api/weather/point?lat=&lon=&variable=&valid_ts=&kind=` | bilinear point query with nodes and weights |
| `GET /api/weather/map_values?metric=&date=&as_of=` | values for all 54 regions on one date |
| `GET /api/weather/regions.geojson` | region polygons and boundary metadata |
| `GET /api/weather/analytics` | six analyses computed live from gold |
| `GET /api/weather/quality` | data-quality results and flag counts |
| `GET /api/weather/changes?limit=` | audit log with old value, new value and reason |
| `GET /api/weather/runs` | run history and gold fingerprint |
| `GET /api/weather/sources` | source descriptions, boundary summary and bronze file list |
| `GET /api/weather/ask?q=` | agent answer `{answer, rows, flags, caveat}` |
| `POST /api/weather/demo` | five-step reliability demo (about 4 min first time, then cached) |

## 6. Repository layout

```text
.
├── README.md                this file
├── requirements.txt         SkyGrid app dependencies
├── pytest.ini               runs app/tests from the root
├── app/                     FastAPI backend + built React dashboard (served at :8000)
│   ├── main.py              routes, error handlers, static mount
│   ├── weather.py           read side: meta, series, hourly, vintages, verification, point, map, analytics, quality, changes, runs, sources, ask
│   ├── demo_runner.py       isolated SkyGrid reliability demo
│   ├── tests/test_api.py    API tests
│   └── web/                 built frontend (generated by `npm run build`)
├── frontend/                React + Vite source
│   └── src/pages/           Weather (Overview dashboard + 7 tabs)
└── skygrid/                 SkyGrid pipeline, samples, CLI, tests and docs
    ├── README.md            scope, data, verification, how to run
    ├── GUIDE.md             file-by-file map
    ├── src/wx/              acquire, pipeline, geo, query, analysis, agent, api, cli
    ├── data/                bundled samples, manifest, boundaries
    ├── tests/               8 pipeline tests
    ├── docs/                example results and demo output
    └── warehouse/           generated, git-ignored (weather.db, bronze_files/, demo/)
```

`skygrid/GUIDE.md` explains every file in the pipeline folder. `skygrid/README.md` has detailed methods, tables and data notes.

## 7. Data sources and attribution

- ERA5 and ECMWF IFS 0.25° hourly values through Open-Meteo (<https://open-meteo.com>, archive and single-runs APIs).
- NOAA GFS 0.25° GRIB2 from <https://noaa-gfs-bdp-pds.s3.amazonaws.com> for comparison only.
- Boundaries from geoBoundaries (<https://www.geoboundaries.org>) gbOpen: ADM1 CC BY 2.5 IN (DataMeet), ADM2 ODbL 1.0 (Pathways Data Pvt. Ltd. / lgdirectory.gov.in).

## 8. Troubleshooting

| Symptom | Fix |
|---|---|
| Port 8000 in use | `uvicorn app.main:app --port 8001` from the repository root, or stop the other process |
| `ModuleNotFoundError: app` | Run `python -m app` from the repository root |
| `ModuleNotFoundError: wx` in the CLI | Set `PYTHONPATH=src` inside `skygrid/` (PowerShell: `$env:PYTHONPATH="src"`) |
| Frontend looks old after an edit | `cd frontend && npm run build`, then hard-refresh the browser |
| Reliability lab takes minutes | First run rebuilds a temporary warehouse (about 4 minutes); later runs are cached until the server restarts |
| Warehouse looks wrong after experiments | Delete `skygrid/warehouse` and restart `python -m app` |
| `/docs` or a JSON path shows the dashboard | Hash routes start with `#/`; `/docs` and `/api/*` do not. Reload without a stale cache |
| SkyGrid tests are slow | They rebuild the full grid several times (about 7–8 minutes) |
