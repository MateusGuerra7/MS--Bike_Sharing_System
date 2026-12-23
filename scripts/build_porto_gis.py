"""
build_porto_gis.py - Generates the 181x181 (60x60 blocks, 140 m/block) GIS cache for
Porto Metropolitano (`porto_gis_cache.json`):
1. Derives target station count N, initial occupancy %, and empirical dock bounds from
   Lisbon GIRA calibration (`data/gira_lisbon_calibration.json`).
2. Clusters real Porto micromobility parking spots (`data/e-scooters&bikes_porto.json`)
   into N representative road-intersection stations with data-driven capacities.
3. Classifies urban zones via OpenStreetMap Nominatim polygons (cached locally in
   `data/porto_osm_geometries.json` after first live fetch; pass `--refresh-osm` to re-query).
"""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import sys
import time
from typing import Dict, List, Optional, Tuple
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from constants import (
    BLOCK_SIZE,
    GIS_CACHE_PATH,
    GRID_HEIGHT,
    GRID_WIDTH,
    OSM_ZONES_CACHE_PATH,
    PORTO_CENTER_LAT,
    PORTO_CENTER_LON,
    PORTO_PARKING_DATASET_PATH,
    ROAD_INTERVAL,
    SIDE_METERS,
    ZONE_BUSINESS_OFFICE,
    ZONE_CENTRAL,
    ZONE_RESIDENTIAL,
    ZONE_TRANSPORT_HUB,
    ZONE_UNIVERSITY,
    ZONE_WATER,
)
from colors import ZONE_COLORS
from geo_utils import get_mercator_bounds, grid_to_latlon, haversine_km, mercator_to_latlon, project_latlon_to_grid
from scripts.calibrate_from_lisbon import compute_lisbon_calibration

# Major Intermodal Transit Hubs queried from OSM Nominatim (used for zoning + Depot anchor)
HUB_FEATURES = [
    {"name": "Trindade", "query": "Estação Trindade Porto", "influence_km": 0.16, "is_depot_anchor": True},
    {"name": "Campanhã", "query": "Estação de Campanhã Porto", "influence_km": 0.25},
    {"name": "São Bento", "query": "Estação São Bento Porto", "influence_km": 0.16},
    {"name": "Casa da Música", "query": "Estação Casa da Música Porto", "influence_km": 0.25},
]

# Geographic Features to define urban zones (OSM Nominatim polygons/geometries)
ZONE_FEATURES = [
    {"name": "FEUP", "query": "Faculdade de Engenharia da Universidade do Porto", "zone": ZONE_UNIVERSITY, "influence_km": 0.45},
    {"name": "FEP", "query": "Faculdade de Economia da Universidade do Porto", "zone": ZONE_UNIVERSITY, "influence_km": 0.35},
    {"name": "FCUP", "query": "Faculdade de Ciências da Universidade do Porto", "zone": ZONE_UNIVERSITY, "influence_km": 0.40},
    {"name": "FLUP", "query": "Faculdade de Letras da Universidade do Porto", "zone": ZONE_UNIVERSITY, "influence_km": 0.35},
    {"name": "ICBAS", "query": "Instituto de Ciências Biomédicas Abel Salazar Porto", "zone": ZONE_UNIVERSITY, "influence_km": 0.30},
    {"name": "Campus Asprela", "query": "Metro Polo Universitario Porto", "zone": ZONE_UNIVERSITY, "influence_km": 0.55},
    {"name": "ZIP Ramalde", "query": "Zona Industrial de Ramalde Porto", "zone": ZONE_BUSINESS_OFFICE, "influence_km": 0.50},
    {"name": "Hospital de São João", "query": "Hospital de São João Porto", "zone": ZONE_BUSINESS_OFFICE, "influence_km": 0.40},
    {"name": "Avenida da Boavista", "query": "Avenida da Boavista Porto", "zone": ZONE_BUSINESS_OFFICE, "influence_km": 0.45},
]

# Central Spine Corridor (Baixa up to Trindade)
CENTRAL_SPINE = {
    "lat_min": 41.1395,
    "lat_max": 41.1535,
    "lon_min": -8.6175,
    "lon_max": -8.6045,
}


def query_osm_nominatim(query: str, with_geojson: bool = False) -> Optional[dict]:
    """Queries OpenStreetMap Nominatim API for geocoding and GeoJSON geometry."""
    headers = {"User-Agent": "BikeSharingSystemResearch/1.0 (porto-gis-mapper; academic-sim)"}
    poly_flag = "&polygon_geojson=1" if with_geojson else ""
    url = f"https://nominatim.openstreetmap.org/search?q={urllib.parse.quote(query)}&format=json{poly_flag}&limit=1"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode())
        if data and len(data) > 0:
            return data[0]
    return None


def load_or_fetch_osm_geometries(refresh: bool = False) -> dict:
    """Loads cached OSM Nominatim geometries or fetches them live if missing/refresh=True."""
    if OSM_ZONES_CACHE_PATH.exists() and not refresh:
        print(f"[OSM] Loaded cached zone & boundary geometries from {OSM_ZONES_CACHE_PATH}")
        return json.loads(OSM_ZONES_CACHE_PATH.read_text(encoding="utf-8"))

    print("[OSM] Querying OpenStreetMap Nominatim for hubs, zone polygons, and Porto boundary...")
    hub_geoms = []
    for h in HUB_FEATURES:
        print(f"  Hub: '{h['query']}'...", end=" ", flush=True)
        resp = query_osm_nominatim(h["query"], with_geojson=False)
        if not resp:
            raise RuntimeError(f"OSM Nominatim query failed for hub {h['query']}")
        hub_geoms.append({
            "name": h["name"],
            "lat": float(resp["lat"]),
            "lon": float(resp["lon"]),
            "influence_km": h["influence_km"],
            "is_depot_anchor": h.get("is_depot_anchor", False),
        })
        print(f"OK ({float(resp['lat']):.5f}, {float(resp['lon']):.5f})")
        time.sleep(1.0)

    zone_geoms = []
    for feat in ZONE_FEATURES:
        print(f"  Zone: '{feat['query']}'...", end=" ", flush=True)
        resp = query_osm_nominatim(feat["query"], with_geojson=True)
        if not resp:
            raise RuntimeError(f"OSM Nominatim query failed for feature {feat['query']}")
        geojson = resp.get("geojson")
        zone_geoms.append({
            "name": feat["name"],
            "zone": feat["zone"],
            "lat": float(resp["lat"]),
            "lon": float(resp["lon"]),
            "geojson": geojson,
            "influence_km": feat.get("influence_km", 0.35),
        })
        print(f"OK ({geojson.get('type') if geojson else 'Point'})")
        time.sleep(1.0)

    print("  Land boundary: 'Município do Porto'...", end=" ", flush=True)
    resp = query_osm_nominatim("Município do Porto", with_geojson=True)
    if not resp or "geojson" not in resp:
        raise RuntimeError("OSM Nominatim query failed for Município do Porto boundary")
    land_polygons = [resp["geojson"]]
    print("OK")

    osm_bundle = {
        "hubs": hub_geoms,
        "zone_geometries": zone_geoms,
        "land_polygons": land_polygons,
    }
    OSM_ZONES_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    OSM_ZONES_CACHE_PATH.write_text(json.dumps(osm_bundle, ensure_ascii=False), encoding="utf-8")
    print(f"[OSM] Saved boundary cache to {OSM_ZONES_CACHE_PATH}")
    return osm_bundle


def point_in_polygon(x: float, y: float, poly: list) -> bool:
    """Ray-casting algorithm for point-in-polygon test."""
    n = len(poly)
    inside = False
    p1x, p1y = poly[0][0], poly[0][1]
    for i in range(n + 1):
        p2x, p2y = poly[i % n][0], poly[i % n][1]
        if y > min(p1y, p2y) and y <= max(p1y, p2y) and x <= max(p1x, p2x):
            xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x if p1y != p2y else p1x
            if p1x == p2x or x <= xinters:
                inside = not inside
        p1x, p1y = p2x, p2y
    return inside


def check_in_geojson(lon: float, lat: float, geojson: dict) -> bool:
    """Checks if (lon, lat) is inside a GeoJSON Polygon or MultiPolygon."""
    g_type = geojson.get("type")
    coords = geojson.get("coordinates", [])
    if g_type == "Polygon":
        return any(point_in_polygon(lon, lat, ring) for ring in coords)
    if g_type == "MultiPolygon":
        return any(point_in_polygon(lon, lat, ring) for poly in coords for ring in poly)
    return False


def build_zone_matrix(bounds: Tuple[float, float, float, float], osm_bundle: dict) -> List[List[str]]:
    """Classifies all GRID_WIDTH x GRID_HEIGHT cells and homogenizes 2x2 building blocks."""
    hubs = osm_bundle["hubs"]
    zone_geoms = osm_bundle["zone_geometries"]
    land_polygons = osm_bundle["land_polygons"]

    zone_matrix: List[List[str]] = []
    water_y_cutoff = int(round(0.30 * (GRID_HEIGHT - 1)))  # Douro valley strictly in south 30%
    marina_x_max = int(round(0.055 * (GRID_WIDTH - 1)))
    marina_y_min = int(round(0.20 * (GRID_HEIGHT - 1)))
    marina_y_max = int(round(0.26 * (GRID_HEIGHT - 1)))

    for gy in range(GRID_HEIGHT):
        row = []
        for gx in range(GRID_WIDTH):
            cell_lat, cell_lon = grid_to_latlon(gx, gy, bounds, GRID_WIDTH, GRID_HEIGHT)
            assigned = None

            # Priority 0: Water exclusion (Douro River in the south only)
            is_marina_curve = (gx <= marina_x_max) and (marina_y_min <= gy <= marina_y_max)
            if gy < water_y_cutoff:
                is_land = any(check_in_geojson(cell_lon, cell_lat, g) for g in land_polygons)
                if (not is_land) or is_marina_curve:
                    assigned = ZONE_WATER

            # Priority 1: Intermodal Transit Hubs
            if not assigned:
                for h in hubs:
                    if haversine_km(cell_lat, cell_lon, h["lat"], h["lon"]) <= h["influence_km"]:
                        assigned = ZONE_TRANSPORT_HUB
                        break

            # Priority 2: Central Spine Corridor (Baixa to Trindade)
            if not assigned:
                if (CENTRAL_SPINE["lat_min"] <= cell_lat <= CENTRAL_SPINE["lat_max"] and
                        CENTRAL_SPINE["lon_min"] <= cell_lon <= CENTRAL_SPINE["lon_max"]):
                    assigned = ZONE_CENTRAL

            # Priority 3 & 4: OSM Polygons and Influence Radii (University / Corporate)
            if not assigned:
                for feat in zone_geoms:
                    g = feat.get("geojson")
                    if g and g.get("type") in ("Polygon", "MultiPolygon") and check_in_geojson(cell_lon, cell_lat, g):
                        assigned = feat["zone"]
                        break
            if not assigned:
                for feat in zone_geoms:
                    if feat.get("influence_km", 0) > 0 and haversine_km(cell_lat, cell_lon, feat["lat"], feat["lon"]) <= feat["influence_km"]:
                        assigned = feat["zone"]
                        break

            row.append(assigned or ZONE_RESIDENTIAL)
        zone_matrix.append(row)

    # Homogenize 60x60 building blocks (2x2 interior cells) via majority vote
    num_blocks_x = GRID_WIDTH // ROAD_INTERVAL
    num_blocks_y = GRID_HEIGHT // ROAD_INTERVAL
    block_offsets = [(dx, dy) for dy in range(1, ROAD_INTERVAL) for dx in range(1, ROAD_INTERVAL)]

    for bx in range(num_blocks_x):
        for by in range(num_blocks_y):
            coords = [(ROAD_INTERVAL * bx + dx, ROAD_INTERVAL * by + dy) for dx, dy in block_offsets]
            zones = [zone_matrix[y][x] for x, y in coords]
            counts = Counter(zones)
            top_zone = counts.most_common(1)[0][0]
            if top_zone != ZONE_WATER:
                land_zones = [z for z in zones if z != ZONE_WATER]
                top_zone = Counter(land_zones).most_common(1)[0][0] if land_zones else ZONE_WATER
            for x, y in coords:
                zone_matrix[y][x] = top_zone

    # Ensure exactly 1 clean Transport Hub block for Trindade and 1 for São Bento
    for h in hubs:
        if h["name"] in ("Trindade", "São Bento"):
            hrx, hry = project_latlon_to_grid(h["lat"], h["lon"], bounds, GRID_WIDTH, GRID_HEIGHT)
            hbx = min(num_blocks_x - 1, max(0, int(hrx) // ROAD_INTERVAL))
            hby = min(num_blocks_y - 1, max(0, int(hry) // ROAD_INTERVAL))
            for dx, dy in block_offsets:
                zone_matrix[ROAD_INTERVAL * hby + dy][ROAD_INTERVAL * hbx + dx] = ZONE_TRANSPORT_HUB
            # Ensure adjacent Central blocks aren't leaked into Hub
            for nbx in range(max(0, hbx - 1), min(num_blocks_x, hbx + 2)):
                for nby in range(max(0, hby - 1), min(num_blocks_y, hby + 2)):
                    if (nbx, nby) == (hbx, hby):
                        continue
                    cx, cy = ROAD_INTERVAL * nbx + 1, ROAD_INTERVAL * nby + 1
                    if zone_matrix[cy][cx] == ZONE_TRANSPORT_HUB:
                        for dx, dy in block_offsets:
                            zone_matrix[ROAD_INTERVAL * nby + dy][ROAD_INTERVAL * nbx + dx] = ZONE_CENTRAL

    return zone_matrix


def infer_station_zone(x: int, y: int, zone_matrix: List[List[str]]) -> str:
    """Infers station functional zone from adjacent homogenized building blocks."""
    adj_zones = []
    for dx in (-1, 1):
        for dy in (-1, 1):
            nx, ny = x + dx, y + dy
            if 0 <= nx < GRID_WIDTH and 0 <= ny < GRID_HEIGHT:
                z = zone_matrix[ny][nx]
                if z != ZONE_WATER:
                    adj_zones.append(z)
    if not adj_zones:
        return zone_matrix[y][x]
    # Priority if anchored right next to a Transport Hub block
    if ZONE_TRANSPORT_HUB in adj_zones:
        return ZONE_TRANSPORT_HUB
    return Counter(adj_zones).most_common(1)[0][0]


def cluster_porto_stations(
    bounds: Tuple[float, float, float, float],
    zone_matrix: List[List[str]],
    lisbon_cal: dict,
    osm_bundle: dict,
) -> Tuple[List[dict], List[int]]:
    """
    Clusters Porto's in-bounds real parking spots (`data/e-scooters&bikes_porto.json`)
    into N stations (from Lisbon GIRA calibration), assigning intersection locations,
    scaled dock capacities, and uniform initial occupancy.
    """
    porto_spots = json.loads(PORTO_PARKING_DATASET_PATH.read_text(encoding="utf-8"))
    n_target = lisbon_cal["n_stations"]
    init_occ_pct = lisbon_cal["initial_occupancy_pct"]
    dock_min = lisbon_cal["dock_min"]
    dock_max = lisbon_cal["dock_max"]
    dock_mean = lisbon_cal["dock_mean"]

    x_min, x_max, y_min, y_max = bounds
    clusters = []
    for sp in porto_spots:
        lon, lat = sp["location"]["value"]["coordinates"]
        rx, ry = project_latlon_to_grid(lat, lon, bounds, GRID_WIDTH, GRID_HEIGHT)
        if 0.0 <= rx <= GRID_WIDTH - 1 and 0.0 <= ry <= GRID_HEIGHT - 1:
            gx, gy = min(GRID_WIDTH - 1, max(0, round(rx))), min(GRID_HEIGHT - 1, max(0, round(ry)))
            if zone_matrix[gy][gx] == ZONE_WATER:
                continue
            cap = int(sp.get("totalSpotNumber", {}).get("value") or 12)
            clusters.append({
                "spots": [{
                    "name": sp.get("description", {}).get("value") or "Porto Station",
                    "address": sp.get("address", {}).get("value", {}).get("streetAddress") or "",
                    "lat": lat,
                    "lon": lon,
                    "rx": rx,
                    "ry": ry,
                    "cap": cap,
                }],
                "rx": rx,
                "ry": ry,
                "cap": cap,
            })

    total_in_bounds = len(clusters)
    print(f"[Clustering] Clustering {total_in_bounds} in-bounds Porto spots -> N={n_target} stations...")

    # Capacity-weighted Agglomerative Clustering until N clusters remain
    while len(clusters) > n_target:
        best_i, best_j, best_d2 = 0, 1, float("inf")
        for i in range(len(clusters)):
            ci = clusters[i]
            for j in range(i + 1, len(clusters)):
                cj = clusters[j]
                d2 = (ci["rx"] - cj["rx"]) ** 2 + (ci["ry"] - cj["ry"]) ** 2
                if d2 < best_d2:
                    best_d2, best_i, best_j = d2, i, j
        ci, cj = clusters[best_i], clusters[best_j]
        tot_cap = ci["cap"] + cj["cap"]
        clusters[best_i] = {
            "spots": ci["spots"] + cj["spots"],
            "rx": (ci["rx"] * ci["cap"] + cj["rx"] * cj["cap"]) / tot_cap,
            "ry": (ci["ry"] * ci["cap"] + cj["ry"] * cj["cap"]) / tot_cap,
            "cap": tot_cap,
        }
        clusters.pop(best_j)

    # Valid land road intersections (cannot be inside WATER)
    land_intersections = [
        (ix, iy)
        for ix in range(0, GRID_WIDTH, ROAD_INTERVAL)
        for iy in range(0, GRID_HEIGHT, ROAD_INTERVAL)
        if zone_matrix[iy][ix] != ZONE_WATER
    ]

    raw_total_cap = sum(c["cap"] for c in clusters)
    dock_scale = (n_target * dock_mean) / raw_total_cap

    # Snap highest-capacity clusters first for collision-free placement
    clusters.sort(key=lambda c: c["cap"], reverse=True)
    occupied: set[Tuple[int, int]] = set()
    stations = []

    for idx, c in enumerate(clusters):
        avail = [inter for inter in land_intersections if inter not in occupied]
        best_inter = min(avail, key=lambda inter: (inter[0] - c["rx"]) ** 2 + (inter[1] - c["ry"]) ** 2)
        occupied.add(best_inter)

        rep = max(c["spots"], key=lambda s: (s["cap"], -((s["rx"] - c["rx"]) ** 2 + (s["ry"] - c["ry"]) ** 2)))
        scaled_cap = int(round(c["cap"] * dock_scale))
        capacity = max(dock_min, min(dock_max, scaled_cap))
        initial_bikes = int(round(capacity * init_occ_pct / 100.0))
        gps_lat, gps_lon = grid_to_latlon(best_inter[0], best_inter[1], bounds, GRID_WIDTH, GRID_HEIGHT)

        label = rep["name"] if len(c["spots"]) == 1 else f"{rep['name']} (+{len(c['spots']) - 1})"
        stations.append({
            "id": idx,
            "name": label,
            "x": best_inter[0],
            "y": best_inter[1],
            "zone": infer_station_zone(best_inter[0], best_inter[1], zone_matrix),
            "capacity": capacity,
            "initial_bikes": initial_bikes,
            "initial_occupancy_pct": round(initial_bikes / capacity * 100.0, 1),
            "raw_cluster_spots": len(c["spots"]),
            "raw_cluster_capacity": c["cap"],
            "gps_lat": round(gps_lat, 6),
            "gps_lon": round(gps_lon, 6),
            "raw_grid_x": round(c["rx"], 2),
            "raw_grid_y": round(c["ry"], 2),
            "address": rep["address"],
            "is_depot": False,
        })

    # Assign Central Van Depot to station closest to OSM-geocoded Trindade hub anchor
    depot_anchor = next(h for h in osm_bundle["hubs"] if h.get("is_depot_anchor"))
    ax_grid, ay_grid = project_latlon_to_grid(depot_anchor["lat"], depot_anchor["lon"], bounds, GRID_WIDTH, GRID_HEIGHT)
    depot_station = min(stations, key=lambda s: (s["x"] - ax_grid) ** 2 + (s["y"] - ay_grid) ** 2)
    depot_station["is_depot"] = True
    depot_station["zone"] = ZONE_TRANSPORT_HUB
    depot_pos = [depot_station["x"], depot_station["y"]]

    return stations, depot_pos


def build_gis_data(refresh_osm: bool = False) -> dict:
    bounds = get_mercator_bounds(PORTO_CENTER_LAT, PORTO_CENTER_LON, SIDE_METERS)
    x_min, x_max, y_min, y_max = bounds
    lat_min, lon_min = mercator_to_latlon(x_min, y_min)
    lat_max, lon_max = mercator_to_latlon(x_max, y_max)

    print("=" * 72)
    print(f"Building Porto GIS Cache ({GRID_WIDTH}x{GRID_HEIGHT}, 60x60 blocks @ {SIDE_METERS/60:.0f}m/block)")
    print("=" * 72)

    lisbon_cal = compute_lisbon_calibration()
    print(
        f"[Lisbon Ref] N={lisbon_cal['n_stations']} stations | "
        f"Init Occupancy={lisbon_cal['initial_occupancy_pct']:.1f}% | "
        f"Dock Range=[{lisbon_cal['dock_min']}, {lisbon_cal['dock_max']}] (mean {lisbon_cal['dock_mean']:.1f})"
    )

    osm_bundle = load_or_fetch_osm_geometries(refresh=refresh_osm)
    zone_matrix = build_zone_matrix(bounds, osm_bundle)
    stations, depot_pos = cluster_porto_stations(bounds, zone_matrix, lisbon_cal, osm_bundle)

    zone_counts = Counter(z for row in zone_matrix for z in row)
    total_docks = sum(s["capacity"] for s in stations)
    total_bikes = sum(s["initial_bikes"] for s in stations)

    print(f"[Stations] Total={len(stations)} | Total Docks={total_docks} | Initial Bikes={total_bikes} ({total_bikes/total_docks*100:.1f}%)")
    print(f"[Depot] Anchored at station #{next(s['id'] for s in stations if s['is_depot'])}: {depot_pos}")

    return {
        "metadata": {
            "source": "OSM Nominatim Zones + Lisbon GIRA Calibration + Porto Municipal Parking Clustering",
            "grid_width": GRID_WIDTH,
            "grid_height": GRID_HEIGHT,
            "road_interval": ROAD_INTERVAL,
            "block_size": BLOCK_SIZE,
            "side_meters": SIDE_METERS,
            "center_latlon": [PORTO_CENTER_LAT, PORTO_CENTER_LON],
            "lat_bounds": [lat_min, lat_max],
            "lon_bounds": [lon_min, lon_max],
            "depot_pos": depot_pos,
            "total_stations": len(stations),
            "total_docks": total_docks,
            "total_initial_bikes": total_bikes,
            "target_initial_occupancy_pct": lisbon_cal["initial_occupancy_pct"],
            "lisbon_calibration": lisbon_cal,
            "zone_counts": dict(zone_counts),
        },
        "zone_colors": ZONE_COLORS,
        "stations": stations,
        "zone_matrix": zone_matrix,
    }


def main():
    parser = argparse.ArgumentParser(description="Build 181x181 Porto GIS & Station Cache.")
    parser.add_argument("--refresh-osm", action="store_true", help="Re-query OSM Nominatim API instead of using local cache.")
    args = parser.parse_args()

    gis_data = build_gis_data(refresh_osm=args.refresh_osm)
    GIS_CACHE_PATH.write_text(json.dumps(gis_data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[Success] Saved {GIS_CACHE_PATH} with {len(gis_data['stations'])} stations!")


if __name__ == "__main__":
    main()
