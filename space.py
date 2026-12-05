"""
space.py - Grid, Zoning and Road Network (181x181 Porto: 60x60 city blocks @ 140m/block)
"""

from collections import deque
import json
import random
from typing import Dict, List, Optional, Set, Tuple
import numpy as np
from mesa.space import MultiGrid
from constants import (
    BLOCK_SIZE,
    GIS_CACHE_PATH,
    GRID_HEIGHT,
    GRID_WIDTH,
    ROAD_INTERVAL,
    ZONE_NAMES,
    ZONE_RESIDENTIAL,
    ZONE_WATER,
)
from colors import COLOR_ROAD, ZONE_COLORS

# Direct GIS Cache loading (pre-generated via scripts/build_porto_gis.py)
CACHE_PATH = GIS_CACHE_PATH
with open(CACHE_PATH, "r", encoding="utf-8") as _f:
    _GIS_CACHE = json.load(_f)

_CACHED_ZONE_MATRIX: List[List[str]] = _GIS_CACHE["zone_matrix"]
_CACHED_STATIONS: List[dict] = _GIS_CACHE["stations"]
_depot = _GIS_CACHE["metadata"]["depot_pos"]
_CACHED_DEPOT_POS: Tuple[int, int] = (_depot[0], _depot[1])


def is_road(x: int, y: int) -> bool:
    """Returns True if the coordinate lies on a road corridor."""
    return 0 <= x < GRID_WIDTH and 0 <= y < GRID_HEIGHT and ((x % ROAD_INTERVAL == 0) or (y % ROAD_INTERVAL == 0))


def is_intersection(x: int, y: int) -> bool:
    """Returns True if the coordinate is a road intersection (station / depot anchor)."""
    return 0 <= x < GRID_WIDTH and 0 <= y < GRID_HEIGHT and (x % ROAD_INTERVAL == 0) and (y % ROAD_INTERVAL == 0)


def is_block(x: int, y: int) -> bool:
    """Returns True if the coordinate is an interior building block parcel."""
    return 0 <= x < GRID_WIDTH and 0 <= y < GRID_HEIGHT and not is_road(x, y)


def get_zone_at(x: int, y: int) -> str:
    """Returns the urban zone directly from the GIS cache."""
    return _CACHED_ZONE_MATRIX[y][x]


class CityRoadGrid(MultiGrid):
    """Porto Spatial Road Network with 5 Real-World Calibrated Urban Zones."""

    def __init__(self, width: int = GRID_WIDTH, height: int = GRID_HEIGHT, torus: bool = False):
        super().__init__(width, height, torus)
        self.width = width
        self.height = height

        self.stations_metadata = _CACHED_STATIONS
        self.depot_pos = _CACHED_DEPOT_POS

        self.road_cells: Set[Tuple[int, int]] = set()
        self.intersection_cells: List[Tuple[int, int]] = []
        self.block_cells: Set[Tuple[int, int]] = set()

        self.zone_cells: Dict[str, List[Tuple[int, int]]] = {z: [] for z in ZONE_NAMES}

        self.zone_map = np.zeros((height, width), dtype=object)
        self.rgb_matrix = np.zeros((height, width, 3), dtype=np.float32)
        self.rgba_matrix = np.zeros((height, width, 4), dtype=np.float32)

        for y in range(height):
            for x in range(width):
                zone = get_zone_at(x, y)
                self.zone_map[y, x] = zone
                if zone in self.zone_cells:
                    self.zone_cells[zone].append((x, y))

                if zone == ZONE_WATER:
                    self.block_cells.add((x, y))
                    hex_col = ZONE_COLORS[ZONE_WATER]
                    alpha = 0.0  # 100% transparent on real map basemap
                elif is_road(x, y):
                    self.road_cells.add((x, y))
                    if is_intersection(x, y):
                        self.intersection_cells.append((x, y))
                    hex_col = COLOR_ROAD
                    alpha = 0.20
                else:
                    self.block_cells.add((x, y))
                    hex_col = ZONE_COLORS.get(zone, ZONE_COLORS[ZONE_RESIDENTIAL])
                    alpha = 0.35

                r = int(hex_col[1:3], 16) / 255.0
                g = int(hex_col[3:5], 16) / 255.0
                b = int(hex_col[5:7], 16) / 255.0

                self.rgb_matrix[y, x] = [r, g, b]
                self.rgba_matrix[y, x] = [r, g, b, alpha]

        self.intersection_cells.sort(key=lambda pos: (pos[1], pos[0]))

        # Road network adjacency graph (links adjacent cells along road corridors)
        self.road_adjacency: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
        for rx, ry in self.road_cells:
            neighbors = []
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = rx + dx, ry + dy
                if (nx, ny) in self.road_cells:
                    neighbors.append((nx, ny))
            self.road_adjacency[(rx, ry)] = neighbors

    # NOTE: Agent navigation and querying API
    def get_road_neighbors(self, pos: Tuple[int, int]) -> List[Tuple[int, int]]:
        """Returns valid adjacent road cells (4-connectivity, no diagonals)."""
        return self.road_adjacency.get(pos, [])

    def snap_to_road(self, pos: Tuple[int, int]) -> Tuple[int, int]:
        """Snaps any coordinate (e.g. commuter spawn inside a block) to the nearest land road cell."""
        x, y = pos
        if (x, y) in self.road_cells:
            return (x, y)

        rem_x, rem_y = x % ROAD_INTERVAL, y % ROAD_INTERVAL
        candidates = [
            (x - rem_x, y),
            (x + (ROAD_INTERVAL - rem_x), y),
            (x, y - rem_y),
            (x, y + (ROAD_INTERVAL - rem_y)),
        ]
        valid = [c for c in candidates if c in self.road_cells]
        if valid:
            return min(valid, key=lambda c: abs(c[0] - x) + abs(c[1] - y))
        return min(self.road_cells, key=lambda c: abs(c[0] - x) + abs(c[1] - y))

    def get_shortest_road_path(self, start: Tuple[int, int], target: Tuple[int, int]) -> List[Tuple[int, int]]:
        """BFS shortest path along road corridors (zero diagonal traversal)."""
        start_road = self.snap_to_road(start)
        target_road = self.snap_to_road(target)

        if start_road == target_road:
            return [start_road]

        queue = deque([start_road])
        came_from: Dict[Tuple[int, int], Optional[Tuple[int, int]]] = {start_road: None}

        while queue:
            current = queue.popleft()
            if current == target_road:
                break
            for neighbor in self.road_adjacency.get(current, []):
                if neighbor not in came_from:
                    came_from[neighbor] = current
                    queue.append(neighbor)

        if target_road not in came_from:
            return [start_road]

        path = []
        curr = target_road
        while curr is not None:
            path.append(curr)
            curr = came_from[curr]
        path.reverse()
        return path

    def get_manhattan_distance(self, a: Tuple[int, int], b: Tuple[int, int]) -> int:
        """Computes standard Manhattan distance (|x1 - x2| + |y1 - y2|)."""
        return abs(a[0] - b[0]) + abs(a[1] - b[1])

    def get_zone_spawn_cell(self, zone_name: str, rng=None) -> Tuple[int, int]:
        """Samples a random cell within the requested urban zone."""
        cells = self.zone_cells.get(zone_name, [])
        if not cells:
            raise ValueError(f"Unknown zone: {zone_name}")
        if rng is not None and hasattr(rng, "choice"):
            return rng.choice(cells)
        return random.choice(cells)
