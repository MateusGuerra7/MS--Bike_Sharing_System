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
    VAN_CAPACITY,
    VAN_SPEED,
    WALK_MAX_CELLS,
    WALK_MEDIAN_CELLS,
    WALK_MIN_CELLS,
    WALK_SIGMA,
    WALKING_SPEED,
    BATTERY_RECHARGE_RATE,
    CHARGE_COST_PER_MIN_EUR,
    VAN_COST_PER_BLOCK,
    HANDLING_TICKS,
    HANDLING_COST_EUR,
    PersonState
)
from policies import target_bikes

class BikeStation(mesa.Agent):
    def __init__(self, model, zone_type, capacity, bikes, station_id=None, name="", is_depot=False):
        super().__init__(model)
        self.station_id = station_id
        self.name = name
        self.is_depot = is_depot
        self.capacity = capacity
        self.zone_type = zone_type
        self.bikes = bikes

    @property
    def occupied_docks(self):             
        return len(self.bikes)
    
    @property
    def free_docks(self):
        return self.capacity - len(self.bikes)

    @property
    def fill_ratio(self):
        return self.occupied_docks / self.capacity if self.capacity > 0 else 0.0

    def take_bike(self, distance_cells):
        for bike in self.bikes:
            if bike.can_reach(distance_cells):
                self.bikes.remove(bike)
                return bike
        return None

    def return_bike(self, bike):
        if self.free_docks > 0:
            self.bikes.append(bike)
            return True
        return False

    def step(self):
        for bike in self.bikes:
            if bike.battery < 100.0:
                self.model.budget += CHARGE_COST_PER_MIN_EUR
                bike.charge()

class Bike(mesa.Agent):
    def __init__(self, model, battery):
        super().__init__(model)
        self.battery = battery

    def use(self, distance_cells):
        self.battery = max(0.0, self.battery - distance_cells * BATTERY_CONSUMPTION_RATE)

    def can_reach(self, distance_cells): 
        required_soc = distance_cells * BATTERY_CONSUMPTION_RATE
        return self.battery >= required_soc

    def charge(self):
        self.battery = min(100.0, self.battery + BATTERY_RECHARGE_RATE)

class RebalancingVans(mesa.Agent):
    def __init__(self, model, max_capacity=VAN_CAPACITY):
        super().__init__(model)
        self.max_capacity = max_capacity
        self.bikes = []
        self.speed = VAN_SPEED  
        self.progress = 0
        self.action = None
        self.station = None
        self.remaining = None
        self.handling_time = 0

    @property
    def current_load(self):
        return len(self.bikes)

    @property
    def free_space(self):
        return self.max_capacity - self.current_load

    @property
    def idle(self):
        return self.action is None

    def pick_up(self, station, n):
        n = min(max(0, n), station.occupied_docks, self.free_space)
        picked = sorted(station.bikes, key=lambda b: b.battery, reverse=True)[:n]
        for bike in picked:
            station.bikes.remove(bike)
        self.bikes.extend(picked)
        return n

    def drop_off(self, station, n):
        n = min(max(0, n), len(self.bikes), station.free_docks)
        dropped_bikes = self.bikes[:n]
        del self.bikes[:n]
        station.bikes.extend(dropped_bikes)
        return n

    def go(self, station, action):
        self.station = station
        self.action = action

    def go_depot(self):
        self.go(None, "depot")

    @property
    def target(self):
        if self.action == "depot":
            return self.model.depot_pos
        if self.station is not None:
            return self.station.pos
        return None

    def amount(self):
        diff = target_bikes(self.station) - self.station.occupied_docks
        if diff > 0 and self.action != "load":
            return min(diff, self.current_load)
        if diff < 0 and self.action != "unload":
            return max(diff, -self.free_space)
        return 0
    
    def move(self):
        if self.target is None:
            return False
        
        self.progress += self.speed
        while self.progress >= 1 and self.pos != self.target:
            self.model.grid.move_agent(self, self.model.next_cell(self.pos, self.target))
            self.progress -= 1  
            self.model.budget += VAN_COST_PER_BLOCK / 3 
        arrived = self.pos == self.target
        if arrived:
            self.progress = 0

        return arrived

    def step(self):
        if self.action is None:
            return
        
        #Não chegou
        if not self.move():
            return

        # Chegou ao depósito
        if self.action == "depot":
            self.action = None
            return

        # Chegou à estação: determinar bicicletas a movimentar
        if self.remaining is None:
            self.remaining = self.amount()
            self.handling_time = 0

        self.handling_time += 1
        while self.remaining != 0 and self.handling_time >= HANDLING_TICKS:
            unload = self.remaining > 0
            moved = self.drop_off(self.station, 1) if unload else self.pick_up(self.station, 1)
            if not moved:         
                self.remaining = 0
                break
            self.remaining -= 1 if unload else -1
            self.handling_time -= HANDLING_TICKS
            self.model.budget += HANDLING_COST_EUR

        if self.remaining == 0:
            self.station, self.action, self.remaining = None, None, None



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
        self.bike = None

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
        return CYCLING_SPEED if self.bike is not None else WALKING_SPEED

    def distance_to(self, d_station):
        return self.model.path_distance(self.pos, d_station.pos) 

    def move(self):
        distance_cells = 0
        self.progress += self.speed
        while self.progress >= 1 and self.pos != self.target:
            self.model.grid.move_agent(self, self.model.next_cell(self.pos, self.target))
            self.progress -= 1  
            distance_cells += 1        
            if self.bike is None:
                self.walking_distance += 1
        arrived = self.pos == self.target
        if arrived:
            self.progress = 0

        return arrived, distance_cells
        
    def step(self):
        match self.state:
            case PersonState.IDLE_UNSPAWNED:         
                self.state = PersonState.WALKING_TO_ORIGIN 
            case PersonState.WALKING_TO_ORIGIN:
                arrived, _ = self.move()
                if arrived:
                    bike = self.o_station.take_bike(self.distance_to(self.d_station)) 
                    if bike is not None:
                        self.bike = bike
                        self.state = PersonState.RIDING
                    else:
                        self.state = PersonState.WAITING_AT_STATION
            case PersonState.WAITING_AT_STATION:
                bike = self.o_station.take_bike(self.distance_to(self.d_station))
                if bike is not None: 
                    self.bike = bike
                    self.state = PersonState.RIDING
                else:
                    self.waiting_time += 1
                    if self.waiting_time >= self.max_waiting_time:
                        self.model.origin_balks += 1
                        self.state = PersonState.BALKED
            case PersonState.RIDING: 
                arrived, distance_cells = self.move()
                self.bike.use(distance_cells)
                if arrived:
                    if self.d_station.return_bike(self.bike):
                        self.bike = None
                        self.state = PersonState.SATISFIED
                    else:
                        alt_dock, excess = self.model.pick_station(
                            self.dest, self.max_walking_distance, ok=lambda s: s.free_docks > 0)
                        if alt_dock is not None and self.bike.can_reach(self.distance_to(alt_dock)):
                            self.excess_walk += excess
                            self.d_station = alt_dock
                            self.state = PersonState.REROUTING_RIDING
                        else:
                            self.state = PersonState.WAITING_DOCK
            case PersonState.REROUTING_RIDING:
                arrived, distance_cells = self.move()
                self.bike.use(distance_cells)
                if arrived:
                    if self.d_station.return_bike(self.bike):
                        self.bike = None
                        self.state = PersonState.SATISFIED
                    else:
                        self.state = PersonState.WAITING_DOCK
                    self.model.detour_cycling += distance_cells
            case PersonState.WAITING_DOCK:
                self.waiting_time += 1
                if self.d_station.return_bike(self.bike):
                    if self.waiting_time >= self.max_waiting_time: 
                        self.bike = None
                        self.state = PersonState.BALKED
                    else:
                        self.bike = None
                        self.state = PersonState.SATISFIED
            case PersonState.SATISFIED | PersonState.BALKED:          
                arrived, _ = self.move()   
                if arrived:
                    self.model.total_waiting_time += self.waiting_time
                    self.model.excess_walk += self.excess_walk
                    if self.state == PersonState.BALKED:
                        self.model.balked += 1
                    else:
                        self.model.satisfied += 1
                    self.model.grid.remove_agent(self)
                    self.remove()      