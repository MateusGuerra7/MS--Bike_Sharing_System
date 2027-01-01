import numpy as np
import pandas as pd
from constants import (
    ZONES, ZONE_RESIDENTIAL, ZONE_TRANSPORT_HUB, SHEET_TO_ZONE, NO_ZONE,
    ACTIVITY_ZONE, HUB_PERCENTAGE, HUB_VALIDATION_PERIOD_SHARES,
    INTER_ACTIVITY_SHARE, WORK_ZONE_SHARES
)

def hub_profile(period_shares):
    profile = [0.0] * 24
    covered = set()
    for start, end, share in period_shares.values():
        for h in range(start, end):
            profile[h] = share / (end - start)
            covered.add(h)

    rest = [h for h in range(24) if h not in covered]
    left = max(1 - sum(s for _, _, s in period_shares.values()), 0)
    for h in rest:
        profile[h] = left / len(rest)
    return profile


def zone_arrivals(sheet_csv):
    df = pd.read_csv(sheet_csv).set_index("hour")
    df = df.groupby(level=0).sum().reindex(range(24), fill_value=0)

    cols_needed = ACTIVITY_ZONE + [ZONE_RESIDENTIAL]
    arr = pd.DataFrame(0.0, index=df.index, columns=cols_needed)

    for col, zone in SHEET_TO_ZONE.items():
        if col in df.columns and zone in arr.columns:
            arr[zone] += df[col]

    for zone, share in WORK_ZONE_SHARES.items():
        arr[zone] += df["Trabalho"] * share

    # redistribui as chegadas sem zona
    no_zone = [NO_ZONE] if isinstance(NO_ZONE, str) else NO_ZONE
    extra = df[[c for c in no_zone if c in df.columns]].sum(axis=1)
    row_sums = arr.sum(axis=1)
    share = arr.div(row_sums.replace(0, np.nan), axis=0).fillna(1.0 / len(cols_needed))

    return arr + share.mul(extra, axis=0)


def hub_percentage_by_hour(arrivals, returns):
    profile = np.array(hub_profile(HUB_VALIDATION_PERIOD_SHARES))
    daily_mean = {z: HUB_PERCENTAGE for z in ACTIVITY_ZONE}

    total_flow = arrivals.sum(axis=1) + returns
    total_flow_safe = np.where(total_flow == 0, 1e-9, total_flow)
    modulation = (profile / profile.sum()) / (total_flow_safe / total_flow_safe.sum())

    phi = np.zeros_like(arrivals)
    for k, z in enumerate(ACTIVITY_ZONE):
        col_sum = arrivals[:, k].sum()
        if col_sum > 0:
            weighted_mean = (arrivals[:, k] * modulation).sum() / col_sum
            if weighted_mean > 0:
                phi[:, k] = np.minimum(daily_mean[z] * modulation / weighted_mean, 1.0)
    return phi


def inter_weights():
    """Quem muda de atividade divide-se por igual pelas outras zonas."""
    K = len(ACTIVITY_ZONE)
    return (1 - np.eye(K)) / (K - 1)


def presence_shares(arrivals, returns, phi, W):
    """Simula quem está em cada zona e devolve as saídas por hora e zona."""
    s = INTER_ACTIVITY_SHARE
    adj = (returns * arrivals.sum() / returns.sum() if returns.sum() > 0 else np.zeros_like(returns))
    start = (np.argmin(np.cumsum(arrivals.sum(axis=1) - adj)) + 1) % 24

    hub = np.zeros(arrivals.shape[1])
    home = np.zeros(arrivals.shape[1])
    leaving = np.zeros_like(arrivals)
    hub_fraction = np.zeros_like(arrivals)

    for h in [*range(start, 24), *range(start)]:
        av_hub = hub + arrivals[h] * phi[h]
        av_home = home + arrivals[h] * (1 - phi[h])
        av = av_hub + av_home
        if av.sum() <= 0:
            continue
        hub_fraction[h] = np.divide(av_hub, av, out=np.zeros_like(av), where=av > 0)
        leaving[h] = np.minimum(adj[h] / (1 - s) * av / av.sum(), av)

        out_hub = leaving[h] * hub_fraction[h]
        out_home = leaving[h] - out_hub
        # quem muda de atividade continua presente, noutra zona
        hub = av_hub - out_hub + s * out_hub @ W
        home = av_home - out_home + s * out_home @ W

    return leaving, hub_fraction


def build_matrix(arr):
    index = {z: i for i, z in enumerate(ZONES)}
    home, hub = index[ZONE_RESIDENTIAL], index[ZONE_TRANSPORT_HUB]
    arrivals = arr[ACTIVITY_ZONE].to_numpy(float)
    returns = arr[ZONE_RESIDENTIAL].to_numpy(float)

    phi = hub_percentage_by_hour(arrivals, returns)
    W = inter_weights()
    leaving, hub_fraction = presence_shares(arrivals, returns, phi, W)
    s = INTER_ACTIVITY_SHARE

    trips = np.zeros((24, len(ZONES), len(ZONES)))
    for k, z in enumerate(ACTIVITY_ZONE):
        z_idx = index[z]

        # casa/hub -> atividade
        trips[:, home, z_idx] += arrivals[:, k] * (1 - phi[:, k])
        trips[:, hub, z_idx] += arrivals[:, k] * phi[:, k]

        # atividade -> casa/hub
        out = leaving[:, k]
        trips[:, z_idx, hub] += out * (1 - s) * hub_fraction[:, k]
        trips[:, z_idx, home] += out * (1 - s) * (1 - hub_fraction[:, k])

        # atividade -> outra atividade
        for j, other in enumerate(ACTIVITY_ZONE):
            trips[:, z_idx, index[other]] += out * s * W[k, j]

    return trips


def demand_tables(arr, users_per_day, rng, kappa=None):
    trips = build_matrix(arr)

    if kappa is not None:
        for h in range(24):
            for o in range(len(ZONES)):
                row = trips[h, o]
                total_row = row.sum()
                support = row > 0
                if total_row > 0 and support.sum() > 1:
                    trips[h, o, support] = total_row * rng.dirichlet(kappa * row[support] / total_row)

    total = trips.sum(axis=(1, 2))
    day_total = total.sum()

    weights = np.divide(trips, total[:, None, None], out=np.zeros_like(trips), where=total[:, None, None] > 0)
    lam = users_per_day * total / day_total / 60 if day_total > 0 else np.zeros(24)

    return weights, lam


class Demand:
    def __init__(self, sheet_csv, rng, users_per_day, kappa=None):
        self.zones = ZONES
        self.number_of_zones = len(self.zones)
        self.rng = rng

        arr = zone_arrivals(sheet_csv)
        weights, lam = demand_tables(arr, users_per_day, self.rng, kappa)

        self.weights_per_hour = {h: weights[h] for h in range(24)}
        self.lam_per_hour = {h: lam[h] for h in range(24)}

    def sample(self, hour):
        n = self.rng.poisson(self.lam_per_hour[hour])  # viagens num minuto
        if n == 0:
            return []
        idx = self.rng.choice(self.number_of_zones ** 2, size=n, p=self.weights_per_hour[hour].ravel())
        return [(self.zones[i // self.number_of_zones], self.zones[i % self.number_of_zones])
                for i in idx]