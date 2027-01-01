from typing import Optional
import mesa
import policies
from agents import Bike, BikeStation, Person, RebalancingVans
from colors import RED
from constants import GRID_HEIGHT, GRID_WIDTH, SHIFT_TICKS, VAN_CAPACITY, INITIAL_SOC_KAPPA, INITIAL_SOC_MEAN, NUM_VANS
from space import CityRoadGrid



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

        # Initializing 181x181 Grid (60x60 blocks) and spatial anchors
        self.grid = CityRoadGrid(width=self.width, height=self.height)
        self.depot_pos = self.grid.depot_pos

        # Clock (07:00 to 19:00, 720 mins)
        self.shift_ticks = SHIFT_TICKS  #ver depois tempo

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

    def sample_initial_soc(self):
        a = INITIAL_SOC_MEAN * INITIAL_SOC_KAPPA
        b = (1 - INITIAL_SOC_MEAN) * INITIAL_SOC_KAPPA
        return 100.0 * self.rng.beta(a, b)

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
    
                o_st = self.nearest_station( #verificar se tem bikes, se não tiver, procurar a mais próxima com bikes e que esteja dentro do max walking distance
                    origin, lambda s: s.bikes > 0
                    and manhattan(origin, s.xy) <= self.max_walk)
                d_st = self.nearest_station(dest) #verificar se tem free docks, se não tiver, procurar a mais próxima com free docks e que esteja dentro do max walking distance
                if o_st is None:               # longe de estações ou sem bicicletas
                    self.unmet += 1
                    self.unmet_by_zone[o_zone] += 1
                    self.add_flash(origin, RED)
                    continue
                if o_st is d_st:               # origem e destino na mesma estação
                    continue
    
                self.walk_minutes += self.walk_time(origin, o_st.xy)
                Person(self, origin, dest, o_st, d_st, o_zone)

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
    
