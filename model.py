from typing import Optional
import mesa
from agents import Bike, BikeStation, Person, RebalancingVans
from colors import RED
from constants import (
    GRID_HEIGHT,
    GRID_WIDTH,
    PATIENCE_MAX_MIN,
    PATIENCE_MEDIAN_MIN,
    PATIENCE_MIN_MIN,
    PATIENCE_SIGMA,
    SHIFT_TICKS,
    VAN_CAPACITY,
    WALK_MAX_CELLS,
    WALK_MEDIAN_CELLS,
    WALK_MIN_CELLS,
    WALK_SIGMA,
)
from space import CityRoadGrid
import numpy as np


class BikeSharingModel(mesa.Model):
    """Central simulation coordinator"""

    def __init__(self, seed: Optional[int] = 42):
        super().__init__(rng=seed)
        self.width = GRID_WIDTH
        self.height = GRID_HEIGHT
        self.running = True

        # Initializing 181x181 Grid (60x60 blocks) and spatial anchors
        self.grid = CityRoadGrid(width=self.width, height=self.height)
        self.depot_pos = self.grid.depot_pos

        # Clock (07:00 to 19:00, 720 mins)
        self.shift_ticks = SHIFT_TICKS  #?

        # Load data-driven stations (N, locations, dock capacities, initial bikes)
        self.stations = self.grid.stations_metadata
        self.station_agents = []
        for st in self.stations:
            agent = BikeStation(
                model=self,
                zone_type=st["zone"],
                capacity=st["capacity"],
                occupied_docks=st["initial_bikes"],
                station_id=st["id"],
                name=st["name"],
                is_depot=st.get("is_depot", False),
            )
            self.grid.place_agent(agent, (st["x"], st["y"]))
            self.station_agents.append(agent)

        self.bikes = []
        self.vans = []

        # evaluation metrics
        self.balked = 0
        self.total_waiting_time = 0
        self.excess_walk = 0   # Excess Access Walk (células): soma de d(escolhida) - d(mais próxima)
        # Involuntary Detour Cycling Blocks(t)

    @property
    def current_tick(self):
        return self.steps

    @property
    def hour(self):
        """Hora do dia: o turno começa às 07:00 (Mesa incrementa steps antes de step(), daí o -1)."""
        return 7 + (self.steps - 1) // 60

    #utlity functions
    def path_distance(self, a, b):
        return len(self.grid.get_shortest_road_path(a, b)) - 1

    def nearest_station(self, pos, cond=lambda s: True):
        cands = [s for s in self.agents_by_type[BikeStation] if cond(s)]
        return min(cands, key=lambda s: self.path_distance(pos, s.pos), default=None)

    def sample_max_walk(self):
        """Distância máxima (células, por lado) que uma pessoa aceita andar: lognormal truncada."""
        d = self.rng.lognormal(mean=np.log(WALK_MEDIAN_CELLS), sigma=WALK_SIGMA)
        return int(np.clip(round(d), WALK_MIN_CELLS, WALK_MAX_CELLS))

    def sample_patience(self):
        """Minutos que uma pessoa aceita esperar (bicicleta ou doca): lognormal truncada."""
        t = self.rng.lognormal(mean=np.log(PATIENCE_MEDIAN_MIN), sigma=PATIENCE_SIGMA)
        return int(np.clip(round(t), PATIENCE_MIN_MIN, PATIENCE_MAX_MIN))

    #se calhar fazer path para o nearest station para person e van, para depois fazer a função de next cell, que vai ser usada no step do person
    def next_cell(self, pos, target):
        path = self.grid.get_shortest_road_path(pos, target)
        return path[1] if len(path) > 1 else path[0]

    #refactoring
    def spawn_users(self):
            hour = self.hour
            n =self.rng.poisson(self.arrival_rate * demand_factor(hour))
    
            if 7 <= hour <= 9:
                o_key, d_key = "generation", "attraction"   # casa -> centro
            elif 17 <= hour <= 19:
                o_key, d_key = "attraction", "generation"   # centro -> casa
            else:
                o_key, d_key = "generation", "attraction"
    
            for _ in range(n):
                origin, o_zone = self.pick_cell(o_key)
                dest, _ = self.pick_cell(d_key)
                self.requests[o_zone] += 1
                max_walk = self.sample_max_walk()   # tolerância individual a andar

                # origem: mais próxima com bicicletas; se a mais próxima está vazia, passa à seguinte
                o_st, excess = self.pick_station(origin, max_walk,
                         ok=lambda s: s.occupied_docks > 0)
                # destino: mais próxima (se estiver cheia, o reroute trata disso no Person)
                d_st, _ = self.pick_station(dest, max_walk)

                if o_st is None or d_st is None:  # longe de estações ou sem bicicletas
                    self.unmet += 1
                    self.unmet_by_zone[o_zone] += 1
                    self.add_flash(origin, RED)
                    continue
                if o_st is d_st:               # origem e destino na mesma estação
                    continue
    
                self.walk_minutes += self.walk_time(origin, o_st.pos)
                person = Person(self, dest, o_st, d_st,
                                max_waiting_time=self.sample_patience(),
                                max_walking_distance=max_walk)
                self.excess_walk += excess # ?? e contar o numero de pessoas que andaram em excesso para saber a media de excesso de caminhada?
                self.grid.place_agent(person, self.grid.snap_to_road(origin))

    def pick_station(self, pos, max_walk, ok=lambda s: True):
        """Estação mais próxima de pos, dentro de max_walk, que cumpre ok.

        Percorre as estações no raio por ordem de distância: se a mais próxima não serve
        (ex.: vazia), tenta a 2ª, a 3ª, ...
        Devolve (estação, excesso), em que excesso = d(escolhida) - d(mais próxima no raio),
        ou (None, 0) se nenhuma estação no raio serve.
        """
        in_range = []
        for s in self.station_agents:
            d = self.grid.get_manhattan_distance(pos, s.pos)
            if d <= max_walk:
                in_range.append((d, s))
        in_range.sort(key=lambda t: t[0])

        if not in_range:
            return None, 0
        d_nearest = in_range[0][0]
        for d, s in in_range:
            if ok(s):
                return s, d - d_nearest
        return None, 0

    """ def _create_vans(self):
        for _ in range(N_VANS):
            van = RebalancingVans(self, VAN_CAPACITY, 0) 
            self.grid.place_agent(van, DEPOT_POS) """
    
    def step(self):
        """1-minute simulation step"""
        if self.steps <= self.shift_ticks:
            # self.spawn_users()  # Refactoring
            self.agents.select(agent_type=Person).shuffle_do("step")
            # self.agents.select(agent_type=RebalancingVans).shuffle_do("step")
        if self.steps >= self.shift_ticks:
            self.running = False
    
