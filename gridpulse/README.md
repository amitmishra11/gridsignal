# GridPulse – reliable state-level power data product

GridPulse turns **Grid-India (NLDC) Daily PSP reports** into a trustworthy **state × day** table of electricity
demand and supply. Every number carries its source file, version and quality flag. Reruns are safe, late files,
corrections and corrupt files are handled, and a deterministic Q&A agent answers with rows and caveats.

**Part of GridSignal:** the full-stack dashboard and API live at the repository root (`python -m app`,
<http://127.0.0.1:8000>). This folder holds the product pipeline, tests, samples and product CLI.

**Project guide:** [`GUIDE.md`](GUIDE.md) explains every file in this folder and its role.

## 1. What it does

- **Acquire / parse:** reads the official Daily PSP report, section C "Power Supply Position in States", from
  **XLS (primary, 2 decimals)** and **PDF (fallback / cross-check, 1 decimal)**; validates headers and fails loudly.
- **Bronze → silver → gold on SQLite:** raw files are kept byte-for-byte (SHA-256 keyed), silver holds typed
  validated rows for every file, gold holds one winning row per state-day with version, flags and lineage.
- **Reliability:** idempotent reruns with a gold fingerprint; late arrivals; PDF fallback → XLS upgrade;
  corrections with an audit log (old and new values); missing days shown as `MISSING`; corrupt files quarantined
  without blocking the run; plausibility warnings that travel with the data.
- **Data quality:** per-row and window checks in `dq_result`, quality flags on every gold row, and a lineage query
  that lists every competing source record and why the winner was chosen.
- **Analytics:** daily table, per-state profile, share of total, weekday vs weekend, variability, provenance mix
  (`docs/example_results.md`) and Parquet export through DuckDB.
- **Rule-based Q&A agent:** answers from the gold table only, lists the rows used and their flags, adds a standing
  caveat, and never invents a value for a missing day (no LLM, no API key).
- **Reproducible demo:** first run, idempotent rerun, late files, synthetic correction, rerun — in an isolated
  warehouse (`warehouse/demo/`); the main warehouse is not touched.
- **Web dashboard + API:** tabs Daily data, Analytics, Reliability lab, Ask the data, Sources at
  <http://127.0.0.1:8000/#/power/daily>; JSON under `/api/power/*`; Swagger at `/docs`.

## 2. Scope

| Item | Value |
|---|---|
| States | **Gujarat (GJ), Maharashtra (MH), Karnataka (KA), Goa (GA), Tripura (TR)** — three large industrial states plus a small and a north-eastern state, so scale and data-quality differences show up |
| Window | data dates **2025-11-17 … 2025-11-23** (7 days × 5 states = **35 state-days**) |
| Sources | Grid-India Daily PSP report: 7 XLS + 7 PDF = **14 real files** (13.3 MB) in `data/samples/raw` |
| Warehouse | `warehouse/power.db` (SQLite; git-ignored; built on first run) — 14 bronze files, 546 bronze records, 70 silver rows, 35 gold rows |
| Dashboard | <http://127.0.0.1:8000/#/power/daily> |
| Offline | Yes — everything runs from the bundled sample files |

## 3. Datasets

### 3.1 Bundled files

| Path | What it contains |
|---|---|
| `data/samples/raw/` | 14 real Grid-India files: 7 `.xls` (primary) and 7 `.pdf` (fallback), one pair per data date 17–23 Nov 2025 |
| `data/samples/manifest.csv` | `file_name, source, report_type, publish_ts_ist, source_url, api_id` for each file (publication times: 21 and 23 Nov were re-uploaded on 2025-12-29 — a genuine late-arrival case) |
| `data/corrections/18.11.25_NLDC_PSP_corrected.xlsx` | Synthetic corrected copy of the 18-Nov report, used **only** in the reliability demo (MH energy met 524.7 → 531.2, TR shortage 0.0 → 0.35). The demo regenerates its own copy under `warehouse/demo/`; this file is never loaded into the main warehouse |
| `warehouse/` (git-ignored) | `power.db` (main warehouse), `bronze_files/` (immutable copies), `demo/` (demo warehouse) |

### 3.2 Sources

| Source | Used? | Why |
|---|---|---|
| **Grid-India Daily PSP report – XLS** (`webcdn.grid-india.in`, listed via the site's JSON API) | **Primary** | Official NLDC publication, state-wise table (section C), 2-decimal precision, machine readable |
| **Grid-India Daily PSP report – PDF** (same day) | **Fallback / cross-check** | Same numbers rounded to 1 decimal; used when the XLS is missing or unreadable; also used to detect disagreement |
| CEA / NPP portals | Rejected | CEA endpoints returned 404 at build time; NPP only exposes generation, not state demand |
| Monthly PSP | Rejected | PDF only and too coarse for daily reliability work |

Discovery: `POST https://webapi.grid-india.in/api/v1/file` with `{"_source":"GRDW","_type":"DAILY_PSP_REPORT",...}`
returns file titles/paths (the year/month filter is ignored, so `acquire.py` filters on the `dd.mm.yy` title prefix).
Files download from `https://webcdn.grid-india.in/<FilePath>`.

**Known source quirks (all handled):** a report dated *D+1* describes data date *D* ("report for previous day");
some files were re-uploaded weeks later under a different month folder (21 and 23 Nov were really published
2025-12-29); the PDF rounds to one decimal; section layout can vary, so the parser validates headers and fails
loudly instead of guessing.

### 3.3 Fields and units

Silver keeps all **seven** published columns of section C, with their units:

| Source column | Column | Unit |
|---|---|---|
| Maximum Demand Met During the Day | `max_demand_met_mw` | MW |
| Shortage during maximum demand | `shortage_at_max_demand_mw` | MW |
| Energy Met | `energy_met_mu` | MU (million units = GWh) |
| Drawal Schedule | `drawal_schedule_mu` | MU |
| OD/UD | `od_ud_mu` | MU |
| Max OD | `max_od_mw` | MW |
| Energy Shortage | `energy_shortage_mu` | MU |

Gold exposes four published columns (`max_demand_met_mw`, `shortage_at_max_demand_mw`, `energy_met_mu`,
`energy_shortage_mu`) plus three derived columns:

- `energy_required_mu = energy_met_mu + energy_shortage_mu` — **derived, not published** by the source.
- `shortfall_pct = 100 * energy_shortage_mu / energy_required_mu`.
- `load_factor = energy_met_mu / (max_demand_met_mw * 24 / 1000)`.

### 3.4 Verified data facts

- **Energy shortage is 0.0 MU for all five states on all seven days.** This is what the source files say, not a
  parsing error: all 70 silver rows (5 states × 7 days × XLS + PDF) have `energy_shortage_mu = 0.0` and
  `shortage_at_max_demand_mw = 0.0`; all 35 gold rows equal their XLS source rows (the PDFs differ only by 0.1 MU
  rounding in energy met for KA/TR, within the 0.06–0.1 MU tolerance). Because shortage is 0, `energy_required_mu`
  equals `energy_met_mu` and `shortfall_pct` is 0.0 — treat energy required as a **lower bound** on true demand
  (transmission-level telemetry does not capture distribution-level outages or load-shedding).
- **Gold quality mix:** 24 `OK`, 10 `LATE_ARRIVAL` (21 and 23 Nov), 1 `WARN_LOAD_FACTOR_IMPLAUSIBLE`
  (Tripura, 19 Nov: source reports 6.51 MU met against 250 MW peak demand, load factor 1.085; kept and flagged).
- **Correction demo values are synthetic** and clearly labelled (`REVISED|SOURCE_DISAGREE` on 18 Nov rows).

## 4. Architecture (bronze → silver → gold, SQLite)

```
manifest.csv + raw files ─► BRONZE  bronze_file (sha256, publish_ts, status, error)
                                    bronze_record (raw parsed rows, untouched)
                         ─► SILVER  silver_state_energy (typed, validated, one row per file×state×date)
                         ─► GOLD    gold_state_daily  (one "best" row per state×date, version_no, quality_flag, lineage)
                                    gold_change_log   (every insert/update with old & new values and reason)
                                    dq_result, pipeline_run (+ output fingerprint)
```

- **Bronze** stores the original bytes (content-addressed copy) and parsed raw rows — silver/gold can always be re-derived.
- **Silver** applies types, unit checks, state-name normalisation and validations.
- **Gold** applies the *source-priority rule* and completeness logic, and is what users query.
- Code: `src/psp/` – `config.py` (scope, thresholds), `acquire.py` (live download), `parsers.py`, `pipeline.py`,
  `analysis.py`, `agent.py`, `cli.py`, `demo.py`, `export.py`, `api.py` (legacy dashboard).

### Source-priority rule (deterministic)

1. XLS/XLSX beats PDF (higher precision).
2. Within the same type, the **latest `publish_ts` wins** (this is how corrections supersede originals).
3. Ties break on file name, so results never depend on directory order.

### Reliability mechanisms

| Concern | Handling |
|---|---|
| **Reruns / duplicates** | Files are keyed by sha256; already-loaded files are skipped. Gold is upserted by `(state, date)`; unchanged rows are not rewritten. A **fingerprint** of the gold table is stored per run – identical input ⇒ identical fingerprint. |
| **Missing days** | Gold always contains one row per state × expected day; absent data appears as `MISSING` rather than silently vanishing. Completeness gaps are listed in `dq_result`. |
| **Late files** | A file arriving after the day was already loaded fills/updates the row, flagged `LATE_ARRIVAL` (published > 2 days after the data date) and logged as `LATE_ARRIVAL` in the change log. |
| **PDF fallback → upgrade** | Day with only a PDF is flagged `FALLBACK_PDF`; when the XLS arrives it upgrades the row (`SOURCE_UPGRADE`), version bumps. |
| **Corrections** | A later-published file with different values replaces the old ones (`REVISED`), version bumps, old value kept in `gold_change_log` and silver, `CORRECTION` logged. |
| **Corrupt / odd files** | Each file is processed in its own transaction; parse/validation failures mark the file `FAILED` with the error, are quarantined and retried on later runs, and never block other files. |
| **Source disagreement** | XLS vs PDF differing by > 0.06 MU ⇒ `SOURCE_DISAGREE`. |
| **Date integrity** | Filename date and in-report date are cross-checked (`DATE_MISMATCH` ⇒ rejected). |
| **Plausibility** | `WARN_*` flags, e.g. implausible load factor (energy vs max demand), negative values, shortage > energy. Warnings do not drop data – they travel with it. |

Quality flags: `OK`, `FALLBACK_PDF`, `LATE_ARRIVAL`, `REVISED`, `SOURCE_DISAGREE`, `MISSING`, `WARN_*`
(combined with `|`).

## 5. How to run

### Option A – full GridSignal app (recommended)

From the **repository root**:

```bash
pip install -r requirements.txt        # FastAPI, uvicorn, xlrd, openpyxl, pypdf, duckdb, pytest
python -m app                          # builds missing warehouses, serves http://127.0.0.1:8000
```

- GridPulse dashboard: <http://127.0.0.1:8000/#/power/daily>
- Swagger API docs: <http://127.0.0.1:8000/docs>
- No Node is needed to run the app; Node 18+ is needed only to rebuild the React frontend
  (`cd frontend && npm ci && npm run build`, which writes `app/web`).

### Option B – product CLI

```bash
cd gridpulse
pip install -r requirements.txt         # xlrd, openpyxl, pypdf, duckdb (+ pytest, fastapi, uvicorn)
export PYTHONPATH=src                   # PowerShell: $env:PYTHONPATH="src"

python -m psp run                       # load data/samples into warehouse/power.db
python -m psp report                    # writes docs/example_results.md
python -m psp ask "Which state had the highest energy met in the week?"
python -m psp ask "Which days had a shortfall?"
python -m psp demo                      # full reliability scenario (isolated warehouse/demo)
python -m psp export                    # Parquet through DuckDB (warehouse/parquet)
python -m psp acquire                   # (optional, needs internet) download new Daily PSP files + manifest rows
pytest                                  # 7 tests
```

Automation: schedule `acquire` then `run` daily (cron / Task Scheduler / GitHub Actions). Because runs are
idempotent and failed files are retried, over-running is safe; late and corrected files are picked up automatically.

### Option C – legacy static dashboard (optional)

`PYTHONPATH=src python -m psp.api` serves `web/index.html` (Chart.js from CDN) and the earlier JSON endpoints
(`/api/states`, `/api/daily?state=GJ`, `/api/summary`, `/api/quality`, `/api/changes`, `/api/ask?q=...`) at
<http://127.0.0.1:8001>.

## 6. Demo walkthrough (`python -m psp demo`, saved in `docs/demo_output.txt`)

1. **First run** with 21/23 Nov files absent, the 20-Nov XLS absent and one corrupt file → 35 gold rows; 21 and
   23 Nov `MISSING`; 20 Nov served from PDF (`FALLBACK_PDF`); corrupt file quarantined; run continues.
2. **Rerun, same input** → 0 new files, 0 inserts/updates, same fingerprint, no duplicate keys.
3. **Late files arrive** (21 & 23 Nov, plus the 20-Nov XLS) → 15 gold updates (10 late rows filled + 5 PDF → XLS
   upgrades), `LATE_ARRIVAL` flags, e.g. TR 4.2 → 4.22.
4. **Correction** – a *synthetic* revised 18-Nov file (MH energy met 524.7 → 531.2, TR shortage 0 → 0.35; clearly
   labelled synthetic, published 25 Nov) → rows flagged `REVISED|SOURCE_DISAGREE`, version 2, audit trail in
   `gold_change_log`, full lineage query shows the three candidate silver rows.
5. **Rerun again** → idempotent.

## 7. Example analytical results (`docs/example_results.md`)

Generated from the gold table by `python -m psp report`: daily table, seven-day profile per state, share of the
five-state total, weekday vs weekend, variability, provenance mix. Highlights:

- Maharashtra peaked at **548.4 MU on 2025-11-22**; Goa 13.2–15.2 MU/day; Tripura 3.74–6.51 MU/day with 19-Nov
  flagged `WARN_LOAD_FACTOR_IMPLAUSIBLE`.
- Reported energy shortage is **0.0 MU on all 35 state-days** (checked against the XLS and PDF rows); shortage at
  maximum demand is 0.0 MW on all 35. Energy required therefore equals energy met and is a lower bound on demand.

## 8. The agent

`python -m psp ask "<question>"` – a deterministic, rule-based intent parser (state, date/range, metric,
max/min/average/compare) that queries **gold only**, prints the answer, the **quality flags of every row used**,
and a caveat (derived metric, lower bound, coverage). It refuses to invent data for missing days and says they are
missing. "Which days had a shortfall?" returns the state-days above 0 MU or states plainly that every selected
state-day reports 0.0 MU. It deliberately avoids an LLM so answers are reproducible and testable; the same query
layer could back an LLM tool. The same `respond()` function backs `/api/power/ask`.

## 9. Tests (`tests/test_pipeline.py`)

XLS vs PDF agreement, previous-day semantics, full load + idempotent rerun, PDF fallback → XLS upgrade, corrupt
file quarantine, correction with audit log, agent caveats. Run with `pytest` from this folder (7 tests).

## 10. Assumptions, trade-offs, limitations

- Five states / one week keeps the sample small; the code is generic over `config.STATES` and dates.
- "Energy required" is derived and a lower bound; true unrestricted demand is not published here. The source
  reports zero shortage for these five states in this window, so shortage analysis cannot separate states.
- PDF parsing is regex-based on text extraction – robust for this layout, validated, but would need updating if
  NLDC changes the template.
- The correction file in the demo is synthetic (no real revision occurred in the window); it demonstrates the
  mechanism.
- SQLite was chosen for zero-setup reproducibility; the layered schema ports directly to Postgres/Delta.
- Not done: state-level hourly/15-minute data, generation-mix by state, orchestration config, alerting.
- `requirements.txt` is authoritative; no vendored dependencies are required.
