"""
colors.py - Centralized color palette for urban zones, road network, map UI, and agents.
"""

from constants import (
    ZONE_BUSINESS_OFFICE,
    ZONE_CENTRAL,
    ZONE_RESIDENTIAL,
    ZONE_TRANSPORT_HUB,
    ZONE_UNIVERSITY,
    ZONE_WATER,
)
from state import PersonState

# --- Urban Zone Colors --------------------------------------------------------
ZONE_COLORS = {
    ZONE_RESIDENTIAL: "#a8d5a2",       # Soft green (residential belts)
    ZONE_CENTRAL: "#f4c76b",           # Warm amber (Central core: Aliados to Trindade)
    ZONE_UNIVERSITY: "#729fcf",        # Sky blue (Asprela & Campo Alegre)
    ZONE_TRANSPORT_HUB: "#b072cf",     # Intermodal purple (Trindade, Campanhã, São Bento, Casa da Música)
    ZONE_BUSINESS_OFFICE: "#e08244",   # Terracotta orange (Boavista, ZIP Ramalde)
    ZONE_WATER: "#4a90e2",             # River blue (solid mode fallback; 0 alpha on basemap)
}

# --- Road Network & Map Marker Colors -----------------------------------------
COLOR_ROAD = "#e0e0e0"
COLOR_INTERSECTION = "#9e9e9e"
COLOR_GRID_LINE = "#999999"

COLOR_STATION = "#0277bd"
COLOR_STATION_HOVER = "#0284c7"
COLOR_DEPOT = "#d32f2f"
COLOR_DEPOT_HOVER = "#b91c1c"

# --- Tooltip Colors -----------------------------------------------------------
COLOR_TOOLTIP_BG = "#ffffff"
COLOR_TOOLTIP_STROKE = "#cbd5e1"
COLOR_TOOLTIP_DEPOT_STROKE = "#fca5a5"
COLOR_TOOLTIP_TEXT = "#334155"
COLOR_TOOLTIP_DEPOT_TEXT = "#991b1b"

# --- Agent State Colors -------------------------------------------------------
BLACK = "#000000"
GREY = "#888888"
GREEN = "#2ca02c"
RED = "#d62728"

STATE_COLORS = {
    PersonState.IDLE_UNSPAWNED: BLACK,
    PersonState.WALKING_TO_ORIGIN: BLACK,
    PersonState.WAITING_AT_STATION: BLACK,
    PersonState.RIDING: GREEN,
    PersonState.REROUTING_RIDING: BLACK,
    PersonState.SATISFIED: GREEN,
    PersonState.BALKED: RED,
    PersonState.WAITING_DOCK: RED,
}
