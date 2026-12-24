"""GridSignal - one full-stack app for two data products.

GridPulse (state power data, ``gridpulse/src/psp``) and SkyGrid (district/state weather,
``skygrid/src/wx``) keep their own pipelines, tests and READMEs. This package puts a
single FastAPI backend + web frontend in front of both warehouses.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for _src in (ROOT / "gridpulse" / "src", ROOT / "skygrid" / "src"):
    if str(_src) not in sys.path:
        sys.path.insert(0, str(_src))

WEB = Path(__file__).resolve().parent / "web"
