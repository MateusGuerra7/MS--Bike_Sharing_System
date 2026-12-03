"""
geo_utils.py - Shared 1:1 Web Mercator projection and spatial distance utilities.
"""

import math
from typing import Tuple

EARTH_RADIUS_M = 6378137.0


def latlon_to_mercator(lat: float, lon: float) -> Tuple[float, float]:
    """Projects WGS84 (lat, lon) to Web Mercator (x, y) meters."""
    x = EARTH_RADIUS_M * math.radians(lon)
    y = EARTH_RADIUS_M * math.log(math.tan(math.pi / 4.0 + math.radians(lat) / 2.0))
    return x, y


def mercator_to_latlon(x: float, y: float) -> Tuple[float, float]:
    """Converts Web Mercator (x, y) meters back to WGS84 (lat, lon)."""
    lon = math.degrees(x / EARTH_RADIUS_M)
    lat = math.degrees(2.0 * math.atan(math.exp(y / EARTH_RADIUS_M)) - math.pi / 2.0)
    return lat, lon


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Computes great-circle distance in kilometers between two GPS points."""
    r_km = EARTH_RADIUS_M / 1000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * r_km * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def get_mercator_bounds(center_lat: float, center_lon: float, side_meters: float) -> Tuple[float, float, float, float]:
    """Returns (x_min, x_max, y_min, y_max) in Web Mercator meters for a square bounding box."""
    cx, cy = latlon_to_mercator(center_lat, center_lon)
    half = side_meters / 2.0
    return cx - half, cx + half, cy - half, cy + half


def project_latlon_to_grid(
    lat: float,
    lon: float,
    bounds: Tuple[float, float, float, float],
    grid_width: int,
    grid_height: int,
) -> Tuple[float, float]:
    """Projects (lat, lon) onto continuous grid coordinates [0, width-1] x [0, height-1]."""
    x_min, x_max, y_min, y_max = bounds
    mx, my = latlon_to_mercator(lat, lon)
    raw_x = ((mx - x_min) / (x_max - x_min)) * (grid_width - 1)
    raw_y = ((my - y_min) / (y_max - y_min)) * (grid_height - 1)
    return raw_x, raw_y


def grid_to_latlon(
    gx: float,
    gy: float,
    bounds: Tuple[float, float, float, float],
    grid_width: int,
    grid_height: int,
) -> Tuple[float, float]:
    """Converts grid coordinates back to WGS84 (lat, lon)."""
    x_min, x_max, y_min, y_max = bounds
    mx = x_min + (gx / (grid_width - 1)) * (x_max - x_min)
    my = y_min + (gy / (grid_height - 1)) * (y_max - y_min)
    return mercator_to_latlon(mx, my)
