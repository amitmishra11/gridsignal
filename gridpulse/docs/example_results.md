# Example analytical results (generated)

## 1. Daily gold table

| date | state | met MU | shortage MU | required MU | shortfall % | quality |
|---|---|---|---|---|---|---|
| 2025-11-17 | GA | 13.2 | 0.0 | 13.2 | 0.0 | OK |
| 2025-11-18 | GA | 13.6 | 0.0 | 13.6 | 0.0 | OK |
| 2025-11-19 | GA | 14.5 | 0.0 | 14.5 | 0.0 | OK |
| 2025-11-20 | GA | 14.7 | 0.0 | 14.7 | 0.0 | OK |
| 2025-11-21 | GA | 15.0 | 0.0 | 15.0 | 0.0 | LATE_ARRIVAL |
| 2025-11-22 | GA | 15.2 | 0.0 | 15.2 | 0.0 | OK |
| 2025-11-23 | GA | 14.0 | 0.0 | 14.0 | 0.0 | LATE_ARRIVAL |
| 2025-11-17 | MH | 519.6 | 0.0 | 519.6 | 0.0 | OK |
| 2025-11-18 | MH | 524.7 | 0.0 | 524.7 | 0.0 | OK |
| 2025-11-19 | MH | 531.6 | 0.0 | 531.6 | 0.0 | OK |
| 2025-11-20 | MH | 536.1 | 0.0 | 536.1 | 0.0 | OK |
| 2025-11-21 | MH | 540.3 | 0.0 | 540.3 | 0.0 | LATE_ARRIVAL |
| 2025-11-22 | MH | 548.4 | 0.0 | 548.4 | 0.0 | OK |
| 2025-11-23 | MH | 545.4 | 0.0 | 545.4 | 0.0 | LATE_ARRIVAL |
| 2025-11-17 | TR | 4.33 | 0.0 | 4.33 | 0.0 | OK |
| 2025-11-18 | TR | 5.89 | 0.0 | 5.89 | 0.0 | OK |
| 2025-11-19 | TR | 6.51 | 0.0 | 6.51 | 0.0 | WARN_LOAD_FACTOR_IMPLAUSIBLE |
| 2025-11-20 | TR | 4.22 | 0.0 | 4.22 | 0.0 | OK |
| 2025-11-21 | TR | 4.15 | 0.0 | 4.15 | 0.0 | LATE_ARRIVAL |
| 2025-11-22 | TR | 4.01 | 0.0 | 4.01 | 0.0 | OK |
| 2025-11-23 | TR | 3.74 | 0.0 | 3.74 | 0.0 | LATE_ARRIVAL |

## 2. Seven-day profile per state

| state | avg required MU/day | total required MU | total shortage MU | peak demand met MW | avg load factor | days with data |
|---|---|---|---|---|---|---|
| Goa | 14.31 | 100.2 | 0.0 | 744.0 | 0.835 | 7 |
| Maharashtra | 535.16 | 3746.1 | 0.0 | 26139.0 | 0.862 | 7 |
| Tripura | 4.69 | 32.9 | 0.0 | 256.0 | 0.805 | 7 |

## 3. Share of the three-state total

| state | % of required energy |
|---|---|
| Goa | 2.6 |
| Maharashtra | 96.6 |
| Tripura | 0.8 |

## 4. Weekday vs weekend (Sat/Sun = 22-23 Nov)

| state | day type | avg required MU |
|---|---|---|
| Goa | weekday | 14.2 |
| Goa | weekend | 14.6 |
| Maharashtra | weekday | 530.46 |
| Maharashtra | weekend | 546.9 |
| Tripura | weekday | 5.02 |
| Tripura | weekend | 3.88 |

## 5. Day-to-day variability (max-min as % of mean)

| state | range % |
|---|---|
| Maharashtra | 5.4 |
| Goa | 14.0 |
| Tripura | 59.0 |

## 6. Provenance and quality mix of the gold table

| selected source | quality flag | rows |
|---|---|---|
| GRIDINDIA_PSP_XLS | OK | 14 |
| GRIDINDIA_PSP_XLS | LATE_ARRIVAL | 6 |
| GRIDINDIA_PSP_XLS | WARN_LOAD_FACTOR_IMPLAUSIBLE | 1 |


**Read these results with the following limits in mind**
- *Energy required* is **derived** (`energy_met + energy_shortage`); the source never publishes it directly.
- States report a shortage of 0.0 MU on almost every day, so `shortfall_pct` is a **lower bound** on unmet demand
  (load-shedding and distribution-level outages are not captured; figures are telemetered at the transmission level).
- Values are SCADA/RLDC-reported with no audit trail; the PDF fallback is rounded to 0.1 MU.
- Seven days, three states: patterns here are illustrations, not seasonal conclusions.
