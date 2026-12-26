from typing import Optional
import mesa
from agents import Bike, BikeStation, Person, RebalancingVans
from colors import RED
from constants import GRID_HEIGHT, GRID_WIDTH, SHIFT_TICKS, VAN_CAPACITY, BETA
from space import CityRoadGrid
import numpy as np
from space import get_manhattan_distance


class BikeSharingModel(mesa.Model):
    """Central simulation coordinator"""

    def __init__(self, seed: Optional[int] = 42):
        super().__init__(rng=seed)
        self.width = GRID_WIDTH
        self.height = GRID_HEIGHT
        self.running = True
        self.beta = BETA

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
        # Excess Access Walk Blocks(t)
        # Involuntary Detour Cycling Blocks(t)

    @property
    def current_tick(self):
        return self.steps

    #utlity functions
    def path_distance(self, a, b):
        return len(self.grid.get_shortest_road_path(a, b)) - 1

    def nearest_station(self, pos, cond=lambda s: True):
        cands = [s for s in self.agents_by_type[BikeStation] if cond(s)]
        return min(cands, key=lambda s: self.path_distance(pos, s.pos), default=None)

    #se calhar fazer path para o nearest station para person e van, para depois fazer a função de next cell, que vai ser usada no step do person
    def next_cell(self, pos, target):
        path = self.grid.get_shortest_road_path(pos, target)
        return path[1] if len(path) > 1 else path[0]

    #refactoring
    def spawn_users(self):
            hour = (self.steps // 60) % 24
            n = self.rng.poisson(self.arrival_rate * demand_factor(hour))
    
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
    
                o_st = self.pick_station(origin, "pickup",
                         ok=lambda s: s.bikes > 0,
                         max_walk=self.max_walk)
                d_st = self.pick_station(dest, "dropoff")

                if o_st is None:                # longe de estações ou sem bicicletas
                    self.unmet += 1
                    self.unmet_by_zone[o_zone] += 1
                    self.add_flash(origin, RED)
                    continue
                if o_st is d_st:               # origem e destino na mesma estação
                    continue
    
                self.walk_minutes += self.walk_time(origin, o_st.xy)
                Person(self, origin, dest, o_st, d_st, o_zone)

    def pick_station(self, pos, kind, ok=lambda s: True, max_walk=None):
        cands, costs = [], []
        for s in self.stations:
            if not ok(s):
                continue
            d = get_manhattan_distance(pos, s.xy)
            if max_walk is not None and d > max_walk:
                continue
            inc = getattr(s, f"incentive_{kind}")
            cands.append(s)
            costs.append(d - inc) 

        if not cands:
            return None

        costs = np.array(costs, dtype=float)
        w = np.exp(-self.beta * (costs - costs.min()))
        p = w / w.sum()
        return cands[self.rng.choice(len(cands), p=p)]

    def update_incentives(self):
        hour = (self.steps // 60) % 24
        for s in self.stations:         
            s.update_incentives(hour)

    """ def _create_vans(self):
        for _ in range(N_VANS):
            van = RebalancingVans(self, VAN_CAPACITY, 0) 
            self.grid.place_agent(van, DEPOT_POS) """
    
    def step(self):
        """1-minute simulation step"""
        if self.steps % 60 == 0: # de hora em hora, atualizar incentivos
            self.update_incentives()
        if self.steps <= self.shift_ticks:
            # self.spawn_users()  # Refactoring
            self.agents.select(agent_type=Person).shuffle_do("step")
            # self.agents.select(agent_type=RebalancingVans).shuffle_do("step")
        if self.steps >= self.shift_ticks:
            self.running = False
    
