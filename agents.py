import mesa  # Mesa 3.x
from dataclasses import dataclass
from enum import Enum, auto
from colors import GREEN, GREY, RED
from constants import (
    BATTERY_CONSUMPTION_RATE,
    CYCLING_SPEED,
    VAN_CAPACITY,
    VAN_SPEED,
    WALKING_SPEED,
)

class StationState(Enum):
    FULL = auto()   
    AVAILABLE = auto()             

class PersonState(Enum):
    WAITING_TO_START = auto()
    WALKING_TO_ORIGIN = auto()   
    WAITING_AT_STATION = auto()             
    RIDING = auto()        
    REROUTING_BIKING = auto()
    WALKING_TO_DEST = auto()      
    BALKED = auto()     

#provosorio
STATE_COLORS = {
    PersonState.WAITING_TO_START: GREY,
    PersonState.WALKING_TO_ORIGIN: GREY,
    PersonState.WAITING_AT_STATION: GREY,
    PersonState.RIDING: GREEN,
    PersonState.REROUTING_BIKING: GREEN,
    PersonState.WALKING_TO_DEST: GREEN,
    PersonState.BALKED: RED,
}
         
class BikeStation(mesa.Agent):
    def __init__(self, model, zone_type, capacity, occupied_docks, station_id=None, name="", is_depot=False):
        super().__init__(model)
        self.station_id = station_id
        self.name = name
        self.is_depot = is_depot
        self.capacity = capacity
        self.zone_type = zone_type
        self.occupied_docks = occupied_docks

    @property
    def free_docks(self):
        return self.capacity - self.occupied_docks

    @property
    def state(self):
        return StationState.FULL if self.occupied_docks == self.capacity else StationState.AVAILABLE

    @property
    def fill_ratio(self):
        return self.occupied_docks / self.capacity if self.capacity > 0 else 0.0

    def take_bike(self):
        if self.occupied_docks > 0:
            self.occupied_docks -= 1
            return True
        return False

    def return_bike(self):
        if self.free_docks > 0:
            self.occupied_docks += 1
            return True
        return False


class Bike(mesa.Agent):
    def __init__(self, model, battery):
        super().__init__(model)
        self.battery = battery

    def use(self, distance_cells):
        self.battery = max(0.0, self.battery - distance_cells * BATTERY_CONSUMPTION_RATE)


class RebalancingVans(mesa.Agent):
    def __init__(self, model, max_capacity=VAN_CAPACITY, current_load=0):
        super().__init__(model)
        self.max_capacity = max_capacity
        self.current_load = current_load
        self.speed = VAN_SPEED  # cells per minute (12 cells/min = 4 blocks/min ~ 33.6 km/h)

    @property
    def free_space(self):
        return self.max_capacity - self.current_load

    def pick_up(self, station, n): # Verificar diff para a func do André no PR
        moved = 0
        for _ in range(min(n, self.free_space)):
            if station.take_bike():
                self.current_load += 1
                moved += 1
            else:
                break
        return moved

    def drop_off(self, station, n): # Verificar diff para a func do André no PR
        moved = 0
        for _ in range(min(n, self.current_load)):
            if station.return_bike():
                self.current_load -= 1
                moved += 1
            else:
                break
        return moved

        #policy rebalancing
        #step

class Person(mesa.Agent):
    def __init__(self, model, origin, dest, o_station, d_station, patience_threshold, timer):
        super().__init__(model)
        self.origin = origin
        self.dest = dest
        self.o_station = o_station
        self.d_station = d_station
        self.patience_threshold = patience_threshold
        self.walking_distance = 0.0
        self.excess_access_walk = 0.0
        self.involuntary_detour_bike = 0.0
        self.waiting_time = 0
        self.state = PersonState.WAITING_TO_START #?
        self.timer = timer 

    @property
    def color(self): 
        return STATE_COLORS[self.state]

    @property
    def target(self):
        return {
            PersonState.WALKING_TO_ORIGIN: self.o_station.pos,
            PersonState.RIDING: self.d_station.pos,
            PersonState.REROUTING_BIKING: self.d_station.pos,
            PersonState.WALKING_TO_DEST: self.dest,
        }.get(self.state)

    @property
    def speed(self):
        return CYCLING_SPEED if self.state in (PersonState.RIDING, PersonState.REROUTING_BIKING) else WALKING_SPEED

    #refactor
    def _step(self, target):
        if self.pos != self.target:
            #self.model.grid.move_agent(self, self.model.next_cell(self.pos, self.target)) #nao usa speed
            return False
        return True
      
    def step(self):
        model = self.model
        match self.state:
            case PersonState.WAITING_TO_START:
                self.state = PersonState.WALKING_TO_ORIGIN #?
            case PersonState.WALKING_TO_ORIGIN:
                if self._step(self.target):
                    if self.o_station.take_bike():
                        self.state = PersonState.RIDING
                    else:        
                        self.state = PersonState.WAITING_AT_STATION             
            case PersonState.WAITING_AT_STATION:
                if self.o_station.take_bike():
                    self.state = PersonState.RIDING
                else:
                    #rerouting?
                    self.waiting_time += 1
                    if self.waiting_time >= self.patience_threshold:
                        self.state = PersonState.BALKED
                        #balked +=1
            case PersonState.RIDING:
                if self._step(self.target):
                    if self.d_station.return_bike():
                        self.state = PersonState.WALKING_TO_DEST
                    else:   
                        # Doca de destino cheia: muda para REROUTING_BIKING
                        self.state = PersonState.REROUTING_BIKING
            case PersonState.REROUTING_BIKING:
                if self._step(self.target):
                    if self.d_station.return_bike():
                        self.state = PersonState.WALKING_TO_DEST
                    else:
                        # Se a alternativa também estiver cheia
                        self.state = PersonState.BALKED
                        #balked +=1
            case PersonState.WALKING_TO_DEST:             
                if self._step(self.target):
                    self.remove()      
            case PersonState.BALKED:
                self.remove()  #?