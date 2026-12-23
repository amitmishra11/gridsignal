# India data-product assignments

Two solutions to the "reliable data product" assignment, each self-contained (own README, code, sample data, tests):

| Folder | Problem | Highlights |
|---|---|---|
| [`assignment-1-power-data`](assignment-1-power-data/README.md) | Reliable **state-level power data** (Maharashtra, Goa, Tripura) from Grid-India Daily PSP reports | XLS/PDF source priority, late files, corrections, quarantine, audit log, Q&A agent with caveats |
| [`assignment-2-weather-data`](assignment-2-weather-data/README.md) | Reliable **weather data for Indian states/districts** (Goa, Tripura) from ERA5 + ECMWF IFS runs | Grid→district area weighting, point queries, forecast-vs-actual, as-of view, preliminary→final corrections, late forecast runs |

Both use a bronze → silver → gold layout on SQLite, are idempotent, and run offline from bundled samples (`python -m psp demo` / `python -m wx demo`).
