from space import (
    CityRoadGrid,
    GRID_WIDTH,
    GRID_HEIGHT,
)
from typing import Optional
from agents import BikeStation, Bike, RebalancingVans, Person
import mesa

class BikeSharingModel(mesa.Model):
    """Central simulation coordinator"""

    def __init__(self, seed: Optional[int] = 42):
        super().__init__(rng=seed)
        # Initializing Grid
        self.grid = CityRoadGrid(width=GRID_WIDTH, height=GRID_HEIGHT)
        self.running = True
       
        # Clock (07:00 to 19:00, 720 mins)
        self.shift_ticks = 720 #?

        # Station, bike, and van entities will be plugged in here
        self.stations = []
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

    #def _create_stations(self):
        #criar bicicletas dentro
        

    """ def _create_vans(self):
        for _ in range(N_VANS):
            van = RebalancingVans(self, VAN_CAPACITY, 0) 
            self.grid.place_agent(van, DEPOT_POS) """
    
    def step(self):
        """1-minute simulation step"""
        self.spawn_users()
        self.agents.select(agent_type=Person).shuffle_do("step")
        #self.agents.select(agent_type=RebalancingVans).shuffle_do("step")
        if self.steps >= self.shift_ticks:
            self.running = False
    
