import mesa  # Mesa 3.x
import numpy as np
from dataclasses import dataclass
from colors import STATE_COLORS
from constants import (
    BATTERY_CONSUMPTION_RATE,
    CYCLING_SPEED,
    PATIENCE_MAX_MIN,
    PATIENCE_MEDIAN_MIN,
    PATIENCE_MIN_MIN,
    PATIENCE_SIGMA,
    RIDING_STATES,
    VAN_CAPACITY,
    VAN_SPEED,
    WALK_MAX_CELLS,
    WALK_MEDIAN_CELLS,
    WALK_MIN_CELLS,
    WALK_SIGMA,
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
    @staticmethod
    def sample_max_walk(rng):
        """Distância máxima (células, por lado) que uma pessoa aceita andar: lognormal truncada."""
        d = rng.lognormal(mean=np.log(WALK_MEDIAN_CELLS), sigma=WALK_SIGMA)
        return int(np.clip(round(d), WALK_MIN_CELLS, WALK_MAX_CELLS))

    @staticmethod
    def sample_patience(rng):
        """Minutos que uma pessoa aceita esperar (bicicleta ou doca): lognormal truncada."""
        t = rng.lognormal(mean=np.log(PATIENCE_MEDIAN_MIN), sigma=PATIENCE_SIGMA)
        return int(np.clip(round(t), PATIENCE_MIN_MIN, PATIENCE_MAX_MIN))

    def __init__(self, model, origin, dest, max_walking_distance=None, max_waiting_time=None):
        super().__init__(model)
        self.origin = model.grid.snap_to_road(origin)
        self.dest = model.grid.snap_to_road(dest)

        # tolerâncias individuais (sorteadas se não forem dadas)
        if max_walking_distance is None:
            max_walking_distance = self.sample_max_walk(model.rng)
        self.max_walking_distance = max_walking_distance #para cada lado, mas devia ser total
        if max_waiting_time is None:
            max_waiting_time = self.sample_patience(model.rng)
        self.max_waiting_time = max_waiting_time

        # origem: mais próxima com bicicletas; se a mais próxima está vazia, passa à seguinte
        # excess_walk: células a mais que esta pessoa anda (origem vazia + reroute no destino);
        # só é somado às métricas do modelo no fim da viagem
        self.o_station, self.excess_walk = model.pick_station(
            self.origin, self.max_walking_distance, ok=lambda s: s.occupied_docks > 0)
        # destino: mais próxima (se estiver cheia à chegada, o reroute trata disso no step)
        self.d_station, _ = model.pick_station(self.dest, self.max_walking_distance)

        self.walking_distance = 0
        self.waiting_time = 0
        self.state = PersonState.IDLE_UNSPAWNED
        self.progress = 0

    @property
    def has_stations(self):
        """False se não há estação com bicicletas perto da origem, ou nenhuma perto do destino."""
        return self.o_station is not None and self.d_station is not None

    @property
    def is_viable(self):
        """A viagem faz sentido: há estações e origem/destino não são a mesma estação."""
        return self.has_stations and self.o_station is not self.d_station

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
                        alt_dock, excess = self.model.pick_station(
                            self.dest, self.max_walking_distance, ok=lambda s: s.free_docks > 0)
                        if alt_dock is not None:
                            self.excess_walk += excess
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
                    self.model.excess_walk += self.excess_walk
                    if self.state == PersonState.BALKED:
                        self.model.balked += 1
                    self.remove()      