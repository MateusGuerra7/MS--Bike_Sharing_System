## Demand Model
 
This section describes how user demand is generated in the simulator: how the mobility survey table (an Excel sheet of arrivals by hour) is converted into an hour-by-zone origin–destination tensor, and how that tensor drives the creation of users at each tick.
 
### Overview
 
The source sheet reports **where trips arrive** (as a trip purpose) and **at what hour**. It does not report where trips start, it has no spatial zones, and it contains no public-transport information. The simulator needs trips by hour, origin zone and destination zone. The model derives this with the explicit assumptions listed below.
 
The result is a tensor `W[h, o, d]`, `h = 0 … 23`, `o, d ∈ zones`: the probability that a trip in hour `h` leaves zone `o` and arrives in zone `d`. With the five zones (RESIDENTIAL, CENTRAL, UNIVERSITY, TRANSPORT_HUB, BUSINESS_OFFICE) its shape is (24, 5, 5). The simulated horizon (07:00 to 00:00, 1 020 one-minute ticks) uses hours 7 to 23.
 
```
raw_sheet.csv ─ zone_arrivals ─► arrivals[h, zone] ─ build_matrix ─► Trips[h,o,d] ─ demand_tables ─► weights, lam ─ Demand.sample ─► users per tick
```
 
| File | Content |
|---|---|
| `raw_sheet.csv` | the survey sheet, cleaned (`x` → 0, `§` markers removed), original headers kept |
| `constants.py` | zone names, mapping from sheet columns to zones, hub parameters, inter-activity share |
| `demand.py` | functions `zone_arrivals`, `hub_percentage_by_hour`, `inter_weights`, `presence_shares`, `build_matrix`, `demand_tables`, and class `Demand` |
 
### Input data
 
The sheet gives, per arrival hour, the number of trips in eight columns: *Trabalho*, *Estudo*, *Acompanhar familiares/amigos*, *Lazer*, *Compras*, *Assuntos pessoais*, *Outra atividade* and *Regresso a casa*. It covers all transport modes for an entire region.
 
Cleaning: suppressed cells (`x`) are set to 0, and cells flagged as unreliable (`§`) keep their value. The row label is taken as the **start** of the hour (the row labelled 9:00 is hour 9). Hours missing from the sheet are filled with zeros.
 
Because the sheet covers all modes and a whole region, only the **shape** of demand (distribution over hours and zones) is used. The absolute scale is a simulator parameter, `USERS_PER_DAY`, kept constant across rebalancing policies so that comparisons remain fair.
 
### Mapping sheet columns to zones
 
| Sheet column | Destination zone |
|---|---|
| *Trabalho* | 70% BUSINESS_OFFICE + 30% CENTRAL |
| *Estudo* | UNIVERSITY |
| *Lazer* + *Compras* | CENTRAL |
| *Regresso a casa* | RESIDENTIAL |
| *Acompanhar* + *Assuntos pessoais* + *Outra atividade* | no zone (see below) |
 
This mapping is a modelling decision of the group (`SHEET_TO_ZONE`, `WORK_ZONE_SHARES`, `NO_ZONE`).
 
**Arrivals without a zone.** In each hour, the arrivals of the last three columns are distributed over the four destination zones in proportion to the arrivals each one already has in that hour:
 
```
col'[h] = col[h] + no_zone[h] × col[h] / total[h]
```
 
If an hour has no arrivals in any of the four zones, they are split equally. The total of the sheet is preserved by this step.
 
### Origin model
 
**Home and hub.** Users arriving at CENTRAL, UNIVERSITY or BUSINESS_OFFICE start from RESIDENTIAL or, with a fraction `φ[h, z]`, from TRANSPORT_HUB (see *Hub percentage*).
 
**Presence balance.** The return-home column does not say which zone each trip leaves from, so the model tracks how many people are present in each activity zone, separately for those who came from home and from the hub. In each hour:
 
```
available[h, z] = present[h, z] + A[h, z]
share[h, z]     = available[h, z] / Σ_z' available[h, z']
leaving[h, z]   = min( Ret_adj(h) / (1 − s) × share[h, z], available[h, z] )
```
 
- `Ret_adj(h)` is the return-home flow rescaled so that its daily total equals the daily arrivals at activity zones.
- `s` is `INTER_ACTIVITY_SHARE`.
- A fraction `1 − s` of the people leaving goes back to where they came from (home or hub).
- A fraction `s` moves to another activity zone, split equally among the other zones, and remains present there from the following hour.
 
The balance starts at the hour after the minimum of the cumulative arrivals minus adjusted returns, with nobody present, and runs once over 24 hours. Because some people reach a second activity late in the cycle, a small number may still be present when the cycle ends.
 
**Inter-activity share.** `INTER_ACTIVITY_SHARE = 0.2`. The Porto SUMP survey (PMUS, 2024) reports an average of 2.6 trips per day for residents. With a single departure from home per day, this would mean 1.6 activities and a share of 0.6 / 1.6 ≈ 0.37, roughly an upper bound. Since some people go home during the day, 0.2 is adopted. It is an assumption, to be tested with 0.1 and 0.35.
 
### Building the tensor
 
For each activity zone `z`, with `s` as above and `q[h, z]` the fraction of those present who came from the hub:
 
```
Trips[h, RESIDENTIAL,   z] += A[h, z] × (1 − φ[h, z])
Trips[h, TRANSPORT_HUB, z] += A[h, z] × φ[h, z]
Trips[h, z, TRANSPORT_HUB] += leaving[h, z] × (1 − s) × q[h, z]
Trips[h, z, RESIDENTIAL  ] += leaving[h, z] × (1 − s) × (1 − q[h, z])
Trips[h, z, z'           ] += leaving[h, z] × s / (number of activity zones − 1)      z' ≠ z
```
 
The sum of `Trips` is **larger** than the sheet total, because trips between activities are added to the trips derived from the sheet. `demand_tables` returns:
 
| Quantity | Definition | Use |
|---|---|---|
| Weights `W[h,o,d]` | `Trips[h,o,d] / Σ_{o,d} Trips[h,o,d]` | sampling the (origin, destination) pair |
| Intensity `lam[h]` | `USERS_PER_DAY × Σ_{o,d} Trips[h,o,d] / Σ Trips / 60` | expected users per tick |
 
Here a "user" is one trip.
 
### User generation
 
The `Demand` object is created once, in the model's `__init__`, with the model's random generator so that the model seed controls all randomness:
 
```python
self.demand = Demand(DEMAND_SHEET, self.rng, users_per_day=USERS_PER_DAY)
```
 
At every tick of hour `h`, `Demand.sample(h)` draws `n ~ Poisson(lam[h])` users and, for each one, an `(origin, destination)` pair with weights `W[h]`. It returns an empty list when `n = 0`.
 
```python
# spawn_users
hour = 7 + (self.steps - 1) // 60           # tick 1 = 07:00, tick 1020 = 23:59
for o_zone, d_zone in self.demand.sample(hour):
    ...
```
 
`USERS_PER_DAY` refers to the full 24-hour day, so the 07:00–00:00 window receives slightly fewer users.
 
**Optional uncertainty.** With `Demand(..., kappa=k)`, each row `(h, o)` of the tensor is perturbed by a Dirichlet distribution of concentration `k`, keeping the row total. Low `k` yields more variation between runs.
 
### Hub percentage
 
The hub is modelled as a **transfer point** (e.g. Campanhã station in Porto): some users arrive from outside the city by train or metro, cycle the last leg, and return to the hub later.
 
`HUB_PERCENTAGE[z]` is the **daily** fraction of arrivals at zone `z` that originate at the hub (provisional values: CENTRAL 0.05, UNIVERSITY 0.15, BUSINESS_OFFICE 0.15). The hourly value `φ[h, z]` follows `HUB_PROFILE`, built from metro usage periods:
 
| Period | Share of daily use |
|---|---|
| 07:00–10:00 | 22.2% |
| 10:00–16:00 | 33.2% |
| 16:00–19:00 | 27.3% |
| each of the other 12 hours | (1 − 0.827) / 12 ≈ 1.4% |
 
```
m[h]    = (share of hub profile in hour h) / (share of total flow in hour h)
φ[h, z] = min( HUB_PERCENTAGE[z] × m[h] / (arrival-weighted mean of m in z), 1 )
```
 
The daily mean of `φ` in each zone equals `HUB_PERCENTAGE[z]`, unless the cap at 1 is reached.
 
**Sensitivity analysis.** No direct data on shared-bike users at the hub is available, so `HUB_PERCENTAGE` is treated as uncertain: each rebalancing policy is simulated with the values scaled by 0 (hub disabled), 0.5, 1 and 2. If the ranking of the policies is the same in all cases, the conclusions are robust to this parameter.
 
### Validation
 
Checks to run on the generated data:
 
- `zone_arrivals` preserves the sheet total;
- the weights `W[h]` sum to 1 in every hour with trips;
- no trip is negative and no trip starts and ends in the same zone;
- the number of people left at the end of the cycle is small;
- with all `HUB_PERCENTAGE` values set to 0, no trip involves TRANSPORT_HUB;
- the maximum of `φ[h, z]` is inspected, since hours with little total flow can push it to 1.
 
During the simulation runs: compare generated users per hour and zone pair against `Trips` (within Poisson noise), and inspect unmet demand per zone.
 
### Limitations
 
1. **Modelled, not observed, origins.** The most influential assumptions are the distribution of arrivals without a zone, the hub percentage, the inter-activity share and the uniform departure probability among people present.
2. **Simplified trips between activities.** Destinations are split equally among the other activity zones and there is no dwell time.
3. **Arrival hour vs. departure hour.** The sheet records arrivals while the simulator creates users at departure.
4. **Constant rate within the hour.**
5. **Transport modes.** The sheet includes all modes; the bike share is implicit in `USERS_PER_DAY`.
6. **Hour convention.** A different meaning of the row label would shift the whole profile by one hour.
7. **Number of zones.** Adding a zone requires including it in `ZONES` and defining how the sheet columns map to it.
 