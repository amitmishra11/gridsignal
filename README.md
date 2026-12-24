# GridSignal – reliable power and weather data you can trace

GridSignal turns two public data streams into versioned, quality-flagged data products behind **one full-stack app** (FastAPI + React/Vite):

| Product | Folder | Data | Highlights |
|---|---|---|---|
| **GridPulse** | [`gridpulse`](gridpulse/README.md) | State power for 5 states (Gujarat, Maharashtra, Karnataka, Goa, Tripura), 17–23 Nov 2025, from Grid-India Daily PSP reports (XLS + PDF) | XLS/PDF source priority, late files, corrections, quarantine, audit log, derived demand |
| **SkyGrid** | [`skygrid`](skygrid/README.md) | Weather for 4 states, 21 districts and any point, 7–13 Dec 2026, from ERA5 reanalysis and nine ECMWF IFS runs | Grid → district area weights, point queries, forecast vintages, as-of replay, preliminary → final corrections, late runs |

Both use bronze → silver → gold on SQLite (Parquet export through DuckDB), are idempotent, and run offline from bundled samples.

## Quick start

```bash
pip install -r requirements.txt       # Python 3.11+
python -m app                         # builds missing warehouses, serves http://127.0.0.1:8000
```

- Dashboard: <http://127.0.0.1:8000> – the React build in `app/web` is served by FastAPI
- API docs (Swagger): <http://127.0.0.1:8000/docs>
- Node 18+ is needed only to rebuild the frontend: `cd frontend && npm install && npm run build` (writes `app/web`)

## What the app gives you

- **Overview** – headline counts and links to both products.
- **GridPulse** – Daily data (per-state and per-day charts, provenance table, lineage modal), Analytics (the four analyses), Reliability lab, Ask the data, Sources.
- **SkyGrid** – Explore (observed vs latest forecast, as-of replay, forecast vintages, daily rows with provenance), Map & point (choropleth plus bilinear point query), Forecast skill (bias and MAE by lead), Analyses (the six analyses), Reliability lab, Ask the data, Sources.
- **Reliability lab** – one button per product runs a five-stage scenario (first run, idempotent rerun, late arrival, correction, rerun) on a fresh temporary warehouse. The main warehouse is not touched.
- **Ask the data** – deterministic rule-based agent (no LLM, no API key). Every answer lists the rows used and their quality flags, and adds a standing caveat.
- Light/dark theme, responsive layout, hash routes (`#/overview`, `#/power/<tab>`, `#/weather/<tab>`).

## API

| Prefix | Endpoints |
|---|---|
| `/api` | `GET /overview` |
| `/api/power` | `GET meta`, `daily`, `summary`, `analytics`, `lineage?state=&date=`, `quality`, `changes`, `runs`, `sources`, `ask?q=`; `POST demo` |
| `/api/weather` | `GET meta`, `series?region=&metric=&start=&end=&as_of=`, `vintages?region=&metric=&date=&as_of=`, `verification?metric=`, `point?lat=&lon=&variable=&valid_ts=&kind=&issue_ts=`, `map_values?metric=&date=&as_of=`, `analytics`, `quality`, `changes`, `runs`, `sources`, `regions.geojson`, `ask?q=`; `POST demo` |

## Scope of the bundled samples

- **GridPulse:** 5 states × 7 days = **35 state-days**, 14 real Grid-India files (7 XLS + 7 PDF). The 18-Nov correction used in the demo is synthetic and labelled as such. CEA and SLDC sources are not included.
- **SkyGrid:** **25 regions** (4 states + 21 districts), declared window 2026-12-07 … 2026-12-13 IST, stored days 2026-12-07 … 2026-12-14 (edge days are `PARTIAL_DAY`), **11 daily metrics** from 7 variables, **9 forecast runs**; 2,200 actual gold rows and 12,375 forecast rows from 10 bronze files. Boundaries: geoBoundaries gbOpen (CC BY 4.0). The preliminary ERA5 snapshot in the demo is synthetic.
- Sample `known_ts` values are nominal (forecast runs: issue + 7 h; final ERA5: 2026-12-19) because all weather samples were back-filled on 2026-12-23. The real fetch time is kept in `fetch_ts`.
- Sikkim is hilly and the 0.25° grid (~25 km) is coarse there; treat its values and errors with caution.

## Reliability in one line

Files are keyed by SHA-256 and skipped when already loaded; gold is rebuilt deterministically and fingerprinted per run; missing data appears as `MISSING` instead of vanishing; late arrivals, source upgrades and corrections are flagged and logged with old and new values; as-of replay re-evaluates the rules using only data known at that time.

## Tests

```bash
pytest app/tests -q                   # API tests for the unified app
(cd gridpulse && pytest -q)           # 7 GridPulse pipeline tests
(cd skygrid && pytest -q)             # 7 SkyGrid pipeline tests
```

Product CLIs (run from each product folder with `PYTHONPATH=src`):

```bash
cd gridpulse && PYTHONPATH=src python -m psp demo   # also: run, report, ask, acquire, export
cd skygrid   && PYTHONPATH=src python -m wx demo    # also: run, report, ask, point, acquire, export
```
