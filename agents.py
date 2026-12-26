import mesa  # Mesa 3.x
from dataclasses import dataclass
from colors import STATE_COLORS
from constants import (
    BATTERY_CONSUMPTION_RATE,
    CYCLING_SPEED,
    INCENTIVE_DEADZONE,
    MAX_INCENTIVE,
    NET_FLOW,
    RIDING_STATES,
    VAN_CAPACITY,
    VAN_SPEED,
    W_CURRENT,
    W_EXPECTED,
    WALKING_SPEED,
)
from state import PersonState, StationState


class BikeStation(mesa.Agent):
    def __init__(self, model, zone_type, capacity, occupied_docks, station_id=None, name="", is_depot=False):
        super().__init__(model)
        self.station_id = station_id
        self.name = name
        self.is_depot = is_depot
        self.capacity = capacity
        self.zone_type = zone_type
        self.occupied_docks = occupied_docks
        self.incentive_pickup = 0.0    # aplica-se a quem levanta bicicleta aqui
        self.incentive_dropoff = 0.0   # aplica-se a quem deixa bicicleta aqui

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
    
    def update_incentives(self, hour):
        self.incentive_pickup  = self.calc_pickup(hour)
        self.incentive_dropoff = self.calc_dropoff(hour)

    @staticmethod
    def _period(hour):
        if hour < 10:
            return 0   # manhã
        if hour < 16:
            return 1   # meio-dia
        return 2       # tarde

    def _pressure(self, hour):
        """Score em [-1, 1]: >0 a estação enche (incentivar pickup), <0 esvazia (incentivar dropoff)."""
        expected = NET_FLOW.get(self.zone_type, (0.0, 0.0, 0.0))[self._period(hour)]
        current = 2 * self.fill_ratio - 1          # vazia = -1, meio = 0, cheia = +1
        s = W_EXPECTED * expected + W_CURRENT * current
        return 0.0 if abs(s) < INCENTIVE_DEADZONE else s

    def calc_pickup(self, hour):
        s = self._pressure(hour)
        if s <= 0 or self.occupied_docks == 0:     # não incentivar a levantar numa estação vazia
            return 0.0
        return MAX_INCENTIVE * s

    def calc_dropoff(self, hour):
        s = self._pressure(hour)
        if s >= 0 or self.free_docks == 0:         # não incentivar a deixar numa estação cheia
            return 0.0
        return MAX_INCENTIVE * -s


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
    def __init__(self, model, dest, o_station, d_station, max_waiting_time, max_walking_distance):
        super().__init__(model)
        self.dest = model.grid.snap_to_road(dest)
        self.o_station = o_station
        self.d_station = d_station
        self.walking_distance = 0
        self.max_walking_distance = max_walking_distance #para cada lado, mas devia ser total
        self.waiting_time = 0
        self.max_waiting_time = max_waiting_time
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
            PersonState.WAITING_DOCK: self.dest,
            PersonState.SATISFIED: self.dest,
        }.get(self.state)

    @property
    def speed(self):
        return CYCLING_SPEED if self.state in RIDING_STATES else WALKING_SPEED

    def move(self):
        self.progress += self.speed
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
                    if self.waiting_time >= self.max_waiting_time:
                        self.state = PersonState.BALKED
            case PersonState.RIDING: #falta func recompensa
                if self.move():
                    if self.d_station.return_bike():
                        self.state = PersonState.SATISFIED
                    else:
                        alt_dock = self.model.nearest_station(self.dest, lambda s: s.free_docks > 0 and self.model.path_distance(s.pos, self.dest) <= self.max_walking_distance) #imporvisado por agr
                        if alt_dock is not None:
                            self.d_station = alt_dock
                            self.state = PersonState.REROUTING_RIDING
                        else:
                            self.state = PersonState.WAITING_DOCK
            case PersonState.REROUTING_RIDING:
                if self.move():
                    if self.d_station.return_bike():
                        self.state = PersonState.SATISFIED
                    else:
                        self.state = PersonState.WAITING_DOCK
            case PersonState.WAITING_DOCK:
                self.waiting_time += 1
                if self.d_station.return_bike():
                    if self.waiting_time >= self.max_waiting_time: #confirmar se fazemos assim ou duas thresholds
                        self.state = PersonState.BALKED
                    else:
                        self.state = PersonState.SATISFIED
            case PersonState.SATISFIED | PersonState.BALKED:             
                if self.move():
                    self.model.total_waiting_time += self.waiting_time
                    if self.state == PersonState.BALKED:
                        self.model.balked += 1
                    self.remove()      