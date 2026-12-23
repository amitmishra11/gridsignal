"""Static configuration: scope, name mapping, source priority, thresholds."""
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = ROOT / "data" / "samples"
WAREHOUSE_DIR = ROOT / "warehouse"
DB_PATH = WAREHOUSE_DIR / "power.db"
BRONZE_DIR = WAREHOUSE_DIR / "bronze_files"

# Scope: five states, seven days (data date, not publication date).
WINDOW_START = date(2025, 11, 17)
WINDOW_END = date(2025, 11, 23)
STATES = {"GJ": "Gujarat", "MH": "Maharashtra", "KA": "Karnataka", "GA": "Goa", "TR": "Tripura"}

# Name used by the source -> canonical code. Everything else is bronze-only.
STATE_ALIASES = {
    "maharashtra": "MH",
    "goa": "GA",
    "tripura": "TR",
    "gujarat": "GJ",
    "karnataka": "KA",
}

# Lower number wins. XLS keeps 2 decimals; the PDF rounds to 1 decimal.
SOURCE_PRIORITY = {"GRIDINDIA_PSP_XLS": 1, "GRIDINDIA_PSP_PDF": 2}
SOURCE_PRECISION_DP = {"GRIDINDIA_PSP_XLS": 2, "GRIDINDIA_PSP_PDF": 1}

# The 7 value columns of section "C. Power Supply Position in States".
VALUE_COLUMNS = [
    "max_demand_met_mw",
    "shortage_at_max_demand_mw",
    "energy_met_mu",
    "drawal_schedule_mu",
    "od_ud_mu",
    "max_od_mw",
    "energy_shortage_mu",
]

LATE_AFTER_DAYS = 2          # published more than N days after the data date
XLS_PDF_TOLERANCE_MU = 0.06  # PDF rounds to 0.1 MU, so allow half a unit + epsilon
OUTLIER_RATIO = (0.6, 1.6)   # vs median of the same state in the window
LOAD_FACTOR_RANGE = (0.4, 1.05)

