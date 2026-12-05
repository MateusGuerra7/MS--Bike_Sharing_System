"""
calibrate_from_lisbon.py - Filters a central 8.4 km x 8.4 km window in Lisbon
from `data/gira_lisbon_calibration.json` (centered on the empirical dataset centroid)
to derive in a non-hardcoded way:
1. Total station count (N) for the 60x60 block (181x181) Porto grid.
2. Mean start-of-day occupancy percentage at 07:00.
3. Empirical station dock capacity bounds (min, mean, max docks).
"""

import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from constants import GIRA_DATASET_PATH, GRID_HEIGHT, GRID_WIDTH, ROAD_INTERVAL, SIDE_METERS
from geo_utils import get_mercator_bounds, latlon_to_mercator


def percentile(vals: list[float], p: float) -> float:
    idx = (len(vals) - 1) * p
    lo, hi = int(math.floor(idx)), int(math.ceil(idx))
    return vals[lo] if lo == hi else vals[lo] * (hi - idx) + vals[hi] * (idx - lo)


def compute_lisbon_calibration(gira_path: Path = GIRA_DATASET_PATH) -> dict:
    """Computes N, initial occupancy %, and dock capacity stats from Lisbon GIRA data."""
    gira_stations = json.loads(Path(gira_path).read_text(encoding="utf-8"))

    # Empirical centroid of the GIRA dataset (avoids hardcoded coordinates)
    center_lat = sum(s["lat"] for s in gira_stations) / len(gira_stations)
    center_lon = sum(s["lon"] for s in gira_stations) / len(gira_stations)
    x_min, x_max, y_min, y_max = get_mercator_bounds(center_lat, center_lon, SIDE_METERS)

    intersections = [
        (ix, iy)
        for ix in range(0, GRID_WIDTH, ROAD_INTERVAL)
        for iy in range(0, GRID_HEIGHT, ROAD_INTERVAL)
    ]

    in_box = []
    snapped_intersections = set()
    for st in gira_stations:
        mx, my = latlon_to_mercator(st["lat"], st["lon"])
        if x_min <= mx <= x_max and y_min <= my <= y_max:
            gx = (mx - x_min) / SIDE_METERS * (GRID_WIDTH - 1)
            gy = (my - y_min) / SIDE_METERS * (GRID_HEIGHT - 1)
            best_inter = min(intersections, key=lambda p: (p[0] - gx) ** 2 + (p[1] - gy) ** 2)
            snapped_intersections.add(best_inter)
            in_box.append(st)

    docks_box = sorted(s["docks"] for s in in_box)
    occ_all = [s["start_occupancy_pct"] for s in gira_stations]
    occ_box = [s["start_occupancy_pct"] for s in in_box]

    return {
        "center_latlon": [round(center_lat, 5), round(center_lon, 5)],
        "total_lisbon_stations": len(gira_stations),
        "n_stations": len(in_box),
        "unique_grid_intersections_hit": len(snapped_intersections),
        "initial_occupancy_pct": round(sum(occ_all) / len(occ_all), 2),
        "box_mean_occupancy_pct": round(sum(occ_box) / len(occ_box), 2),
        "dock_min": docks_box[0],
        "dock_max": docks_box[-1],
        "dock_mean": round(sum(docks_box) / len(docks_box), 2),
        "dock_median": int(round(percentile(docks_box, 0.5))),
    }


def main():
    cal = compute_lisbon_calibration()
    print("=== Empirical Calibration via Lisbon GIRA (8.4 km x 8.4 km Window) ===")
    print(f"Dataset empirical centroid: {tuple(cal['center_latlon'])}")
    print(f"GIRA stations inside 8.4x8.4 km window: {cal['n_stations']} (of {cal['total_lisbon_stations']} total)")
    print(f"Unique 181x181 grid intersections hit in Lisbon: {cal['unique_grid_intersections_hit']}")
    print(f"-> Target station count (N) adopted for Porto: {cal['n_stations']}")
    print(
        f"-> Initial occupancy (mean across {cal['total_lisbon_stations']} GIRA stations at 07:00): "
        f"{cal['initial_occupancy_pct']:.1f}% (central window mean: {cal['box_mean_occupancy_pct']:.1f}%)"
    )
    print(
        f"-> Reference dock capacity bounds: min={cal['dock_min']}, "
        f"median={cal['dock_median']}, mean={cal['dock_mean']:.1f}, max={cal['dock_max']}"
    )


if __name__ == "__main__":
    main()
