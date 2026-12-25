# GridSignal – presentation package

| File | What it is |
|---|---|
| `GridPulse_Demo.pptx` | 12-slide deck for Assignment 1 (power): problem statement and scope, dataset and target model, **end-to-end flow diagram**, **flow inside one run with the reliability walk**, **layered architecture diagram**, reliability rules, results, data check (shortage = 0), app screenshots, how to run. Speaker notes on every slide; 16:9 layout. |
| `SkyGrid_Demo.pptx` | 13-slide deck for Assignment 2 (weather): problem statement and scope, dataset and target model (54 regions = 4 states + 50 districts, 10 IFS runs), **end-to-end flow diagram**, **grid-to-region and grid-to-point flow diagrams**, **flow inside one run with the reliability walk**, **layered architecture diagram**, reliability rules, results, data checks and fixes, app screenshots, how to run. Speaker notes on every slide; 16:9 layout. |
| `GridSignal_Demo.pptx` | 15-slide combined deck: both problem statements, end-to-end flow for both products, shared architecture, scope and dataset for each product, functionality, results, data checks and fixes, how to run. Speaker notes are included; 16:9 layout. |
| `GridPulse_Demo.mp4` | 1 min 25 s narrated tour of GridPulse (1920×1080, 30 fps, H.264 + AAC): title, Daily data, Analytics and agent, Reliability lab, flow + architecture diagram, how to run. Chapters below. |
| `SkyGrid_Demo.mp4` | 1 min 54 s narrated tour of SkyGrid (1920×1080, 30 fps, H.264 + AAC): title, Explore, Map & point, Analyses, Reliability lab, flow + architecture diagram, how to run. Chapters below. |
| `GridSignal_Demo.mp4` | 2 min 10 s combined narrated tour of both products (1920×1080, 30 fps, H.264 + AAC). Chapters below. |
| `screenshots/` | 8 PNG captures (1440×900) of the running dashboard, taken on 24–25 Dec 2026 from `python -m app` at `http://127.0.0.1:8000` with the final samples (54 SkyGrid regions, 10 forecast runs). |

The diagrams in the decks are native PowerPoint shapes (rounded boxes and arrows), so they can be edited or recoloured in PowerPoint.

## Project videos (one per project)

Each project video has its own title card, its own screenshots, its own flow + architecture diagram and its own narration.

| Time | GridPulse_Demo.mp4 | SkyGrid_Demo.mp4 |
|---|---|---|
| 0:00 | Title — GridPulse (Assignment 1) | Title — SkyGrid (Assignment 2) |
| 0:14 / 0:14 | Daily data (`#/power/daily`) | Explore — daily rows and hourly card (`#/weather/explore`) |
| 0:29 / 0:31 | Analytics and the agent (`#/power/analytics`) | Map & point (`#/weather/map`) |
| 0:44 / 0:49 | Reliability lab (`#/power/reliability`) | Analyses (`#/weather/analyses`) |
| 0:59 / 1:11 | Flow + architecture diagram | Reliability lab (`#/weather/reliability`) |
| 1:14 / 1:25 | Run it locally (commands, tests, repo) | Flow + architecture diagram |
| — / 1:43 | — | Run it locally (commands, tests, repo) |

The voice is Windows text-to-speech (Zira) and the same text appears as on-screen captions, so the videos also work muted.

## Combined video chapters (GridSignal_Demo.mp4)

| Time | Scene | Screen |
|---|---|---|
| 0:00 | Title — GridSignal, two reliability-first data products | Title card |
| 0:10 | Overview — one app, two data products | `#/overview` |
| 0:22 | GridPulse: state power, day by day — with lineage | `#/power/daily` |
| 0:36 | GridPulse: analytics and a rule-based agent | `#/power/analytics` |
| 0:51 | GridPulse: late files, corrections, safe reruns | `#/power/reliability` |
| 1:07 | SkyGrid: actuals, latest forecast and as-of replay | `#/weather/explore` |
| 1:17 | SkyGrid: 54 regions — and any point on the 0.25° grid | `#/weather/map` |
| 1:29 | SkyGrid: six full IST days (8–13 Dec 2026) | `#/weather/analyses` |
| 1:44 | SkyGrid: preliminary → final, late runs, as-of views | `#/weather/reliability` |
| 1:57 | Run it locally (commands, URLs, tests, repo) | Closing card |

The narration is Windows text-to-speech (Zira) over the real dashboard screenshots; the same text is shown as
on-screen captions, so the video also works muted. Numbers shown are the verified sample data
(GridPulse: 35 state-days, 14 files; SkyGrid: 54 regions, 4,752 actual + 29,700 forecast rows).

## Narration script

1. GridSignal. Two reliability-first data products behind one app: GridPulse for state power, and SkyGrid for district weather.
2. The overview shows both products side by side: thirty-five power state-days, fifty-four weather regions, ten forecast runs, and forecast skill at a glance.
3. GridPulse turns fourteen official Grid-India reports into thirty-five state-days with source, version and quality flags. Shortage is zero in every source row, so energy required is flagged as a lower bound.
4. The analytics cover shares, weekday versus weekend, variability and provenance. The agent is deterministic: it answers from gold only, lists the rows it used, and always adds its caveats.
5. The reliability lab reruns the pipeline on a fresh warehouse: late files, PDF to XLS upgrades, a synthetic correction and an idempotent rerun. Every change keeps old and new values in the audit log.
6. SkyGrid keeps every forecast run. Actuals come from ERA5 reanalysis, and as-of replay shows what was known at any chosen time.
7. Click any of the fifty-four regions, or query any point. Panaji returns thirty-one point zero nine degrees, bilinearly interpolated from four grid nodes.
8. The analyses cover six full IST days: district temperature, the diurnal cycle, wind, rain, solar resource, and forecast-versus-reanalysis error. Sikkim's coarse mountain grid explains its larger error.
9. The weather lab shows a preliminary ERA5 snapshot replaced by final data, a late forecast run that stays out of the latest forecast, and an as-of view that still returns the old value.
10. Run it locally with pip install and python -m app. Fourteen app tests, seven GridPulse tests and eight SkyGrid tests pass. Everything is in the GridSignal GitHub repository.

## Data notes used in the deck and video

- **Shortage 0.0 MU is real:** all 70 GridPulse silver rows (5 states × 7 days × XLS + PDF) show Energy Shortage
  0.0 MU and Shortage during maximum demand 0.0 MW; gold equals the XLS rows.
- **SkyGrid scope:** 54 regions = 4 states (GA, MH, SK, TR) + all 50 districts they contain (GA 2, MH 36, SK 4,
  TR 8); 566 grid nodes; coverage 1.0 per state. Boundaries from geoBoundaries, with version, date and licence
  kept in `regions.geojson` (ADM1 CC BY 2.5 IN, ADM2 ODbL 1.0).
- **SkyGrid forecasts:** 10 IFS 00Z runs (4–13 Dec 2026, one run starts 3 days before the period). Each run is
  96 UTC hours (4 days); on IST civil days that is 5 dates (lead 0–4) with partial edge dates.
  29,700 forecast rows = 10 runs × 54 regions × 11 metrics × 5 dates; 4,752 actual rows = 54 × 11 × 8 stored IST
  days (7–14 Dec; edge days `PARTIAL_DAY`).
- **Hourly data:** `GET /api/weather/hourly?region=…&variable=…&date=…` and the Explore hourly card return the
  24 UTC hours of an IST day with the winning forecast run, lead and flag.
- **Analyses:** use the six full IST days (8–13 Dec 2026); 7 Dec (19 h) and 14 Dec (5 h) are `PARTIAL_DAY` and
  excluded from averages and verification. Mean daily temperature error across all 54 regions is 0.64–0.66 °C.
- **Synthetic items:** the preliminary ERA5 snapshot and the 18-Nov GridPulse correction are synthetic and labelled;
  they exist only in the reliability demos.
