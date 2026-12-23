"""
fetch_porto_basemap.py - Downloads and stitches a real-world cartographic basemap of Porto
from OpenStreetMap standard tiles, cropped pixel-perfect to the 1:1 square Web Mercator bounding box.
"""

import io
import math
from pathlib import Path
import sys
import time
import urllib.request
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from constants import BASEMAP_PATH, PORTO_CENTER_LAT, PORTO_CENTER_LON, SIDE_METERS
from geo_utils import get_mercator_bounds, mercator_to_latlon

ZOOM = 14


def deg2num(lat_deg: float, lon_deg: float, zoom: int):
    lat_rad = math.radians(lat_deg)
    n = 2.0 ** zoom
    xtile = (lon_deg + 180.0) / 360.0 * n
    ytile = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return xtile, ytile


def main():
    x_min, x_max, y_min, y_max = get_mercator_bounds(PORTO_CENTER_LAT, PORTO_CENTER_LON, SIDE_METERS)
    lat_south, lon_west = mercator_to_latlon(x_min, y_min)
    lat_north, lon_east = mercator_to_latlon(x_max, y_max)

    print("Bounding Box (1:1 Web Mercator):")
    print(f"  Lat: [{lat_south:.5f}, {lat_north:.5f}]")
    print(f"  Lon: [{lon_west:.5f}, {lon_east:.5f}]")

    raw_x0, raw_y0 = deg2num(lat_north, lon_west, ZOOM)
    raw_x1, raw_y1 = deg2num(lat_south, lon_east, ZOOM)

    tx_min, ty_min = int(raw_x0), int(raw_y0)
    tx_max, ty_max = int(raw_x1), int(raw_y1)

    print(f"Fetching OpenStreetMap tiles X: {tx_min}..{tx_max}, Y: {ty_min}..{ty_max} (Zoom {ZOOM})...")

    canvas_w = (tx_max - tx_min + 1) * 256
    canvas_h = (ty_max - ty_min + 1) * 256
    canvas = Image.new("RGB", (canvas_w, canvas_h))

    headers = {"User-Agent": "PortoBikeSharingResearch/1.0 (academic research; contact@up.pt)"}
    base_url = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"

    for ty in range(ty_min, ty_max + 1):
        for tx in range(tx_min, tx_max + 1):
            url = base_url.format(z=ZOOM, x=tx, y=ty)
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=15) as resp:
                tile = Image.open(io.BytesIO(resp.read()))
                canvas.paste(tile, ((tx - tx_min) * 256, (ty - ty_min) * 256))
            time.sleep(0.08)

    crop_left = int((raw_x0 - tx_min) * 256)
    crop_top = int((raw_y0 - ty_min) * 256)
    crop_right = int((raw_x1 - tx_min) * 256)
    crop_bottom = int((raw_y1 - ty_min) * 256)

    cropped = canvas.crop((crop_left, crop_top, crop_right, crop_bottom))
    cropped.save(BASEMAP_PATH)
    print(f"[Success] Saved {BASEMAP_PATH} (size: {cropped.size}, aspect ratio: {cropped.size[0]/cropped.size[1]:.4f})")


if __name__ == "__main__":
    main()
