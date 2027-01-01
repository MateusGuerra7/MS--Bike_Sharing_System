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
    NUM_VANS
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
        self.budget = 0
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
        self.balked = 0
        self.total_waiting_time = 0
        self.excess_walk = 0   # Excess Walk (células): soma de d(escolhida) - d(mais próxima), na origem e no reroute do destino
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

    #se calhar fazer path para o nearest station para person e van, para depois fazer a função de next cell, que vai ser usada no step do person
    def next_cell(self, pos, target):
        path = self.grid.get_shortest_road_path(pos, target)
        return path[1] if len(path) > 1 else path[0]

    def sample_initial_soc(self):
        a = INITIAL_SOC_MEAN * INITIAL_SOC_KAPPA
        b = (1 - INITIAL_SOC_MEAN) * INITIAL_SOC_KAPPA
        return 100.0 * self.rng.beta(a, b)

    def spawn_users(self): 
        hour = self.hour

        for o_zone, d_zone in self.demand.sample(hour):
            origin = self.grid.get_zone_spawn_cell(o_zone, self.rng)
            dest   = self.grid.get_zone_spawn_cell(d_zone, self.rng)

            self.requests[o_zone] += 1

            person = Person(self, origin, dest)

            if not person.is_viable:
                person.remove()
                if not person.has_stations:   # longe de estações ou sem bicicletas
                    self.unmet += 1
                    self.unmet_by_zone[o_zone] += 1
                    self.add_flash(origin, RED)
                continue                      # (ou origem e destino na mesma estação)
            self.walk_minutes += self.walk_time(origin, person.o_station.pos)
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

    """ def _create_vans(self):
        for _ in range(N_VANS):
            van = RebalancingVans(self, VAN_CAPACITY, 0) 
            self.grid.place_agent(van, DEPOT_POS) """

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
            self.agents_by_type[Person].shuffle_do("step")
            self.agents_by_type[BikeStation].shuffle_do("step")
            self.policy.assign(self)
            self.agents_by_type[RebalancingVans].shuffle_do("step")
        if self.steps >= self.shift_ticks:
            self.running = False
    
