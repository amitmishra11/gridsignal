# Bharat Signal - reliable data products for India

Two data products, each self-contained (own README, code, sample data, tests):

| Folder | Problem | Highlights |
|---|---|---|
| [`gridpulse`](gridpulse/README.md) | Reliable **state-level power data** (Gujarat, Maharashtra, Karnataka, Goa, Tripura) from Grid-India Daily PSP reports | XLS/PDF source priority, late files, corrections, quarantine, audit log, Q&A agent with caveats |
| [`mausam-grid`](mausam-grid/README.md) | Reliable **weather data for Indian states/districts** (Maharashtra Konkan coast, Goa, Sikkim, Tripura) from ERA5 + ECMWF IFS runs | Grid→district area weighting, point queries, forecast-vs-actual, as-of view, preliminary→final corrections, late forecast runs |

Both use a bronze → silver → gold layout on SQLite, are idempotent, and run offline from bundled samples (`python -m psp demo` / `python -m wx demo`).


## Alignment with the planning notes

How the projects follow `detailed_plan_both_assignments.md`:

- **States:** GridPulse covers Gujarat, Maharashtra, Karnataka (the plan's states) plus Goa and Tripura. Mausam Grid covers Goa, Sikkim, Tripura and Maharashtra's Konkan / Mumbai coast. The whole state of Maharashtra would need about 800 grid nodes per run, which is too heavy for the free Open-Meteo API, so the plan's "Maharashtra (Mumbai coast)" is implemented as the seven coastal districts. States are config-driven.
- **GridPulse canonical table:** the `daily_state_power` view exposes the plan's columns (`energy_required_mu`, `energy_supplied_mu`, `shortfall_mu`, `shortfall_pct`, `source_id`, `source_file_id`, `source_version`, `quality_status`).
- **Mausam Grid variables:** temperature, dewpoint, 10 m and 100 m wind, precipitation, cloud cover and shortwave radiation (GHI). Daily GHI energy is derived from the hourly means.
- **Analyses:** GridPulse has the daily comparison, average shortfall, 7-day shortfall % and unusual-day analyses. Mausam Grid's report has the six analyses in the plan (district temperature, hourly state trend, forecast-vs-reanalysis error, wind comparison, precipitation distribution, GHI).
- **Storage:** SQLite is the working store. `python -m psp export` and `python -m wx export` write Parquet files through DuckDB.
- **Reliability demos:** reruns, corrections and late arrivals are demonstrated in both demos and covered by tests.

Known gaps against the plan:

- **GridPulse sources:** the two source types are the Grid-India PSP XLS and PDF. CEA and SLDC sources are not included.
- **Mausam Grid sources:** ERA5 and ECMWF IFS are read through Open-Meteo rather than raw CDS files. NOAA GFS is read as real GRIB2 (cfgrib/xarray, `wx/gfs.py`) as a second forecast provider, but only as a standalone comparison with a bundled cropped sample, not as a full pipeline product.
- **Sikkim:** the 0.25° grid is coarse over the Himalaya, so values there (large forecast bias, wet hours) should be treated with caution.