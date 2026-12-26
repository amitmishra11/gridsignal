"""SkyGrid - full-stack weather data app.

The SkyGrid pipeline lives in ``skygrid/src/wx``. This package puts a FastAPI
backend and a React frontend in front of the SkyGrid warehouse.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_src = ROOT / "skygrid" / "src"
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

WEB = Path(__file__).resolve().parent / "web"
