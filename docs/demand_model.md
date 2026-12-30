## Demand Model

This section describes how user demand is generated in the simulator: how the mobility survey table (an Excel sheet of arrivals by hour) is converted into an hour-by-zone origin–destination matrix, and how that matrix drives the creation of users at each tick.

### Overview

The source sheet reports **where trips arrive** and **at what hour**. It does not report where trips start, it has no spatial zones, and it contains no public-transport information. The simulator, however, needs trips by hour, origin zone and destination zone. The model derives this with a small set of explicit assumptions, listed below.

The result is a weight tensor

```
W[h, o, d]      h = 07:00 … 23:00 (17 hours),   o, d ∈ zones
```

giving the probability that a trip in hour `h` leaves zone `o` and arrives in zone `d`. The 17 hours coincide with the simulated horizon, 07:00 to 00:00 (1 020 one-minute ticks). With the five map zones (RESIDENTIAL, CENTRAL, UNIVERSITY, TRANSPORT_HUB, BUSINESS_OFFICE) the tensor has shape (17, 5, 5).

The model creates a `Demand` object at start-up. The object builds all demand tables from the survey sheet and then only samples from them:

```
raw_sheet.csv ─ zone_arrivals ─► arrivals[h, zone] ─ build_matrix ─► Trips[h,o,d] ─ demand_tables ─► Weights, lam ─ Demand.sample ─► users per tick
  (survey sheet)   (zone mapping + 3 assumptions)     (origin model)                  (weights, intensity)          (Poisson + categorical)
```

| File | Content |
|---|---|
| `raw_sheet.csv` | the survey sheet, cleaned (`x` → 0, `§` markers removed), original headers kept |
| `constants.py` | zone names (`ZONES`, `ACTIVITY_ZONE`), the mapping from sheet columns to zones (`SHEET_TO_ZONE`, `WORK_ZONE_SHARES`, `NO_ZONE`) and the hub percentages (`HUB_PERCENTAGE`) |
| `demand.py` | functions `zone_arrivals`, `presence_shares`, `build_matrix`, `demand_tables`, and class `Demand` |

The sheet's column names appear only in `constants.py`; the functions and the class work with zones only. All modelling assumptions are therefore constants of that file, so a sensitivity study only needs to change one of them.

### Input data

The sheet gives, per arrival hour, the number of trips in eight columns: *Trabalho*, *Estudo*, *Acompanhar familiares/amigos*, *Lazer*, *Compras*, *Assuntos pessoais*, *Outra atividade* and *Regresso a casa*. It covers all transport modes for an entire region.

Cleaning: suppressed cells (`x`) are set to 0, and cells flagged as unreliable (`§`) keep their value. The row label is taken as the **start** of the hour (the row labelled 9:00 is hour 9). If the label denotes the end of the hour, the sheet index must be shifted by one hour before `zone_arrivals` is called; the effect would be a one-hour displacement of the whole demand profile.

Because the sheet covers all modes and a whole region, only the **shape** of demand (distribution over hours and zones) is used. The absolute scale is a simulator parameter, `USERS_PER_DAY`, kept constant across rebalancing policies so that policy comparisons remain fair.

### Mapping sheet columns to zones

Each column is assigned to the zone where its trips **end**:

| Sheet column | Destination zone |
|---|---|
| *Trabalho* | 70% BUSINESS_OFFICE + 30% CENTRAL |
| *Estudo* | UNIVERSITY |
| *Lazer* + *Compras* | CENTRAL |
| *Regresso a casa* | RESIDENTIAL |
| *Acompanhar familiares/amigos* + *Assuntos pessoais* + *Outra atividade* | no zone (see below) |

This mapping is a modelling decision of the group (`SHEET_TO_ZONE`, `WORK_ZONE_SHARES` and `NO_ZONE`).

**Arrivals without a zone.** The last three columns have no obvious destination zone, and assigning arbitrary percentages would add parameters with no support in the data. Instead, in each hour these arrivals are distributed **over the other columns** (BUSINESS_OFFICE, UNIVERSITY, CENTRAL and RESIDENTIAL) in proportion to the arrivals each one already has in that hour:

```
no_zone[h] = Acompanhar[h] + Assuntos[h] + Outra[h]
total[h]   = BUSINESS[h] + UNIVERSITY[h] + CENTRAL[h] + RESIDENTIAL[h]
col'[h]    = col[h] + no_zone[h] × col[h] / total[h]          (for each of the 4 columns)
```

Example at 08:00 (`no_zone` = 23 502):

| Column | Before | Share of the hour | After |
|---|---|---|---|
| BUSINESS_OFFICE | 81 989 | 75.9% | 99 820 |
| UNIVERSITY | 18 567 | 17.2% | 22 605 |
| CENTRAL | 3 766 | 3.5% | 4 585 |
| RESIDENTIAL | 3 740 | 3.5% | 4 553 |

Each hour uses its own distribution, so in the morning these arrivals concentrate in BUSINESS_OFFICE and UNIVERSITY, and in the evening in RESIDENTIAL. The total is preserved (2 325 082 trips). The part assigned to RESIDENTIAL counts as return-home trips. This step is implemented by `zone_arrivals`.

### Origin model

Because the sheet contains destinations only, trip origins are modelled with the following assumptions.

**Arrivals at activity zones.** Users arriving at CENTRAL, UNIVERSITY or BUSINESS_OFFICE start from RESIDENTIAL or, with a fraction `φ`, from TRANSPORT_HUB.

**TRANSPORT_HUB.** The sheet has no information on public transport. The hub is modelled as a **transfer point** (e.g. Campanhã station in Porto): part of the users arrive from outside the city by train or metro and cycle the last leg, then return to the hub at the end of the day. `φ[z]` (`HUB_PERCENTAGE[z]`) is the fraction of arrivals at zone `z` that originate at the hub; those users also return to the hub. The provisional values are `φ[CENTRAL] = 0.05`, `φ[UNIVERSITY] = 0.15`, `φ[BUSINESS_OFFICE] = 0.15`. With `φ = 0` the hub is disabled. How `φ` is determined, and how its uncertainty is handled, is described in the *Hub percentage* section.

**Origin of return-home trips (presence balance).** The return-home column does not say which zone each trip leaves from. The origin is derived from **how many people are present in each zone**:

1. in each hour, the people present in a zone are those who were already there plus those arriving in that hour;
2. the people who go home are drawn from those present, each with the same probability of leaving;
3. presence is updated: `present(h+1) = present(h) + arrivals − departures`.

```
available[h, z] = present[h, z] + A[h, z]
share[h, z]     = available[h, z] / Σ_z' available[h, z']
departures[h,z] = Ret(h) × share[h, z]
```

where `A[h, z]` are arrivals at activity zone `z` and `Ret(h)` is the total return-home flow. Consequently, at 08:00 about 82% of the people away from home are in BUSINESS_OFFICE, while at 22:00 only CENTRAL (45%) and BUSINESS_OFFICE (40%) still hold a significant share.

The function `presence_shares` implements this balance. Three implementation details:

- **Balance closure.** After the distribution above, total return-home flow (~1.21 M) is slightly larger than total arrivals at activity zones (~1.12 M). For the 24-hour balance to close (so that the number of people away from home does not drift from day to day), the return flow is rescaled by a constant factor (0.93) **only when computing the shares**. The final trip quantities use the unscaled values.
- **No iterations.** The day is a cycle, so the balance needs a starting state. The state is known at one specific moment: the hour after which, cumulatively, everyone is at home (05:00 with the current data, found as the minimum of the cumulative arrivals-minus-returns). Starting there with zero presence, a single pass over 24 hours is exact: the presence returns to zero at the end. No initial guess or iteration is needed.
- **Simplification.** There is no dwell time per zone; every person present has the same probability of leaving.

### Building the tensor

For each activity zone `z`, with `f = φ[z]`:

```
Trips[h, RESIDENTIAL,   z] += A[h, z] × (1 − f)               outbound from home
Trips[h, TRANSPORT_HUB, z] += A[h, z] × f                     outbound from hub
Trips[h, z, RESIDENTIAL  ] += departures[h, z] × (1 − f)      return home
Trips[h, z, TRANSPORT_HUB] += departures[h, z] × f            return to hub
```

`Trips[h, o, d]` is the expected number of trips; its sum equals the sheet total (2 325 082). `demand_tables` keeps all 24 hours (needed to size the intensity relative to the whole day) and returns:

| Quantity | Definition | Use |
|---|---|---|
| Weights `W[h,o,d]` | `Trips[h,o,d] / Σ_{o,d} Trips[h,o,d]` | sampling the (origin, destination) pair |
| Intensity `lam[h]` | `USERS_PER_DAY × Σ_{o,d} Trips[h,o,d] / Σ Trips / 60` | expected users per tick |

### User generation

The `Demand` object is created once, in the model's `__init__`, with the model's own random generator so that the model seed controls all randomness:

```python
from demand import Demand

# model __init__
self.demand = Demand(DEMAND_SHEET, self.rng, users_per_day=USERS_PER_DAY)
```

At every tick belonging to hour `h`, `Demand.sample(h)`:

1. draws the number of new users, `n ~ Poisson(lam[h])`;
2. draws, for each user, an `(origin, destination)` zone pair from a categorical distribution with weights `W[h]` (the Z × Z matrix is flattened into Z² weights, and the sampled index `i` is converted back with `i // Z` and `i % Z`).

The model then completes each user:

```python
# spawn_users
hour = 7 + (self.steps - 1) // 60           # tick 1 = 07:00, tick 1020 = 23:59
for o_zone, d_zone in self.demand.sample(hour):
    origin = self.grid.get_zone_spawn_cell(o_zone, self.random)
    dest   = self.grid.get_zone_spawn_cell(d_zone, self.random)
    ...   # select origin and destination stations (maximum walking distance), create the Person
```

The simulated horizon (07:00–00:00) uses all 17 hours of the tensor, so `SHIFT_TICKS = 1020`. Mesa increments `steps` before the model step runs, hence the `steps - 1`: with `steps // 60` the last tick would map to hour 24 (hour 0), which is outside the simulated hours, and `sample` would fail. `USERS_PER_DAY` refers to the full 24-hour day; the 07:00–00:00 window receives 96.5% of it (about 2 895 users for `USERS_PER_DAY = 3000`).

**Optional uncertainty.** With `Demand(..., kappa=k)`, each row `(h, o)` of the tensor is perturbed by a Dirichlet distribution of concentration `k`, keeping the row total and redistributing it among destinations. Low `k` yields more variation between runs; high `k` approaches the deterministic tensor.

### Example results

`W[h, origin, destination]` (origins in rows, destinations in columns; each hour sums to 1).

**08:00**

| origin \ destination | RESIDENTIAL | CENTRAL | UNIVERSITY | HUB | BUSINESS |
|---|---|---|---|---|---|
| RESIDENTIAL | 0 | 0.033 | 0.146 | 0 | 0.645 |
| CENTRAL | 0.001 | 0 | 0 | 0 | 0 |
| UNIVERSITY | 0.004 | 0 | 0 | 0.001 | 0 |
| TRANSPORT_HUB | 0 | 0.002 | 0.026 | 0 | 0.114 |
| BUSINESS_OFFICE | 0.024 | 0 | 0 | 0.004 | 0 |

**18:00**

| origin \ destination | RESIDENTIAL | CENTRAL | UNIVERSITY | HUB | BUSINESS |
|---|---|---|---|---|---|
| RESIDENTIAL | 0 | 0.084 | 0.021 | 0 | 0.030 |
| CENTRAL | 0.222 | 0 | 0 | 0.012 | 0 |
| UNIVERSITY | 0.141 | 0 | 0 | 0.025 | 0 |
| TRANSPORT_HUB | 0 | 0.004 | 0.004 | 0 | 0.005 |
| BUSINESS_OFFICE | 0.384 | 0 | 0 | 0.068 | 0 |

In the morning the weight concentrates in the RESIDENTIAL row (departures from home towards offices and the university); in the evening it concentrates in the RESIDENTIAL column (return trips, mostly from BUSINESS_OFFICE). In expected trips, at 08:00 there are 108 418 exits from RESIDENTIAL and 18 593 from the hub, with 99 820 entries into BUSINESS_OFFICE and 22 605 into UNIVERSITY; at 18:00 there are 172 993 entries into RESIDENTIAL.

### Hub percentage

**Definition.** `HUB_PERCENTAGE[z]` (`φ[z]`) is the fraction of the system's daily arrivals at zone `z` that originate at TRANSPORT_HUB: users who complete the last leg by shared bike after a train, metro or bus trip. These users return to the hub.

**Determination.** The mobility sheet cannot be used to estimate `φ`, because it has no public-transport information. The estimate requires external data, combined as follows:

```
φ[z] ≈ (hub_alightings × share_continuing_to_z × bike_capture) / arrivals_at_z
```

1. *Hub alightings* (per day and per hour): passengers that arrive at the interface (e.g. Campanhã) by rail, metro and bus. Sources: the operators (CP, Metro do Porto, STCP and the regional services coordinated by Transportes Metropolitanos do Porto), which hold fare-validation data per station, and the transport regulator (AMT), which publishes a characterisation sheet of the terminal.
2. *Share continuing to each zone*: fraction of those passengers whose final destination is CENTRAL, UNIVERSITY or BUSINESS_OFFICE. It can be estimated from the origin–destination structure of the national mobility survey (IMob 2017, Statistics Portugal, Porto and Lisbon metropolitan areas), or from the distance between the hub and each zone.
3. *Bike capture*: fraction of the passengers continuing to `z` who would use the shared-bike system for the last leg. No direct source exists before the system operates; it can be bounded using the distance to the destination and published use of comparable systems.
4. *Scale*: arrivals at zone `z` expressed in the same unit as the simulated users (`USERS_PER_DAY` times the zone's share of arrivals).

The hourly profile of hub alightings would also allow an hour-dependent `φ[h, z]`; the current implementation uses one constant value per zone.

**Adopted values and sensitivity analysis.** No public data on hourly hub alightings was available to the group, so the values (CENTRAL 0.05, UNIVERSITY 0.15, BUSINESS_OFFICE 0.15) are **provisional**. As a reference, in IMob 2017 public transport was the main mode of a small minority of trips in the Porto metropolitan area (roughly one in nine); `φ` refers to a different population (shared-bike users) and is not bounded by that figure, but values well above it should be justified. Instead of presenting the adopted values as estimates, the study treats `φ` as an uncertainty parameter:

- the simulation is run with `HUB_PERCENTAGE` scaled by 0, 0.5, 1 and 2 (hub disabled, half, provisional values, double);
- each rebalancing policy is simulated in every case, and the metrics (unmet demand, waiting time, operational cost) are compared;
- if the **ranking of the policies** is the same for all scales, the conclusions are robust to `φ`; otherwise `φ` must be calibrated with real data before drawing conclusions.

### Validation

Checks performed on the generated data:

- the sum of `Trips` equals the sheet total (2 325 082);
- the weights `W[h]` sum to 1 in each of the 17 hours;
- the presence balance never becomes negative and returns to zero at the end of the cycle;
- with all `HUB_PERCENTAGE` values set to 0, no trip involves TRANSPORT_HUB;
- the implementation reproduces the matrices above exactly (zero difference against the reference implementation).

Checks planned during the simulation runs: compare the generated number of users per hour and per zone pair against `Trips` (within Poisson noise), and inspect unmet demand per zone, which reveals gaps in station coverage.

### Limitations

1. **Modelled, not observed, origins.** Trip origins are assumptions. The three with the largest influence are the distribution of arrivals without a zone, the hub percentage `φ`, and uniform departure probability among the people present.
2. **No trips between activity zones.** The model only links home (or the hub) with activity zones, and the reverse. Direct trips between activity zones (e.g. work to city centre at lunch) do not exist.
3. **Arrival hour vs. departure hour.** The sheet records arrivals while the simulator creates users at departure. The 15–20 minute offset is ignored.
4. **Constant rate within the hour.** `lam[h]` is constant inside each hour and changes at hour boundaries.
5. **Transport modes.** The sheet includes all modes; the bike share is implicit in `USERS_PER_DAY`.
6. **Hour convention.** The row label is assumed to be the start of the hour; a different convention shifts the whole profile by one hour.
7. **Number of zones.** The code uses five zones. Adding a zone requires including it in `ZONES` and defining how the sheet columns map to it.
