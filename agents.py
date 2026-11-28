import mesa  # Mesa 3.x
from dataclasses import dataclass
from constants import WALKING_SPEED, CYCLING_SPEED, VAN_SPEED, BATTERY_CONSUMPTION_RATE, CELLS_PER_BLOCK, RIDING_STATES, STATE_COLORS
from state import PersonState, StationState

<<<<<<< HEAD
=======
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

GREY, GREEN, RED = "#888888", "#2ca02c", "#d62728" #provosorio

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
         
>>>>>>> main
class BikeStation(mesa.Agent):
    def __init__(self, model, zone_type, capacity, occupied_docks):
        super().__init__(model)
        self.capacity = capacity
        self.zone_type = zone_type
        self.occupied_docks = occupied_docks #passar para list e currentoad ser len(list)

    @property
    def free_docks(self):
        return self.capacity - self.occupied_docks

    @property
    def state(self):
        return StationState.FULL if self.occupied_docks == self.capacity else StationState.AVAILABLE

    @property
    def fill_ratio(self):
        return self.occupied_docks / self.capacity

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

    def use(self, distance):
        self.battery = max(0.0, self.battery - distance * BATTERY_CONSUMPTION_RATE)


class RebalancingVans(mesa.Agent):
    def __init__(self, model, max_capacity, current_load):
        super().__init__(model)
        self.max_capacity = max_capacity
        self.current_load = current_load  #passar para list e currentoad ser len(list)?

    @property
    def free_space(self):
        return self.max_capacity - self.current_load

    def pick_up(self, station, n):
        n = min(n, self.free_space, station.occupied_docks)
        station.occupied_docks -= n
        self.current_load += n
        return n

    def drop_off(self, station, n):
        n = min(n, self.current_load, station.free_docks)
        station.occupied_docks += n
        self.current_load -= n
        return n

        #policy rebalancing
        #step

class Person(mesa.Agent):
    def __init__(self, model, dest, o_station, d_station, patience_threshold):
        super().__init__(model)
        self.dest = model.grid.snap_to_road(dest)
        self.o_station = o_station
        self.d_station = d_station
        self.patience_threshold = patience_threshold
<<<<<<< HEAD
        self.walking_distance = 0
=======
        self.walking_distance = 0.0
        self.excess_access_walk = 0.0
        self.involuntary_detour_bike = 0.0
>>>>>>> main
        self.waiting_time = 0
        self.state = PersonState.IDLE_UNSPAWNED 
        self.progress = 0

    @property
    def color(self): 
        return STATE_COLORS[self.state]

    @property
    def target(self):
        return {
            PersonState.WALKING_TO_ORIGIN: self.o_station.pos,
            PersonState.RIDING: self.d_station.pos,
            PersonState.REROUTING_RIDING: self.d_station.pos, 
            PersonState.WAITING_AT_STATION: self.o_station.pos,
            PersonState.BALKED: self.dest,
            PersonState.BALKED_FULL_DOCK: self.dest,
            PersonState.SATISFIED: self.dest,
        }.get(self.state)

    @property
    def speed(self):
        return CYCLING_SPEED if self.state in RIDING_STATES else WALKING_SPEED

    def move(self):
        self.progress += self.speed * CELLS_PER_BLOCK
        while self.progress >= 1 and self.pos != self.target:
            self.model.grid.move_agent(self, self.model.next_cell(self.pos, self.target))
            self.progress -= 1          
            if self.state not in RIDING_STATES:
                self.walking_distance += 1
        if self.pos == self.target:
            self.progress = 0
            return True
        return False
      
    def step(self):
        match self.state:
            case PersonState.IDLE_UNSPAWNED:
                #ver se origem e destination estao livres?
                self.state = PersonState.WALKING_TO_ORIGIN 
            case PersonState.WALKING_TO_ORIGIN:
                if self.move():
                    self.state = PersonState.RIDING if self.o_station.take_bike() else PersonState.WAITING_AT_STATION       
            case PersonState.WAITING_AT_STATION:
                if self.o_station.take_bike():
                    self.state = PersonState.RIDING
                else:
                    self.waiting_time += 1
                    if self.waiting_time >= self.patience_threshold:
                        self.state = PersonState.BALKED
            case PersonState.RIDING: #falta func recompensa
                if self.move():
                    if self.d_station.return_bike():
                        self.state = PersonState.SATISFIED
                    else:
                        self.d_station = self.model.nearest_station(self.dest, lambda s: s.free_docks > 0) #imporvisado por agr
                        if self.d_station is None:
                            self.state = PersonState.BALED_FULL_DOCK
                        else:
                            self.state = PersonState.REROUTING_RIDING
            case PersonState.REROUTING_RIDING:
                if self.move():
                    if self.d_station.return_bike():
                        if self.waiting_time >= self.patience_threshold: #confirmar se fazemos assim ou duas thresholds
                            self.state = PersonState.BALKED_FULL_DOCK
                        else:
                            self.state = PersonState.SATISFIED
                    else:
                        self.waiting_time += 1
            case PersonState.SATISFIED:             
                if self.move():
                    self.model.total_waiting_time += self.waiting_time
                    self.remove()      
            case PersonState.BALKED_FULL_DOCK:
                self.waiting_time += 1
                if self.d_station.return_bike():
                    self.state = PersonState.BALKED
            case PersonState.BALKED:
                if self.move():
                    self.model.total_waiting_time += self.waiting_time
                    self.model.balked +=1
                    self.remove()  
