from typing import Optional
import mesa
import policies
from agents import Bike, BikeStation, Person, RebalancingVans
from colors import RED
from constants import (
    GRID_HEIGHT,
    GRID_WIDTH,
    SHIFT_TICKS,
    DEMAND_CSV_PATH,
    TOTAL_USERS_PER_DAY,
    KAPPA,
    INITIAL_SOC_KAPPA, 
    INITIAL_SOC_MEAN,
    VAN_CAPACITY, 
    NUM_VANS,
    ROAD_INTERVAL,
)
from space import CityRoadGrid
import numpy as np
from demand import Demand



class BikeSharingModel(mesa.Model):
    """Central simulation coordinator"""

    def __init__(self, seed=42, policy=None, n_vans: Optional[int] = None):
        super().__init__(rng=seed)
        self.width = GRID_WIDTH
        self.height = GRID_HEIGHT
        self.running = True
        self.policy = policies.POLICIES[policy]() if policy is not None else policies.NoRebalancing()
        self.n_vans = n_vans if n_vans is not None else NUM_VANS
        self.demand = Demand(sheet_csv=DEMAND_CSV_PATH, rng=self.rng, users_per_day=TOTAL_USERS_PER_DAY, kappa= KAPPA) 

        # Initializing 181x181 Grid (60x60 blocks) and spatial anchors
        self.grid = CityRoadGrid(width=self.width, height=self.height)
        self.depot_pos = self.grid.depot_pos

        # Clock (07:00 to 00:00, 1020 mins)
        self.shift_ticks = SHIFT_TICKS  

        # Load data-driven stations (N, locations, dock capacities, initial bikes)
        self.stations = self.grid.stations_metadata #por numa funçao
        self.station_agents = []

        self.next = {} 
        self.dist = {}   
        
        for st in self.stations:
            bikes = [Bike(model=self, battery=self.sample_initial_soc()) for _ in range(st["initial_bikes"])]
            
            agent = BikeStation(
                model=self,
                zone_type=st["zone"],
                capacity=st["capacity"],
                bikes= bikes,
                station_id=st["id"],
                name=st["name"],
                is_depot=st.get("is_depot", False),
            )
            self.grid.place_agent(agent, (st["x"], st["y"]))
            self.station_agents.append(agent)

        self.vans = self.create_vans(self.n_vans, VAN_CAPACITY)

        # evaluation metrics
        self.budget = 0
        self.origin_balks = 0
        self.balked = 0
        self.total_waiting_time = 0
        self.excess_walk = 0
        self.detour_cycling = 0  
        self.satisfied = 0

    @property
    def z(self):
        return (self.origin_balks
                + 0.5 * self.excess_walk / ROAD_INTERVAL
                + 0.5 * self.detour_cycling / ROAD_INTERVAL
                + 0.2 * self.total_waiting_time)

    @property
    def current_tick(self):
        return self.steps

    @property
    def hour(self):
        """Hora do dia: o turno começa às 07:00 (Mesa incrementa steps antes de step(), daí o -1)."""
        return 7 + (self.steps - 1) // 60

    #utlity functions
    def _cache_path(self, a, b):
        path = self.grid.get_shortest_road_path(a, b)
        n = len(path) - 1
        for i, (cell, nxt) in enumerate(zip(path, path[1:])):
            self.next[cell, b] = nxt
            self.dist[cell, b] = n - i

    def path_distance(self, a, b):
        if a == b:
            return 0
        if (a, b) not in self.dist:
            self._cache_path(a, b)
        return self.dist[a, b]

    def next_cell(self, pos, target):
        if pos == target:
            return pos
        if (pos, target) not in self.next:
            self._cache_path(pos, target)
        return self.next[pos, target]

    def sample_initial_soc(self):
        a = INITIAL_SOC_MEAN * INITIAL_SOC_KAPPA
        b = (1 - INITIAL_SOC_MEAN) * INITIAL_SOC_KAPPA
        return 100.0 * self.rng.beta(a, b)

    def spawn_users(self): 
        hour = self.hour

        for o_zone, d_zone in self.demand.sample(hour):
            origin = self.grid.get_zone_spawn_cell(o_zone, self.rng)
            dest   = self.grid.get_zone_spawn_cell(d_zone, self.rng)

            person = Person(self, origin, dest)

            if not person.is_viable:
                if not person.has_stations:
                    self.balked += 1
                    if person.o_station is None:
                        self.origin_balks += 1
                person.remove()
                continue

            self.grid.place_agent(person, person.origin)      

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

    def create_vans(self, n_vans, capacity):
            vans = []
            for _ in range(n_vans):
                van = RebalancingVans(self, capacity) 
                self.grid.place_agent(van, self.depot_pos)
                vans.append(van)
            return vans
    
    def step(self):
        """1-minute simulation step"""
        if self.steps <= self.shift_ticks:
            self.spawn_users() 
            for tipo in (Person, BikeStation):
                if tipo in self.agents_by_type:
                    self.agents_by_type[tipo].shuffle_do("step")
            self.policy.assign(self)
            self.agents_by_type[RebalancingVans].shuffle_do("step")
        if self.steps >= self.shift_ticks:
            self.running = False
    
