from pathlib import Path
from state import PersonState

# --- Repository Paths ---------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent
DATA_DIR = ROOT_DIR / "data"
GIRA_DATASET_PATH = DATA_DIR / "gira_lisbon_calibration.json"
PORTO_PARKING_DATASET_PATH = DATA_DIR / "e-scooters&bikes_porto.json"
OSM_ZONES_CACHE_PATH = DATA_DIR / "porto_osm_geometries.json"
GIS_CACHE_PATH = ROOT_DIR / "porto_gis_cache.json"
BASEMAP_PATH = ROOT_DIR / "porto_basemap.png"
GIRA_XLSX_PATH = ROOT_DIR / "estacoes-gira-1-trimestre-2023.xlsx"

# --- Spatial Grid & Real-World Metric Scale (60x60 blocks, 140 m/block) -------
GRID_WIDTH = 181
GRID_HEIGHT = 181
ROAD_INTERVAL = 3       # Road corridors along x % 3 == 0 or y % 3 == 0
CELLS_PER_BLOCK = ROAD_INTERVAL
BLOCK_SIZE = 2          # 2x2 cell interior blocks (60 x 60 = 3,600 city blocks)
SIDE_METERS = 8400.0    # 8.4 km x 8.4 km 1:1 Web Mercator metric square
CELL_METERS = SIDE_METERS / (GRID_WIDTH - 1)   # ~46.67 m per grid cell
BLOCK_METERS = CELL_METERS * ROAD_INTERVAL     # 140.0 m per city block (real scale)

PORTO_CENTER_LAT = 41.1605
PORTO_CENTER_LON = -8.6160

# --- Urban Zone Identifiers (5 functional categories + water/river) -----------
ZONE_RESIDENTIAL = "RESIDENTIAL"
ZONE_CENTRAL = "CENTRAL"
ZONE_UNIVERSITY = "UNIVERSITY"
ZONE_TRANSPORT_HUB = "TRANSPORT_HUB"
ZONE_BUSINESS_OFFICE = "BUSINESS_OFFICE"
ZONE_WATER = "WATER"

ZONE_NAMES = [
    ZONE_RESIDENTIAL,
    ZONE_CENTRAL,
    ZONE_UNIVERSITY,
    ZONE_TRANSPORT_HUB,
    ZONE_BUSINESS_OFFICE,
    ZONE_WATER,
]

# --- Agent Kinematics (cells per 1-minute tick) -------------------------------
# 1 cell = 46.67 m; 1 block = 3 cells = 140 m
#fazer distribuiçoes?
WALKING_SPEED = 2       # 2 cells/min  (2/3 block/min = 93.3 m/min ~ 5.6 km/h)
CYCLING_SPEED = 6       # 6 cells/min  (2 blocks/min   = 280.0 m/min ~ 16.8 km/h)
VAN_SPEED = 12          # 12 cells/min (4 blocks/min   = 560.0 m/min ~ 33.6 km/h)
RIDING_STATES = (PersonState.RIDING, PersonState.REROUTING_RIDING)

# --- Mobility, Battery & Operational Parameters -------------------------------
MAX_WALK_BLOCKS = 4     # 4 blocks = 12 cells = 560 m (~6 min max access walk)
MAX_DETOUR_BLOCKS = 4   # 4 blocks = 12 cells = 560 m (~2 min max detour ride)
BATTERY_CONSUMPTION_RATE = 1.0 / ROAD_INTERVAL   # 1.0% SoC per 140 m block (~0.333%/cell)
BATTERY_RECHARGE_RATE = 0.5                      # +0.5% SoC per minute docked
MIN_OPERATIONAL_SOC = 20.0
PATIENCE_THRESHOLD = 5

SHIFT_TICKS = 720       # 07:00 to 19:00 (1 tick = 1 min)
NUM_VANS = 2
VAN_CAPACITY = 18
MAX_BUDGET_EUR = 180.0
VAN_COST_PER_BLOCK = 0.15   # 0.15 EUR / 140 m block (0.05 EUR / cell)
HANDLING_COST_EUR = 0.12
INCENTIVE_REWARD_EUR = 0.25
CHARGE_COST_PER_MIN_EUR = 0.006

MAX_INCENTIVE = 6.0         # em células (~280 m de caminhada compensada)
BETA = 0.7

# --- Incentive Policy ---------------------------------------------------------
# Fluxo líquido esperado de bicicletas por zona e período, em [-1, 1]
# +1 = chegam muitas mais do que saem (enche); -1 = saem muitas mais do que chegam (esvazia)
NET_FLOW = {
    #                   manhã 7-10  meio-dia 10-16  tarde 16-19
    ZONE_RESIDENTIAL:     (-0.8,        0.0,          +0.8),
    ZONE_CENTRAL:         (+0.6,        0.1,          -0.6),
    ZONE_UNIVERSITY:      (+0.8,        0.0,          -0.6),
    ZONE_TRANSPORT_HUB:   (-0.5,        0.0,          +0.5),
    ZONE_BUSINESS_OFFICE: (+0.9,        0.0,          -0.9),
}
W_EXPECTED = 0.7            # peso da zona/hora
W_CURRENT = 0.3             # peso do estado atual (fill ratio)
INCENTIVE_DEADZONE = 0.15   # |score| abaixo disto -> sem incentivo

