"""Fetch a GFS run (GRIB2) and rebuild data/samples/gfs/gfs_cropped.json:  python -m wx.gfs_cli 2026-12-07T00:00"""
import sys
import tempfile

from . import gfs

if __name__ == "__main__":
    run = sys.argv[1] if len(sys.argv) > 1 else "2026-12-07T00:00"
    print(gfs.build_sample(run, [24, 30, 36, 42, 48, 54, 60], tempfile.gettempdir() + "/gfs_raw"))
