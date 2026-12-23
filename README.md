# Bharat Signal - reliable data products for India

Two data products, each self-contained (own README, code, sample data, tests):

| Folder | Problem | Highlights |
|---|---|---|
| [`gridpulse`](gridpulse/README.md) | Reliable **state-level power data** (Maharashtra, Goa, Tripura) from Grid-India Daily PSP reports | XLS/PDF source priority, late files, corrections, quarantine, audit log, Q&A agent with caveats |
| [`mausam-grid`](mausam-grid/README.md) | Reliable **weather data for Indian states/districts** (Goa, Tripura) from ERA5 + ECMWF IFS runs | Grid→district area weighting, point queries, forecast-vs-actual, as-of view, preliminary→final corrections, late forecast runs |

Both use a bronze → silver → gold layout on SQLite, are idempotent, and run offline from bundled samples (`python -m psp demo` / `python -m wx demo`).


## Alignment with the planning notes

Deliberate deviations from `detailed_plan_both_assignments.md`:

- **States:** A1 uses Maharashtra, Goa and Tripura, chosen because the Grid-India PSP report covers all three in one file. A2 uses Goa and Tripura, because a full Maharashtra grid (about 800 nodes per run) is too heavy for the free Open-Meteo API. Both are config-driven, so adding a state is a config change.
- **Sources:** A1 uses the Grid-India PSP XLS and PDF as two report types. CEA and SLDC sources are not included. A2 uses ERA5 and ECMWF IFS via Open-Meteo instead of raw CDS and GFS GRIB2, so no cfgrib stack is needed.
- **Storage:** SQLite is used instead of Parquet and DuckDB, to keep the dependencies small.
- **A2 variables:** dewpoint and 100 m wind are not ingested. Adding them touches `config.py` only.
- **Reliability demos:** reruns, corrections and late arrivals are demonstrated in both demos and covered by tests.

## Improvements from the plan

- **GridPulse:** added the plan's canonical `daily_state_power` view (`energy_required_mu`, `energy_supplied_mu`, `shortfall_mu`, `shortfall_pct`, `source_id`, `source_file_id`, `source_version`, `quality_status`) over the gold table.
- **Mausam Grid:** added `dew_point_2m` and `wind_speed_100m` to the ingested variables, with range checks and daily aggregates. The bundled samples were re-fetched to include them, and the demo output was regenerated.
