from typing import Optional
import mesa
from agents import Bike, BikeStation, Person, RebalancingVans
from colors import RED
from constants import GRID_HEIGHT, GRID_WIDTH, SHIFT_TICKS, VAN_CAPACITY
from space import CityRoadGrid


class BikeSharingModel(mesa.Model):
    """Central simulation coordinator"""

    def __init__(self, seed: Optional[int] = 42):
        super().__init__(rng=seed)
        self.width = GRID_WIDTH
        self.height = GRID_HEIGHT
        self.running = True #?

        # Initializing 181x181 Grid (60x60 blocks) and spatial anchors
        self.grid = CityRoadGrid(width=self.width, height=self.height)
        self.depot_pos = self.grid.depot_pos

        # Clock (07:00 to 19:00, 720 mins)
        self.current_tick = 0
        self.shift_ticks = SHIFT_TICKS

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
    
                o_st = self.nearest_station(
                    origin, lambda s: s.bikes > 0
                    and manhattan(origin, s.xy) <= self.max_walk)
                d_st = self.nearest_station(dest)
                if o_st is None:               # longe de estações ou sem bicicletas
                    self.unmet += 1
                    self.unmet_by_zone[o_zone] += 1
                    self.add_flash(origin, RED)
                    continue
                if o_st is d_st:               # origem e destino na mesma estação
                    continue
    
                self.walk_minutes += self.walk_time(origin, o_st.xy)
                Person(self, origin, dest, o_st, d_st, o_zone)
    
    def step(self):
        """1-minute simulation step"""
        if self.current_tick < self.shift_ticks:
            self.current_tick += 1
            # self.spawn_users()  # Refactoring in Step 4
            if Person in self.agents_by_type and len(self.agents_by_type[Person]) > 0:
                self.agents_by_type[Person].shuffle_do("step")
            # self.agents_by_type[RebalancingVans].do("step")
            if self.current_tick >= self.shift_ticks:
                self.running = False
    
