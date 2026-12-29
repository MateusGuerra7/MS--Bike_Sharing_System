import numpy as np
import pandas as pd
from constants import ZONES, ZONE_RESIDENTIAL, ZONE_TRANSPORT_HUB, SHEET_TO_ZONE, NO_ZONE, ACTIVITY_ZONE, HUB_PERCENTAGE

def zone_arrivals(sheet_csv):
    df = pd.read_csv(sheet_csv).set_index("hour")
    df = df.sort_index()
    arr = pd.DataFrame(0.0, index=df.index, columns=ACTIVITY_ZONE + [ZONE_RESIDENTIAL])

    for col, zone in SHEET_TO_ZONE.items():
        arr[zone] += df[col]

    extra = df[NO_ZONE].sum(axis=1)
    share = arr.div(arr.sum(axis=1), axis=0).fillna(1 / arr.shape[1])

    return arr + share.mul(extra, axis=0)

def presence_shares(Arrival_matrix, return_vector): 
    return_vector_ajusted = return_vector * Arrival_matrix.sum() / return_vector.sum() #iguala returns a saidas de casa
    flow = np.cumsum(Arrival_matrix.sum(axis=1) - return_vector_ajusted) # arrivals - return
    start_hour = (np.argmin(flow) + 1) % 24
    Start_matrix = np.zeros(Arrival_matrix.shape[1])
    person_percentage_per_zone = np.zeros_like(Arrival_matrix)

    for h in list(range(start_hour, 24)) + list(range(start_hour)):
        avail = Start_matrix + Arrival_matrix[h]                           
        person_percentage_per_zone[h] = avail / avail.sum()
        Start_matrix = avail - np.minimum(return_vector_ajusted[h] * person_percentage_per_zone[h], avail)

    return person_percentage_per_zone

def build_matrix(arr, hub):
    zones_matrix = {z: i for i, z in enumerate(ZONES)}
    Arrival_matrix, return_vector = arr[ACTIVITY_ZONE].to_numpy(float), arr[ZONE_RESIDENTIAL].to_numpy(float)
    person_percentage_per_zone = presence_shares(Arrival_matrix, return_vector)
    Trips = np.zeros((24, len(ZONES), len(ZONES)))

    for k, z in enumerate(ACTIVITY_ZONE):
        f = hub[z]
        Trips[:, zones_matrix[ZONE_RESIDENTIAL], zones_matrix[z]] += Arrival_matrix[:, k] * (1 - f) 
        Trips[:, zones_matrix[ZONE_TRANSPORT_HUB], zones_matrix[z]] += Arrival_matrix[:, k] * f       
        dep = return_vector * person_percentage_per_zone[:, k]                
        Trips[:, zones_matrix[z], zones_matrix[ZONE_RESIDENTIAL]] += dep * (1 - f)
        Trips[:, zones_matrix[z], zones_matrix[ZONE_TRANSPORT_HUB]] += dep * f
    return Trips

def demand_tables(arr, users_per_day, rng, hub, kappa=None):
    Trips = build_matrix(arr, hub)
    number_of_zones = len(ZONES)

    if kappa is not None:
        Trips = Trips.copy()
        for h in range(24):
            for o in range(number_of_zones):
                row = Trips[h, o]
                s = row.sum()
                sup = row > 0

                if s > 0 and sup.sum() > 1:
                    Trips[h, o, sup] = s * rng.dirichlet(kappa * row[sup] / s)

    tot = Trips.sum(axis=(1, 2))
    day_total = tot.sum()
    Weights = np.divide(
        Trips,
        tot[:, None, None],
        out=np.zeros_like(Trips),
        where=tot[:, None, None] > 0
    )
    lam = users_per_day * tot / day_total / 60 if day_total > 0 else np.zeros(24)

    return Weights, lam


class Demand:
    def __init__(self, sheet_csv, rng, users_per_day, kappa=None):
        self.zones = ZONES
        self.number_of_zones  = len(self.zones)
        self.rng = rng

        arr = zone_arrivals(sheet_csv)
        Weights, lam = demand_tables(arr, users_per_day, self.rng, HUB_PERCENTAGE, kappa)

        self.Weights_per_hour = {h: Weights[h] for h in range(7, 24)}
        self.lam_per_hour = {h: lam[h] for h in range(7, 24)}


    def sample(self, hour):
        n = self.rng.poisson(self.lam_per_hour[hour])
        idx = self.rng.choice(self.number_of_zones ** 2, size=n, p=self.Weights_per_hour[hour].ravel())
        return [(self.zones[i // self.number_of_zones], self.zones[i % self.number_of_zones]) for i in idx]
