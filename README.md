# GridSignal – reliable power and weather data you can trace

GridSignal turns two public data streams into versioned, quality-flagged data products behind **one full-stack app** (FastAPI + React/Vite):

| Product | Folder | Guide | Data | Highlights |
|---|---|---|---|---|
| **GridPulse** (Assignment 1 – power) | [`gridpulse`](gridpulse/README.md) | [`gridpulse/GUIDE.md`](gridpulse/GUIDE.md) | State power for 5 states (Gujarat, Maharashtra, Karnataka, Goa, Tripura), 17–23 Nov 2025, from Grid-India Daily PSP reports (XLS + PDF) | XLS/PDF source priority, late files, corrections, quarantine, audit log, derived demand |
| **SkyGrid** (Assignment 2 – weather) | [`skygrid`](skygrid/README.md) | [`skygrid/GUIDE.md`](skygrid/GUIDE.md) | Weather for 4 states, all 50 districts and any point, 7–13 Dec 2026, from ERA5 reanalysis and ten ECMWF IFS runs | Grid → district area weights, point queries, hourly API, forecast vintages, as-of replay, preliminary → final corrections, late runs |

Both products use the same pattern: **bronze → silver → gold on SQLite**, idempotent reruns with a gold fingerprint, quality flags on every row, an audit log with old and new values, and a rule-based Q&A agent that keeps no hidden state. Everything runs offline from the bundled samples. Parquet export goes through DuckDB.

- Product READMEs: scope, sources, verified facts, reliability rules, limitations.
- Product guides: **file-by-file map** of each product folder and the role of every file: [`gridpulse/GUIDE.md`](gridpulse/GUIDE.md), [`skygrid/GUIDE.md`](skygrid/GUIDE.md).
- Presentation package: slides, narrated videos and screenshots in [`presentation/`](presentation/README.md).

---

## 1. Quick start

```bash
pip install -r requirements.txt       # Python 3.11+
python -m app                         # builds missing warehouses, serves http://127.0.0.1:8000
```

- Dashboard: <http://127.0.0.1:8000> – the React build in `app/web` is served by FastAPI.
- API docs (Swagger): <http://127.0.0.1:8000/docs>. Raw schema: `/openapi.json`.
- Node 18+ is needed only to rebuild the frontend: `cd frontend && npm install && npm run build` (writes `app/web`).

**First start.** The app builds any missing warehouse from the bundled samples.

| Warehouse | Where | First build time | Size |
|---|---|---|---|
| GridPulse | `gridpulse/warehouse/power.db` | about 5 seconds | about 41 MB (incl. bronze copies) |
| SkyGrid | `skygrid/warehouse/weather.db` | about 2–4 minutes (4.4 M grid rows + area weights) | about 1.8 GB |

Both folders are git-ignored and rebuilt on demand. To start clean, delete the `warehouse/` folder and run again.

## 2. Demo guide for interviewers (about 10 minutes)

Start the app (`python -m app`), open <http://127.0.0.1:8000>, and follow this path. Every screen is live from the API; nothing is a static mock.

| # | Screen | What to do | What to point out |
|---|---|---|---|
| 1 | **Overview** (`#/overview`) | Look at the two product cards | 35 power state-days, 54 weather regions, 10 forecast runs, tested counts, links to each product |
| 2 | **GridPulse → Daily data** (`#/power/daily`) | Pick Maharashtra, click a day, open **lineage** | One gold row per state-day. The lineage modal lists every candidate XLS/PDF row, the priority rule and why the winner won |
| 3 | **GridPulse → Analytics** | Scroll through the four analyses | Shares, weekday vs weekend, variability, provenance mix. Every chart has a table and a footnote with the rule used |
| 4 | **GridPulse → Ask the data** | Ask "Which state had the highest energy met in the week?" and "Which days had a shortfall?" | Deterministic agent: lists the rows used, their flags, and a standing caveat. It says 0.0 MU because every source row says 0.0 MU |
| 5 | **GridPulse → Reliability lab** | Click **Run the reliability demo** (about 15 s) | Five steps on a fresh temporary warehouse: first run, rerun (same fingerprint), late files, synthetic correction with old/new values, rerun. The main warehouse is untouched |
| 6 | **SkyGrid → Explore** (`#/weather/explore`) | Pick a region and metric; open the **hourly** card; choose an **as-of replay** time | Daily rows with source file, flag and version; 24 UTC hours per IST day with the winning run, lead and flag; as-of replay shows what was known at that time |
| 7 | **SkyGrid → Map & point** | Click a district; run the point query for Panaji (15.4909, 73.8278) at 2026-12-10T06:00 | Choropleth of 54 regions (4 states + 50 districts). Point query returns 31.09 °C from four grid nodes with weights. Points outside the grid raise an error, not an extrapolation |
| 8 | **SkyGrid → Forecast skill** | Look at bias and MAE by lead day | Mean temperature MAE 0.64–0.66 °C across all 54 regions (leads 1–3). Sikkim is higher (1.64–1.97 °C) because the grid is coarse over the Himalaya |
| 9 | **SkyGrid → Analyses** | Scroll through the six analyses | District temperatures, diurnal cycle, wind, rain, solar (GHI), forecast error, plus the GFS comparison |
| 10 | **SkyGrid → Reliability lab** | Click **Run the reliability demo** (the first run takes about 2–3 minutes; later clicks return the cached result in seconds) | Nine runs + preliminary ERA5 + a corrupt file → rerun → late run flagged and kept → final ERA5 replaces preliminary (old value still visible in as-of) → rerun |
| 11 | **SkyGrid → Ask the data** | Ask "How accurate is the 2-day temperature forecast?" | Same agent rules: rows, flags, caveat |
| 12 | **Sources** (both products) | Look at the file tables | Real source URLs, publish dates, boundary version and licence, and which sources were rejected |
| 13 | **API docs** (`/docs`) | Try one endpoint | One OpenAPI document for both products |

Optional CLI demo (from the repository root):

```bash
cd gridpulse && PYTHONPATH=src python -m psp demo       # about 20 s, output also in gridpulse/docs/demo_output.txt
cd gridpulse && PYTHONPATH=src python -m psp report
cd skygrid   && PYTHONPATH=src python -m wx demo        # about 3 min, output also in skygrid/docs/demo_output.txt
cd skygrid   && PYTHONPATH=src python -m wx ask "How accurate is the 2-day temperature forecast?"
```

The narrated videos in [`presentation/`](presentation/README.md) follow the same order and can be used as a back-up if a laptop or the network misbehaves.

## 3. Repository layout

```text
bharat-signal/
├── README.md                 this file: overview, run, demo script, API, design
├── requirements.txt          Python packages for the app, tests and exports
├── pytest.ini                makes `pytest app/tests` work from the root
├── app/                      unified FastAPI backend + built React dashboard (served at :8000)
│   ├── main.py               all routes, error handlers, static mount
│   ├── power.py              read side for GridPulse: meta, daily, summary, analytics, lineage, quality, changes, runs, sources, ask
│   ├── weather.py            read side for SkyGrid: meta, series (as-of), hourly, vintages, verification, point, map_values, analytics, quality, changes, runs, sources, ask
│   ├── demo_runner.py        both Reliability lab demos on isolated temporary warehouses
│   ├── web/                  production build of the React app (index.html + hashed assets)
│   └── tests/test_api.py     14 API tests against a TestClient
├── frontend/                 React + Vite source; `npm run build` writes app/web
│   ├── src/App.jsx           hash router: #/overview, #/power/<tab>, #/weather/<tab>; theme switch
│   ├── src/api.js            fetch wrapper, small cache, error text
│   ├── src/charts.jsx        SVG/canvas chart components (no chart library)
│   ├── src/components.jsx    shared UI: header, tabs, table, callout, skeleton, step cards
│   ├── src/format.js, hooks.js, main.jsx, styles.css
│   └── src/pages/            Overview, Power (5 tabs), Weather (7 tabs); see section 4
├── gridpulse/                Assignment 1 product: pipeline, samples, CLI, tests, docs
│   ├── README.md, GUIDE.md, pytest.ini, requirements.txt
│   ├── src/psp/              config, parsers, pipeline, acquire, analysis, agent, demo, export, cli, api
│   ├── data/samples/         14 real Grid-India files + manifest.csv
│   ├── data/corrections/     synthetic 18-Nov correction used only by the demo
│   ├── docs/                 example_results.md, demo_output.txt
│   ├── tests/test_pipeline.py 7 tests
│   ├── web/index.html        legacy static dashboard
│   └── warehouse/            generated, git-ignored (power.db, bronze_files/, demo/)
├── skygrid/                  Assignment 2 product: pipeline, samples, CLI, tests, docs
│   ├── README.md, GUIDE.md, pytest.ini, requirements.txt, requirements-gfs.txt
│   ├── src/wx/               config, geo, acquire, pipeline, query, analysis, agent, demo, export, gfs, gfs_cli, cli, api
│   ├── data/samples/raw/     11 gzip-JSON files (1 ERA5 + 10 IFS runs)
│   ├── data/samples/manifest.jsonl, data/samples/gfs/gfs_cropped.json
│   ├── data/boundaries/regions.geojson   54 region polygons + metadata block
│   ├── docs/                 example_results.md, demo_output.txt
│   ├── tests/test_pipeline.py 8 tests
│   ├── web/index.html        legacy static dashboard
│   └── warehouse/            generated, git-ignored (weather.db, bronze_files/, demo/)
└── presentation/             slides (3 .pptx), narrated videos (3 .mp4), screenshots, README with chapters
```

The two product guides explain **every file inside `gridpulse/` and `skygrid/`**: what it does, which function to start with, and how the file takes part in one run.

## 4. How the app is put together

```text
Browser (React build in app/web)
   │  fetch /api/power/*  or  /api/weather/*
   ▼
app/main.py            FastAPI routes + Swagger (/docs); validates parameters, maps errors to 400/404/409
   │
   ├─ app/power.py     reads gridpulse/warehouse/power.db via gridpulse/src/psp (psp.agent for /ask)
   └─ app/weather.py   reads skygrid/warehouse/weather.db via skygrid/src/wx (wx.query, wx.agent)
   │
   ├─ app/demo_runner.py   POST /api/power/demo, /api/weather/demo: fresh temp warehouse, main DB untouched,
   │                       result cached in memory per server process
   ▼
SQLite warehouses (rebuilt from bundled samples on first start)
```

Frontend tabs:

| Product | Route | Tabs |
|---|---|---|
| Overview | `#/overview` | headline counts, product links, run instructions |
| GridPulse | `#/power/<tab>` | Daily data · Analytics · Reliability lab · Ask the data · Sources |
| SkyGrid | `#/weather/<tab>` | Explore · Map & point · Forecast skill · Analyses · Reliability lab · Ask the data · Sources |

The frontend has no chart library and no CSS framework: charts and layout are local components, so `npm install` needs only React and Vite. Light and dark themes are both built in.

## 5. API

Swagger UI at `/docs` lists every parameter and response. Summary:

| Method & path | Purpose |
|---|---|
| `GET /api/health` | `{status, power_db, weather_db}` – quick liveness check |
| `GET /api/overview` | headline counts for both products |
| `GET /api/power/meta` | states, dates, file counts, fingerprint, last run |
| `GET /api/power/daily?state=` | gold state-days (35 rows, or 7 for one state) with flags and provenance |
| `GET /api/power/summary` | seven-day totals per state |
| `GET /api/power/analytics` | shares, weekday vs weekend, variability, provenance mix, unusual days |
| `GET /api/power/lineage?state=&date=` | gold row, priority rule, every candidate silver row, quarantined files, change history |
| `GET /api/power/quality` | open data-quality results (`dq_result`) + flag counts |
| `GET /api/power/changes?limit=` | audit log (old value, new value, reason) |
| `GET /api/power/runs`, `/api/power/sources` | run history, source descriptions and file list |
| `GET /api/power/ask?q=` | agent answer `{answer, rows, flags, caveat}` |
| `POST /api/power/demo` | five-step reliability demo, isolated warehouse (about 15 s, then cached) |
| `GET /api/weather/meta` | regions, dates, metrics, counts, boundary metadata, fingerprint |
| `GET /api/weather/series?region=&metric=&start=&end=&as_of=` | daily actual + latest forecast, optional as-of replay |
| `GET /api/weather/hourly?region=&variable=&date=&as_of=` | 24 UTC hours of one IST day with winning run, lead, flag |
| `GET /api/weather/vintages?region=&metric=&date=&as_of=` | all forecast runs for one region-day, best run marked |
| `GET /api/weather/verification?metric=` | bias, MAE, RMSE by lead day and by region |
| `GET /api/weather/point?lat=&lon=&variable=&valid_ts=&kind=&issue_ts=` | bilinear point value from 4 grid nodes with weights and provenance |
| `GET /api/weather/map_values?metric=&date=&as_of=` | values for all 54 regions for the choropleth |
| `GET /api/weather/analytics` | the six analyses + GHI + GFS comparison |
| `GET /api/weather/quality`, `/changes`, `/runs`, `/sources` | DQ results, audit log, 10 runs, sources and boundary licence metadata |
| `GET /api/weather/regions.geojson` | 54 polygons + `metadata` (source, IDs, year, licence) |
| `GET /api/weather/ask?q=` | agent answer for weather questions |
| `POST /api/weather/demo` | five-step reliability demo, isolated warehouse (about 2–3 min first time, then cached) |

Errors use standard HTTP codes: `400` bad parameter, `404` unknown region/point outside the grid, `409` a demo is already running.

## 6. Data scope and verified facts

### GridPulse (power)

- **Scope:** 5 states × 7 days (2025-11-17 … 2025-11-23) = **35 state-days**; **14 real Grid-India files** (7 XLS + 7 PDF, 13.3 MB) in `gridpulse/data/samples/raw`.
- **Layers:** 14 bronze files, 546 bronze records, 70 silver rows, 35 gold rows.
- **Flags:** 24 `OK`, 10 `LATE_ARRIVAL` (21 and 23 Nov were published on 2025-12-29), 1 `WARN_LOAD_FACTOR_IMPLAUSIBLE` (Tripura, 19 Nov – kept and flagged).
- **Shortage is 0.0:** every source row (XLS and PDF) gives energy shortage 0.0 MU and shortage at maximum demand 0.0 MW. Gold equals the XLS rows. `energy_required_mu` therefore equals `energy_met_mu` and is a **lower bound** on demand; the UI, agent and docs say so.
- The 18-Nov correction used in the demo is synthetic and labelled.

### SkyGrid (weather)

- **Scope:** **54 regions** = 4 states (GA, MH, SK, TR) + **all 50 districts** (GA 2, MH 36, SK 4, TR 8); 566 grid nodes; coverage 1.0 per state.
- **Window:** declared 2026-12-07 … 2026-12-13 IST. Hourly data are stored in UTC, so the stored IST days are 7–14 Dec; edge days are `PARTIAL_DAY` (7 Dec: 19 h, 14 Dec: 5 h).
- **Actuals:** 4,752 gold rows = 54 × 11 metrics × 8 days (3,564 `OK`, 1,188 `PARTIAL_DAY`).
- **Forecasts:** **ten** IFS 00Z runs (4–13 Dec; the first starts three days before the period) → 29,700 gold rows = 10 × 54 × 11 × 5 IST dates (17,796 `OK`, 11,904 `PARTIAL_DAY`).
- **Silver:** 4,457,648 grid rows; 425,202 region-hourly rows (1,182 expected hours dropped because the IFS source had null precipitation/radiation hours; hours with < 90 % valid weight are dropped, not extrapolated).
- **Analyses and verification** use the six full IST days (8–13 Dec).
- **Skill:** mean temperature MAE across all 54 regions is 0.64–0.66 °C (leads 1–3); GA 0.37–0.43, MH 0.23–0.30, TR 0.35–0.39, SK 1.64–1.97 °C.
- **Other results:** mean daily GHI 5.53 (GA), 4.94 (MH), 4.00 (TR), 2.70 (SK) kWh/m²/day; rain SK 56.6 mm, TR 2.5 mm; Panaji point query 31.09 °C.
- **Boundaries:** geoBoundaries gbOpen ADM1 (IND-ADM1-93758946, 2011, CC BY 2.5 IN) and ADM2 (IND-ADM2-76128533, 2021, ODbL 1.0); version, date, source and licence are in the `metadata` block of `skygrid/data/boundaries/regions.geojson`.
- **Honest labels:** the preliminary ERA5 snapshot in the demo is synthetic; sample `known_ts` values are nominal (forecast runs issue + 7 h; final ERA5 2026-12-19) because samples were back-filled; the true fetch time is in `fetch_ts`. Sikkim has 4 districts in the ADM2 release (Pakyong and Soreng are not in it).

## 7. Reliability model (short form)

| Concern | GridPulse | SkyGrid |
|---|---|---|
| Re-run / duplicate | files keyed by SHA-256 → skipped; gold upserted by key; fingerprint stored per run | same |
| Late arrival | `LATE_ARRIVAL` flag + change-log entry; late file fills or updates the row | late run stored, flagged `LATE_ARRIVAL`; it never displaces a newer run as "latest forecast" |
| Source upgrade / correction | PDF → XLS upgrade (`SOURCE_UPGRADE`), revised values (`REVISED`), version + 1, old value kept | final ERA5 replaces preliminary (`PRELIMINARY` → `REVISED`), version + 1, value change logged as `CORRECTION` |
| Bad file | own transaction, `FAILED` + reason, quarantined, retried later, never blocks other files | same, plus checks on node count, returned grid node, units and array lengths |
| As-of replay | change log keeps history | every row has `known_ts`; the same rules are re-evaluated ignoring rows known later |
| Missing data | `MISSING` row in gold, listed in `dq_result` | hour dropped if < 90 % valid weight; day < 24 h flagged `PARTIAL_DAY` and excluded from verification |

Full rule tables are in [`gridpulse/README.md`](gridpulse/README.md) section 4 and [`skygrid/README.md`](skygrid/README.md) section 5.

## 8. Tests and checks

```bash
pytest app/tests -q                   # 14 API tests for the unified app (run from repo root; pytest.ini sets pythonpath)
(cd gridpulse && pytest -q)           # 7 GridPulse pipeline tests
(cd skygrid && pytest -q)             # 8 SkyGrid pipeline tests (about 6–7 minutes: full grid rebuilds)
```

- API tests cover the index and asset MIME types, overview counts, power meta/daily/lineage/summary/changes/runs/sources/ask, weather meta/series/as-of/vintages/hourly/verification/point/map/geojson/analytics/quality/changes/runs/sources/ask.
- GridPulse tests cover XLS vs PDF agreement, previous-day semantics, full load + idempotent rerun, PDF fallback then XLS upgrade, corrupt-file quarantine, correction with audit log, agent caveats.
- SkyGrid tests cover weights/coverage, rerun idempotency, corrupt file and unit-change quarantine, final-replaces-preliminary with as-of, late run vs newer run, bilinear point query and out-of-grid error, GFS wind + sample, hourly winners and as-of replay.

Product CLIs (run from each product folder with `PYTHONPATH=src`):

```bash
cd gridpulse && PYTHONPATH=src python -m psp demo   # also: run, report, ask, acquire, export
cd skygrid   && PYTHONPATH=src python -m wx demo    # also: run, report, ask, point, acquire, export
```

## 9. Presentation package

- **Slides — GridPulse (Assignment 1):** [`presentation/GridPulse_Demo.pptx`](presentation/GridPulse_Demo.pptx) – 12 slides with speaker notes.
- **Slides — SkyGrid (Assignment 2):** [`presentation/SkyGrid_Demo.pptx`](presentation/SkyGrid_Demo.pptx) – 13 slides with speaker notes.
- **Slides — combined:** [`presentation/GridSignal_Demo.pptx`](presentation/GridSignal_Demo.pptx) – 15 slides.
- **Videos:** `GridPulse_Demo.mp4` (1 min 25 s), `SkyGrid_Demo.mp4` (1 min 54 s), `GridSignal_Demo.mp4` (2 min 10 s); 1080p, voice + on-screen captions.
- **Screenshots:** 8 captures of the running app in [`presentation/screenshots/`](presentation/screenshots/).
- Chapters, narration script and data notes: [`presentation/README.md`](presentation/README.md).

## 10. Rebuild the frontend

```bash
cd frontend
npm install
npm run build          # writes ../app/web (hashed JS/CSS), served by FastAPI
# development with hot reload: python -m app in one terminal, npm run dev in another (port 5173, proxies /api)
```

## 11. Design decisions and trade-offs

- **One app, two products.** GridPulse and SkyGrid keep separate pipelines, warehouses, tests and READMEs. The app layer only reads the gold tables through each product's own code, so each product can be shown alone.
- **SQLite.** Zero setup, a single file per product, easy to rebuild and copy. The layered schema (bronze/silver/gold + change log + DQ + runs) maps directly to Postgres or Delta; `export` writes Parquet through DuckDB.
- **Rule-based agent, no LLM.** Answers are deterministic, testable and list the rows, flags and caveats. The same `respond()` function could sit behind an LLM tool call later.
- **Small, honest samples.** GridPulse: five states, one week, official files. SkyGrid: four states including a small state and a hill state, so scale and quality problems show up. Synthetic demo items are labelled in data, UI and docs.
- **Frontend without heavy libraries.** Only React and Vite; charts are local SVG/canvas components so the build is small and works offline.

## 12. Limits and things not done

- **GridPulse:** "Energy required" is derived and a lower bound; true unrestricted demand is not published. Shortage is zero in every source row, so shortage cannot rank states. PDF parsing is tied to the current NLDC layout (validated, but a template change needs a parser update). Not done: hourly state data, generation mix, scheduler config, alerting.
- **SkyGrid:** ERA5 is a reanalysis, not a station measurement; 0.25° (~25 km) is coarse for coastal and hill districts. Forecast error is IFS-vs-ERA5 agreement. Districts smaller than a few grid cells share values. The ADM2 snapshot lists 4 Sikkim districts. Not done: station validation, population weighting, multi-provider blend, 6-hourly cycles, scheduler config.
- **App:** single user, local only. No login, no database server, no deployment scripts.

## 13. Data sources and attribution

- **GridPulse:** Grid-India (NLDC) Daily Power Supply Position reports, <https://grid-india.in> (XLS primary, PDF fallback). Downloaded through Grid-India's public file API; sample URL and publish time per file are in `gridpulse/data/samples/manifest.csv`.
- **SkyGrid:** ERA5 and ECMWF IFS 0.25° hourly values through Open-Meteo (<https://open-meteo.com>, archive and single-runs APIs). NOAA GFS 0.25° GRIB2 from <https://noaa-gfs-bdp-pds.s3.amazonaws.com> for comparison only. Boundaries from geoBoundaries (<https://www.geoboundaries.org>) gbOpen: ADM1 CC BY 2.5 IN (DataMeet), ADM2 ODbL 1.0 (Pathways Data Pvt. Ltd. / lgdirectory.gov.in).

## 14. Troubleshooting

| Symptom | Fix |
|---|---|
| Port 8000 in use | `uvicorn app.main:app --port 8001` from the repo root, or stop the other process |
| `ModuleNotFoundError: app` | Run `python -m app` from the repository root (`bharat-signal`) |
| `ModuleNotFoundError: psp` / `wx` in a product CLI | Set `PYTHONPATH=src` inside that product folder (PowerShell: `$env:PYTHONPATH="src"`) |
| Frontend looks old after an edit | `cd frontend && npm run build`; then hard-refresh the browser |
| Weather Reliability lab takes minutes | First run rebuilds a temporary warehouse (about 2–3 min); later runs are cached until the server restarts |
| Warehouse looks wrong after experiments | Delete `gridpulse/warehouse` and/or `skygrid/warehouse` and restart `python -m app` |
| `/docs` or a JSON path shows the dashboard | Hash routes start with `#/`; `/docs` and `/api/*` do not. Reload without a stale cache |
| SkyGrid tests are slow | They rebuild the full grid several times (about 6–7 minutes). Run them in the background or one test at a time |
