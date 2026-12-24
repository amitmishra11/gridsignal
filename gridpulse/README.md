# GridPulse – reliable state-level power data product

A small, reproducible data product that turns **Grid-India (NLDC) Daily PSP reports** into a trustworthy
**state × day** table of electricity demand/supply, with provenance, quality flags, idempotent reruns,
late-arrival and correction handling, and a rule-based Q&A "agent" that answers with caveats.

* States: **Gujarat (GJ), Maharashtra (MH), Karnataka (KA), Goa (GA), Tripura (TR)** – three large industrial states (as in the project plan) plus a small and a north-eastern state, so scale and data-quality differences show up.
* Window: **data dates 2025-11-17 … 2025-11-23** (7 days, 5 states, **35 state-days**).
* Everything runs offline from bundled real sample files (`data/samples/raw`, 14 files, ~13 MB).

## 1. Source selection

| Source | Used? | Why |
|---|---|---|
| **Grid-India Daily PSP report – XLS** (`webcdn.grid-india.in`, listed via the site's JSON API) | **Primary** | Official NLDC publication, state-wise table (section C "States' load details"), 2-decimal precision, machine readable |
| **Grid-India Daily PSP report – PDF** (same day) | **Fallback / cross-check** | Same numbers rounded to 1 decimal; used when the XLS is missing or unreadable; also used to detect disagreement |
| CEA / NPP portals | Rejected | CEA endpoints returned 404 at build time; NPP only exposes generation, not state demand |
| Monthly PSP | Rejected | PDF only and too coarse for daily reliability work |

Discovery: `POST https://webapi.grid-india.in/api/v1/file` with `{"_source":"GRDW","_type":"DAILY_PSP_REPORT",...}`
returns file titles/paths (the year/month filter is ignored, so `acquire.py` filters on the `dd.mm.yy` title prefix).
Files download from `https://webcdn.grid-india.in/<FilePath>`.

**Known source quirks (all handled):** a report dated *D+1* describes data date *D* ("report for previous day");
some files were re-uploaded weeks later under a different month folder (21 and 23 Nov were really published 2025-12-29 – a genuine late-arrival case);
the PDF rounds to one decimal; section layout can vary, so the parser validates headers and fails loudly instead of guessing.

### Metrics and field mapping
For every state-day we keep the seven published columns of section C:

| Source column | Column | Unit |
|---|---|---|
| Maximum Demand Met During the Day | `max_demand_met_mw` | MW |
| Shortage during maximum demand | `shortage_at_max_demand_mw` | MW |
| Energy Met | `energy_met_mu` | MU (million units = GWh) |
| Drawal Schedule | `drawal_schedule_mu` | MU |
| OD/UD | `od_ud_mu` | MU |
| Max OD | `max_od_mw` | MW |
| Energy Shortage | `energy_shortage_mu` | MU |

**Derived:** `energy_required_mu = energy_met + energy_shortage`. This is *not* published; because the sources report near-zero shortage it is effectively a **lower bound** on true demand, and the agent says so.

## 2. Architecture (bronze → silver → gold, SQLite)

```
manifest.csv + raw files ─► BRONZE  bronze_file (sha256, publish_ts, status, error)
                                    bronze_record (raw parsed rows, untouched)
                         ─► SILVER  silver_state_energy (typed, validated, one row per file×state×date)
                         ─► GOLD    gold_state_daily  (one "best" row per state×date, version_no, quality_flag, lineage)
                                    gold_change_log   (every insert/update with old & new values and reason)
                                    dq_result, pipeline_run (+ output fingerprint)
```

* **Bronze** stores the original bytes (content-addressed copy) and parsed raw rows – we can always re-derive silver/gold.
* **Silver** applies types, unit checks, state-name normalisation and validations.
* **Gold** applies the *source-priority rule* and completeness logic, and is what users query.
* Code: `src/psp/` – `config.py` (scope, thresholds), `acquire.py` (live download), `parsers.py`, `pipeline.py`, `analysis.py`, `agent.py`, `cli.py`, `demo.py`.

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

Quality flags: `OK`, `FALLBACK_PDF`, `LATE_ARRIVAL`, `REVISED`, `SOURCE_DISAGREE`, `MISSING`, `WARN_*` (combined with `|`).

## 3. Running it

```bash
pip install -r requirements.txt          # xlrd, openpyxl, pypdf (+ pytest)
export PYTHONPATH=src                    # PowerShell: $env:PYTHONPATH="src"

python -m psp demo                       # full reliability scenario (isolated warehouse/demo)
python -m psp run                        # load data/samples into warehouse/power.db
python -m psp report                     # writes docs/example_results.md
python -m psp ask "Which state had the highest energy met in the week?"
python -m psp acquire                    # (optional, needs internet) download new Daily PSP files + manifest rows
pytest                                   # 7 tests
```

Automation: schedule `acquire` then `run` daily (cron / Task Scheduler / GitHub Actions). Because runs are idempotent and failed files are retried, over-running is safe; late and corrected files are picked up automatically.

## 4. Demo walkthrough (`python -m psp demo`, saved in `docs/demo_output.txt`)

1. **First run** with 21/23 Nov files absent, the 20-Nov XLS absent and one corrupt file → 35 gold rows; 21 and 23 Nov `MISSING`; 20 Nov served from PDF (`FALLBACK_PDF`); corrupt file quarantined; run continues.
2. **Rerun, same input** → 0 new files, 0 inserts/updates, same fingerprint, no duplicate keys.
3. **Late files arrive** (21 & 23 Nov, plus the 20-Nov XLS) → 15 gold updates (10 late rows filled + 5 PDF → XLS upgrades), `LATE_ARRIVAL` flags, e.g. TR 4.2 → 4.22.
4. **Correction** – a *synthetic* revised 18-Nov file (MH energy met 524.7 → 531.2, TR shortage 0 → 0.35; clearly labelled synthetic, published 25 Nov) → rows flagged `REVISED|SOURCE_DISAGREE`, version 2, audit trail in `gold_change_log`, full lineage query shows the three candidate silver rows.
5. **Rerun again** → idempotent.

## 5. Example analytical results (`docs/example_results.md`)
Generated from the gold table: daily table, 7-day profile per state, peak days, load factor, flagged rows. Highlights:
Maharashtra peaked at **548.4 MU on 2025-11-22**; Goa ~13–15 MU/day; Tripura 3.7–6.5 MU/day with 19-Nov flagged `WARN_LOAD_FACTOR_IMPLAUSIBLE`.
Reported shortages are ~0 for all five states in this window.

## 6. The agent
`python -m psp ask "<question>"` – a deterministic, rule-based intent parser (state, date/range, metric, max/min/average/compare) that queries **gold only**, prints the answer, the **quality flags of every row used**, and a caveat (derived metric, lower bound, coverage). It refuses to invent data for missing days and says they are missing. It deliberately avoids an LLM so answers are reproducible and testable; the same query layer could back an LLM tool.

## 7. Tests (`tests/test_pipeline.py`)
XLS vs PDF agreement, previous-day semantics, full load + idempotent rerun, PDF fallback → XLS upgrade, corrupt file quarantine, correction with audit log, agent caveats.

## 8. Assumptions, trade-offs, limitations
* Five states / one week keeps the sample small; the code is generic over `config.STATES` and dates.
* "Energy required" is derived and a lower bound; true unrestricted demand is not published here.
* PDF parsing is regex-based on text extraction – robust for this layout, validated, but would need updating if NLDC changes the template.
* The correction file is synthetic (no real revision occurred in the window); it demonstrates the mechanism.
* SQLite was chosen for zero-setup reproducibility; the layered schema ports directly to Postgres/Delta.
* Not done: state-level hourly/15-minute data, generation-mix by state, orchestration config, alerting.
* `vendor/pypdf` was used locally only because `pip` was broken on the build machine; it is git-ignored and `requirements.txt` is authoritative.


## Web UI (full stack)

The current UI is the **GridSignal** app at the repository root: a FastAPI backend with a React/Vite dashboard served at <http://127.0.0.1:8000> (tabs: Daily data, Analytics, Reliability lab, Ask the data, Sources; JSON under `/api/power/*`, Swagger at `/docs`).

```bash
pip install -r ../requirements.txt
python -m app            # from the repository root
```

A legacy static dashboard is still available: `PYTHONPATH=src python -m psp.api` on <http://127.0.0.1:8001> (`web/index.html`, Chart.js from CDN; endpoints `/api/states`, `/api/daily?state=GJ`, `/api/summary`, `/api/quality`, `/api/changes`, `/api/ask?q=...`).

