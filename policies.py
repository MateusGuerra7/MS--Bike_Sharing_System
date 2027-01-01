from constants import LOW_CAPACITY, HIGH_CAPACITY, TARGET_FILL, PLAN

def target_bikes(station):
    return int(station.capacity * TARGET_FILL)

def claimed(model):
    return {v.station for v in model.vans if v.station is not None}

def nearest(model, pos, stations):
    return min(stations, key=lambda s: model.grid.get_manhattan_distance(pos, s.pos), default=None)
class NoRebalancing:                      # Politica 0
    def assign(self, model):
        pass

class StaticRoute:                        # Politica 1
    def __init__(self):
        self.next_index = {}

    def assign(self, model):
        route = sorted(model.station_agents, key=lambda s: s.station_id)
        for i, van in enumerate(model.vans):
            if van.action is None:
                k = self.next_index.get(van, i * len(route) // len(model.vans))
                van.go(route[k % len(route)], "balance")
                self.next_index[van] = k + 1
class Reactive:                           # Politica 2
    def __init__(self):
        self.vans_with_bikes = set()              # carrinhas que foram carregar

    def assign(self, model):
        # emparelhamento: acabou de carregar -> estacao vazia mais proxima, senao deposito
        for van in [v for v in self.vans_with_bikes if v.action is None]:
            self.vans_with_bikes.discard(van)
            starved = [s for s in model.station_agents
                       if s.fill_ratio < LOW_CAPACITY and s not in claimed(model)]
            dest = nearest(model, van.pos, starved)
            if dest is not None and van.current_load > 0:
                van.go(dest, "unload")
            else:
                van.go_depot()

        for s in model.station_agents:
            if s in claimed(model):
                continue
            if s.fill_ratio < LOW_CAPACITY:
                vans = [v for v in model.vans if v.idle and v.current_load > 0]
                action = "unload"
            elif s.fill_ratio > HIGH_CAPACITY:
                vans = [v for v in model.vans if v.idle and v.free_space > 0]
                action = "load"
            else:
                continue
            if vans:
                van = min(vans, key=lambda v: model.path_distance(v.pos, s.pos))
                van.go(s, action)
                if action == "load":
                    self.vans_with_bikes.add(van)

class Proactive:                          # Politica 3
    def __init__(self):
        self.jobs = {}                    # van -> [fontes, destinos, fase]

    def assign(self, model):
        if model.steps in PLAN:
            for van in model.vans:
                self.jobs[van] = [*PLAN[model.steps], "load"]

        for van, job in list(self.jobs.items()):
            if not van.idle:
                continue
            sources, sinks, phase = job
            free = [s for s in model.station_agents if s not in claimed(model)]
            surplus = [s for s in free
                       if s.zone_type in sources and s.occupied_docks > target_bikes(s)]
            deficit = [s for s in free
                       if s.zone_type in sinks and s.occupied_docks < target_bikes(s)]

            # Fase load: recolher bicicletas das zonas com excesso.
            if phase == "load" and van.free_space and surplus and deficit:
                van.go(nearest(model, van.pos, surplus), "load")
            # Após carregar, entregar numa estação com défice.
            elif van.current_load and deficit:
                job[2] = "unload"
                van.go(nearest(model, van.pos, deficit), "unload")
            # Se necessário, voltar à fase load para continuar o reabastecimento.
            elif surplus and deficit:
                job[2] = "load"
                van.go(nearest(model, van.pos, surplus), "load")
            else:
                van.go_depot()
                del self.jobs[van]

POLICIES = {
    "NoRebalancing": NoRebalancing,
    "StaticRoute": StaticRoute,
    "Reactive": Reactive,
    "Proactive": Proactive,
}