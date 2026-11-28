from colors import BLACK, GREEN, RED
from state import PersonState
# --- Grid / map -------------------------------------------------------------
GRID_WIDTH = 37
GRID_HEIGHT = 37
ROAD_INTERVAL = 4
BLOCK_SIZE = 3

#fazer distribuiçoes?
CYCLING_SPEED = 1                          
WALKING_SPEED = 1/3  
VAN_SPEED = 2
BATTERY_CONSUMPTION_RATE = 1
CELLS_PER_BLOCK = 3 
RIDING_STATES = (PersonState.RIDING, PersonState.REROUTING_RIDING)

#colors
STATE_COLORS = {
    PersonState.IDLE_UNSPAWNED: BLACK,
    PersonState.WALKING_TO_ORIGIN: BLACK,
    PersonState.WAITING_AT_STATION: BLACK,
    PersonState.RIDING: GREEN,
    PersonState.REROUTING_RIDING: BLACK,
    PersonState.SATISFIED: GREEN, 
    PersonState.BALKED : RED,
    PersonState.BALKED_FULL_DOCK: RED,
}
