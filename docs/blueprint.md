# Simplified Specification Blueprint: Urban Bike-Sharing Fleet Rebalancing & Incentive Optimization

> **Simulation Engine:** Modern Mesa 3.x (`mesa >= 3.0.0`) & SolaraViz  
> **Domain Calibration:** Porto Central Core Micromobility Network  
> **Course Context:** Systems Modelling & Simulation (FEUP MS)

---

## 1. Problem Statement & Formal Optimization

### 1.1 Problem Overview
In an urban electric bike-sharing system (BSS), morning and evening commuting routines produce severe spatial imbalances:
* **Origin Starvation:** Stations in residential zones run out of bikes (`B_i(t) == 0`), forcing commuters to balk immediately.
* **Destination Saturation:** Stations in commercial and university centers reach full capacity (`B_i(t) == C_i`), forcing arriving cyclists to make walking detours to alternative stations.

Physical rebalancing using service vans incurs fuel, labor, and maintenance expenses that are bounded by a municipal operating budget. 

**Core Research Question:**
> "Given a constrained operational budget, what dispatching and rebalancing policy for a fleet of service vehicles minimizes unmet commuter demand caused by spatiotemporal imbalances in an urban bike-sharing network?"

The simulation compares **operator-driven physical van rebalancing** against **crowdsourced commuter incentives** (ride credits for returning to starved stations or picking up from saturated stations).

---

### 1.2 Formal Optimization Problem
The objective is to minimize total unmet commuter demand across a 17-hour shift (`T = 1020 minutes`, 07:00–19:00), subject to vehicle capacities, dock limits, walking limits, and a strict budget ceiling.

#### Objective Function:
```
Minimize Total System Dissatisfaction / Unmet Demand (Z) across the 720-minute shift:

  Z = Sum of all minutes (t = 1 to 720) of:
        Origin Balks(t)
      + (0.5 × Excess Access Walk Blocks(t))
      + (0.5 × Involuntary Detour Cycling Blocks(t))
      + (0.2 × Waiting Minutes(t))
```

Where:
* `Origin Balks(t)`: Count of commuters who find no available, charged bike within `R_walk` (4 blocks / 560 m) and immediately balk (weight = 1.0).
* `Excess Access Walk Blocks(t)`: Additional blocks walked on foot by commuters when their nearest station is empty and they must walk to a 2nd or 3rd station option:
  $$\Delta d_{\text{access}}(p) = \text{dist}(\text{origin}_p, s^*) - \text{dist}(\text{origin}_p, s_{\text{closest}})$$
  (If the nearest station has an available bike, $\Delta d_{\text{access}} = 0$. Weighted by `gamma_access = 0.5`).
* `Involuntary Detour Cycling Blocks(t)`: Additional blocks cycled by riders when their target destination station is saturated (`occupied_docks == capacity`), forcing them to divert to an alternative dock:
  $$d_{\text{involuntary\_detour}}(p) = \text{dist}(s_{\text{dest}}, s_{\text{alt}})$$
  **Incentive Neutrality Rule:** If a cyclist diverts because they **accepted an incentive reward** (voluntary choice), this does **NOT** penalize satisfaction ($d_{\text{involuntary\_detour}} = 0$). Only forced rejections due to full docks generate a penalty (weighted by `gamma_detour = 0.5`).
* `Waiting Minutes(t)`: Accumulated wait time of commuters waiting at empty docks before a bike arrives (weighted by `gamma_wait = 0.2`, meaning 5 minutes waiting equal 1 unmet trip unit).

---

### 1.3 Urban Map Calibration & Design Rationales
To achieve high spatial fidelity at real urban block scale while keeping visual clarity, the grid and network are calibrated as follows:
* **Grid Resolution ($181 \times 181$ cells):** Composed of $60 \times 60$ uniform $2 \times 2$ building blocks bounded by road corridors (`ROAD_INTERVAL = 3`) over an $8.4 \times 8.4\text{ km}$ Web Mercator core. Each cell represents $\approx 46.7\text{ m}$ (`1 block = 140 m`, matching a real Porto block), calibrating speeds directly in grid cells: walking at `2 cells/min` ($\approx 5.6\text{ km/h}$), cycling at `6 cells/min` (`2 blocks/min`, $\approx 16.8\text{ km/h}$), and vans at `12 cells/min` (`4 blocks/min`, $\approx 33.6\text{ km/h}$).
* **Geographical Scope (Porto Metropolitano):** Covers the urban core of Porto from the Douro River ($41.132^\circ\text{ N}$) north to Circunvalação / Hospital de São João ($41.189^\circ\text{ N}$), and from Foz / Ramalde ($-8.654^\circ\text{ W}$) east to Campanhã / Freixo ($-8.578^\circ\text{ W}$).
* **5 Functional Zones:** Categorized via OpenStreetMap Nominatim polygons as `RESIDENTIAL`, `CENTRAL`, `UNIVERSITY`, `TRANSPORT_HUB`, and `BUSINESS_OFFICE` (plus `WATER` exclusion over the Douro River).
* **Data-Driven Station Network (`N = 102` Stations, `~40.2%` Initial Occupancy):**
  * **Why `N = 102` and `40.2%`:** Because Porto currently lacks a public docked bike-sharing network, Lisbon's mature GIRA system (`data/gira_lisbon_calibration.json`, Q1 2023 telemetry) serves as a real Portuguese urban-density benchmark. Filtering GIRA inside an identical $8.4 \times 8.4\text{ km}$ square centered on the dataset's empirical mean coordinates ($38.743^\circ\text{ N}, -9.145^\circ\text{ W}$) yields `102` active stations (`10–43` docks, mean `19.5`), establishing `N = 102` for Porto. All stations initialize at `40.2%` occupancy — the simple station-level mean at `07:00` local time across all `143` GIRA stations — resulting in `766` bikes across `1,919` docks (`39.9%` global after integer rounding per station).
  * **Location & Capacity Clustering (`184` spots $\rightarrow$ `N = 102` stations):**
    1. *Spatial Filtering:* From the `230` municipal micromobility parking spots in `data/e-scooters&bikes_porto.json`, the `184` spots inside the Porto $8.4 \times 8.4\text{ km}$ land area (`2,384` multi-operator spaces) are projected onto the `181×181` grid as initial single-spot clusters.
    2. *Capacity-Weighted Agglomerative Clustering:* Repeatedly merges the closest Euclidean pair of clusters into a single cluster with summed capacity ($\text{cap}_i + \text{cap}_j$) and capacity-weighted centroid $\frac{\mathbf{r}_i \cdot \text{cap}_i + \mathbf{r}_j \cdot \text{cap}_j}{\text{cap}_i + \text{cap}_j}$ until `N = 102` clusters remain (`82` merges). Unlike stochastic *k*-means, this is 100% deterministic, leaves isolated peripheral spots intact in residential neighborhoods, and consolidates tightly spaced central spots (`50–120 m` apart) into larger hubs.
    3. *Collision-Free Intersection Snapping & Zoning:* Clusters are sorted by descending capacity (prioritizing major hubs) and snapped to the nearest unoccupied land road intersection (`x % 3 == 0, y % 3 == 0`), assigning each station's label from its largest spot (`(+k)` if `k` neighbors merged) and its functional zone from the adjacent homogenized blocks.
    4. *Capacity Scaling (`dock_scale`):* Because Porto's raw spaces (`2,384`) exceed an equivalent GIRA dock pool (`102 × 19.5 ≈ 1,989` docks), each cluster's capacity is scaled by $\text{dock\_scale} = (N \times \text{mean}_{\text{GIRA}}) / \sum \text{raw\_cap} \approx 0.834$ and clamped to GIRA's empirical bounds (`[10, 43]` berths) — preserving relative neighborhood demand while preventing oversized central docks (`1,919` total docks, mean `18.8`).
       * *Examples:* Peripheral station (1 spot, `12` spaces): `12 × 0.834 = 10.0` $\rightarrow$ **`10` docks**; Medium station (2 merged spots, `24` spaces): `24 × 0.834 = 20.0` $\rightarrow$ **`20` docks**; Aliados mega-cluster (5 merged spots, `81` spaces): `81 × 0.834 = 67.6` (`68`) $\rightarrow$ clamped at GIRA's max **`43` docks** *(this upper clamp on a few dense central hubs explains why total docks equal `1,919` instead of `1,989`)*.
* **Trindade Central Anchor:** The depot is dynamically assigned to the station nearest OSM-geocoded Metro Trindade (`(105, 66)`).

#### System Constraints:
1. **Station Capacity:** `0 <= B_i(t) <= C_i` (`10 <= C_i <= 43`) for all stations `i` and ticks `t`.
2. **Van Payload:** `0 <= L_v(t) <= C_van` (`C_van = 18` bikes) for all vans `v`.
3. **Walking Radius Cutoff:** Commuters only consider stations within `R_walk = 4` blocks (`12 cells = 560 m`) from origin. If no station has a bike with `>= 20%` battery, the user balks immediately.
4. **Shift Budget Ceiling:**
   ```
   Cumulative Shift OPEX(t) = 
         (Van Blocks Driven × 0.15 €)
       + (Bicycles Handled  × 0.12 €)
       + (Incentives Paid   × 0.25 €)

   Hard Budget Limit: Cumulative OPEX <= 180.00 EUR
   ```
   When `Cumulative OPEX >= 180.00 EUR`, vans immediately return to the central depot and stop operating, and all user incentive offers are disabled.

---

## 2. System Architecture & Dynamics

### 2.1 Entities & Concrete Attributes
* **Commuters (`People`):**
  * `id` (`int`): Unique commuter identifier.
  * `origin_coord`, `dest_coord` (`Tuple[int, int]`): Continuous/grid coordinates of spawn and target.
  * `assigned_origin_station_id`, `assigned_dest_station_id` (`int`): Selected stations.
  * `current_bike` (`Optional[Bike]`): Pointer to checked out bicycle instance while riding (`None` otherwise).
  * `walking_distance` (`float`): Accumulated access walking distance from spawn to origin dock.
  * `excess_access_walk` (`float`): Extra walking distance if forced to use a 2nd/3rd station option instead of the closest station.
  * `involuntary_detour_bike` (`float`): Extra cycling distance caused by a saturated destination dock (0 if diversion was due to a voluntary incentive).
  * `waiting_time` (`int`): Accumulated ticks spent waiting at an empty origin station.
  * `patience_threshold` (`int`): Maximum waiting tolerance (default: 5 ticks/minutes).
  * `state` (`CommuterState` Enum): `IDLE_UNSPAWNED`, `WALKING_TO_ORIGIN`, `WAITING_AT_STATION`, `RIDING`, `REROUTING_BIKING`, `SATISFIED`, `BALKED`.
* **Rebalancing Vans:**
  * `id` (`int`): Unique vehicle identifier (2 vans deployed).
  * `position_coord` (`Tuple[int, int]`): Current location on the road network (initializes at depot `(16, 16)`).
  * `max_capacity` (`int`): 18 bicycles cargo limit (`C_van`).
  * `loaded_bikes` (`List[Bike]`): Collection of bicycle instances currently secured in cargo hold.
  * `target_station_id` (`Optional[int]`): Destination station of current dispatch.
  * `target_action` (`str`): `"LOAD"`, `"UNLOAD"`, or `"IDLE"`.
  * `planned_route` (`List[Tuple[int, int]]`): Waypoints along road corridors toward target.
  * `state` (`VanState` Enum): `IDLE_AT_DEPOT`, `EN_ROUTE_PICKUP`, `LOADING_BIKES`, `EN_ROUTE_DROPOFF`, `UNLOADING_BIKES`.
* **Stations:**
  * `id` (`int`): Unique station identifier (`0` to `N - 1`, `N = 102`).
  * `position_coord` (`Tuple[int, int]`): Fixed coordinates at land road intersections (`x % 3 == 0 and y % 3 == 0`).
  * `capacity` (`int`): Physical dock berths (`C_i`, `10` to `43` berths scaled from Porto parking clusters).
  * `docked_bikes` (`List[Bike]`): Collection of bicycle instances currently locked in docks.
  * `occupied_docks` (property): Number of docked bikes (`len(docked_bikes)`).
  * `zone_type` (`str`): `"RESIDENTIAL"`, `"CENTRAL"`, `"UNIVERSITY"`, `"TRANSPORT_HUB"`, or `"BUSINESS_OFFICE"`.
  * `cumulative_starvation_time` (`int`): Total minutes spent with `occupied_docks == 0`.
  * `cumulative_saturation_time` (`int`): Total minutes spent with `occupied_docks == capacity`.
* **Bicycles:**
  * `id` (`int`): Unique bicycle identifier (`~766` bikes total, initialized at `~40.2%` station capacity, 100% SoC).
  * `battery_soc` (`float`): State of charge percentage (`0.0%` to `100.0%`).
  * `is_charging` (`bool`): Active charging flag when docked with `battery_soc < 100.0%`.
* **Road Grid & Manhattan Corridor Routing:**
  * `181 x 181` cell grid (coordinates `0` to `180`) composed of `60 x 60` uniform `2 x 2` building blocks (3,600 blocks) bounded by 1-cell road corridors where `(x % 3 == 0) or (y % 3 == 0)`.
  * **Navigation Rule:** Agents travel strictly along road lines using step corridor routing (BFS along `road_adjacency`). Diagonal traversal across block interiors is strictly prohibited.

---

### 2.2 Movement Speeds & Battery Kinetics
* **Walking Speed:** `2 cells/min` (`2/3` block/min, `~5.6 km/h`).
* **Cycling Speed:** `6 cells/min` (`2` blocks/min, `~16.8 km/h`).
* **Van Speed:** `12 cells/min` (`4` blocks/min, `~33.6 km/h`, twice the speed of a bicycle).
* **Battery Discharge:** Constant `1.0%` SoC drain per `140 m` block (`1/3 %` per cell).
* **Battery Recharge:** When docked, recharges at `0.5%` SoC per minute (`+30%` per hour). Bikes with `< 20%` SoC cannot be checked out.

---

### 2.3 Contended Resources & Capacity Rules
1. **E-Bikes:** Checked out at origin from `docked_bikes` (requires `len(docked_bikes) >= 1` and at least one bike with `battery_soc >= 20%`), locked during ride, added to `docked_bikes` at destination. Vans load batches from surplus stations and unload into deficit stations.
2. **Station Docks:** Berth seized upon return or van delivery; released upon checkout or van pickup. Requires `len(docked_bikes) < capacity`.
3. **Mass Conservation:**
   ```
   Next Station Inventory = 
         Current Bikes
       - Commuter Checkouts + Commuter Returns
       + Van Unloads        - Van Loads

   (Clamped between 0 and physical Station Capacity C_i)
   ```

---

### 2.4 System States & State Transitions

```mermaid
stateDiagram-v2
    [*] --> IDLE_UNSPAWNED
    IDLE_UNSPAWNED --> AppFilter: User Spawn Event (Poisson)
    
    state AppFilter <<choice>>
    AppFilter --> BALKED: No stations in R_walk with bikes (App Balk)
    AppFilter --> WALKING_TO_ORIGIN: Nearest Station s* Selected
    
    WALKING_TO_ORIGIN --> DockArrival: Arrive at s*
    state DockArrival <<choice>>
    DockArrival --> RIDING: Bike available (Checkout)
    DockArrival --> WAITING_AT_STATION: Station starved (Stockout)
    
    WAITING_AT_STATION --> BALKED: Waiting Time > Patience Threshold (5 min)
    WAITING_AT_STATION --> RIDING: Bike returned by another rider
    
    RIDING --> DestCheck: Arrive near destination s_dest
    state DestCheck <<choice>>
    DestCheck --> REROUTING_BIKING: Accept Incentive OR s_dest Full
    DestCheck --> SATISFIED: Dock available at s_dest (Return)
    
    REROUTING_BIKING --> SATISFIED: Arrive and dock at s_alt
    
    SATISFIED --> [*]
    BALKED --> [*]
```

---

## 3. Commuter Behavior & Stochastic Generation

### 3.1 Spatial Grid Zoning & Commuter Inflow
The `181 x 181` grid reflects Porto's urban geography across 5 functional zones:
* **Central:** Commercial, tourist, and historic center (Ribeira to Trindade corridor).
* **University:** Academic campuses (Asprela in North-East; Campo Alegre in West).
* **Transport Hubs:** Intermodal transit gateways (Trindade Central Depot, Campanhã, São Bento, Casa da Música).
* **Business / Office:** Corporate and industrial employment poles (Boavista axis, ZIP Ramalde).
* **Residential:** Primary commuter housing belts (Paranhos, Ramalde, Bonfim, Prelada, Antas, Foz).

The 12-hour operational day (720 ticks at 1 min/step) is split into 3 diurnal phases. At each tick, commuters spawn via Poisson arrival rates per zone (`np.random.poisson(lam_zone)`):

| Urban Zone | Morning Peak (07:30–09:30) | Midday Off-Peak (09:30–16:30) | Evening Peak (16:30–18:30) |
| :--- | :--- | :--- | :--- |
| **Residential** | `lam = 1.6` users/min | `lam = 0.4` users/min | `lam = 0.3` users/min |
| **Transport Hubs** | `lam = 0.8` users/min | `lam = 0.4` users/min | `lam = 0.6` users/min |
| **Central** | `lam = 0.3` users/min | `lam = 0.5` users/min | `lam = 1.2` users/min |
| **University** | `lam = 0.3` users/min | `lam = 0.4` users/min | `lam = 1.0` users/min |
| **Business / Office** | `lam = 0.2` users/min | `lam = 0.3` users/min | `lam = 0.9` users/min |

*(Shoulder hours 07:00–07:30 and 18:30–19:00 use midday baseline rates).*
*(Note: These commuter inflow arrival rates are provisional and will be calculated later using real Porto transportation data).*

---

### 3.2 Origin-Destination (O-D) Routing
Commuters sample destination zones from diurnal transition matrices:
* **Morning Peak (Inward Commute):**
  * From Residential & Transport Hubs $\rightarrow$ 40% Central, 30% University, 25% Business/Office, 5% other.
* **Evening Peak (Outward Return):**
  * From Central, University & Business/Office $\rightarrow$ 65% Residential, 25% Transport Hubs, 10% other.
* **Midday (Balanced Activity):** Distributed across commercial, university, and transit hub destinations.

*(Note: These O-D routing split percentages are provisional and will be calculated later using real Porto transportation data).*

---

### 3.3 App-Assisted Origin Selection & Balking
1. Commuter queries all stations within `R_walk = 4` blocks (`12 cells = 560 m`) that have at least 1 bike with `battery_soc >= 20%`.
2. **Greedy Choice & Access Friction:** Selects the nearest qualified station $s^*$ with an available bike (ties broken by proximity to destination).
   * If $s^*$ is the physically closest station to the spawn point ($s^* == s_{\text{closest}}$), excess walking is zero ($\Delta d_{\text{access}} = 0$).
   * If the closest station is starved ($B_{s_{\text{closest}}} == 0$), forcing the commuter to walk to a 2nd or 3rd station option, the commuter logs an excess walking penalty:
     $$\Delta d_{\text{access}} = \text{dist}(\text{origin}, s^*) - \text{dist}(\text{origin}, s_{\text{closest}})$$
3. **Immediate App Balk:** If no qualified station exists within 4 blocks (560 m), the commuter logs an unmet demand balk and immediately exits without walking.
4. **Waiting at Origin:** If bikes are taken during the access walk, the commuter waits up to 5 ticks. If a bike is returned, they unlock it; otherwise, they balk after 5 minutes.

---

### 3.4 Destination Arrival, Involuntary Detours & Incentives
When approaching destination `s_dest`:
* **Case A: Docks Available at $s_{\text{dest}}$ & No Incentive:** The commuter docks the bicycle at $s_{\text{dest}}$ and transitions to `SATISFIED`.
* **Case B: Destination Saturated ($s_{\text{dest}}$ Full):** The cyclist experiences an involuntary rejection, transitions to `REROUTING_BIKING`, and cycles to the nearest alternative station $s_{\text{alt}}$ with open berths. This imposes an **involuntary cycling detour**:
  $$d_{\text{involuntary\_detour}} = \text{dist}(s_{\text{dest}}, s_{\text{alt}})$$
  which directly degrades system performance in the objective function.
* **Case C: Incentive Offer Accepted (Voluntary Crowdsourcing):** If an incentive credit is offered to divert to a starved station $s_{\text{alt}}$:
  * **Detour Cutoff:** Commuters refuse any cycling detour greater than 4 blocks (`max_detour = 4`, 560 m).
  * **Acceptance Rule:** If detour is <= 4 blocks, commuter accepts with **70% probability** for the standard 0.25 EUR credit (scaling up to 85% for higher rewards).
  * **Incentive Neutrality Rule:** If accepted, the rider transitions to `REROUTING_BIKING` and docks at $s_{\text{alt}}$. Because this diversion was **voluntarily compensated**, it generates **zero dissatisfaction penalty** ($d_{\text{involuntary\_detour}} = 0$).

---

## 4. Rebalancing Policies & Incentive Schemes

### 4.1 Van Rebalancing Policies (Policies 0–3)
* **Policy 0: No Rebalancing (Baseline):** Vans remain parked at the Trindade depot `(105, 66)`. Measures natural system entropy and baseline unmet demand. Travel OPEX is `0.00 EUR`.
* **Policy 1: Static Periodic Route:** Vans continuously visit stations in ascending order of station ID in repeating circular loops. At each scheduled stop, the driver loads or unloads bikes toward the 50% capacity target (`S_i* = 0.5 * C_i`), constrained by van capacity.
* **Policy 2: Reactive Threshold Dispatching:** Monitored at every simulation tick:
  * *Unload Trigger:* Triggered when `B_i(t) < 0.20 * C_i` (starvation threat). Closest van carrying bikes is dispatched to unload.
  * *Load Trigger:* Triggered when `B_i(t) > 0.80 * C_i` (saturation threat). Closest van with cargo space is dispatched to load toward 50%.
  * *Destination Pairing:* Upon loading bikes at a saturated station, the van's next target is immediately assigned to the nearest starved station (`B_j(t) < 0.20 * C_j`) to unload. If no station is starved, the van returns to the depot.
* **Policy 3: Proactive Schedule-Driven Dispatching:** Knowing peak hours in advance, vans reposition bikes 20 minutes before peak commute surges:
  * At `t = 10` (07:10 AM, pre-morning peak): Vans load surplus bikes from Central and University transit hubs and transfer them to Residential origin stations.
  * At `t = 580` (16:40 PM, pre-evening peak): Vans load surplus bikes from Residential stations and deliver them to Central and University stations.
* *Handling Labor:* Loading or unloading takes 35 seconds per bike (~0.58 ticks; cost: `0.12 EUR / bike`).

---

### 4.2 User Incentive Schemes (Schemes 0–3)
* **Scheme 0: No Incentives:** Commuters always travel to their primary destination.
* **Scheme 1: Flat Credit:** 0.25 EUR credit awarded for returning to a starved station (`< 20%`) or unlocking from a saturated station (`> 80%`).
* **Scheme 2: Dynamic Tiered Bonus:**
  * Base credit: 0.25 EUR.
  * Urgency bonus: +0.15 EUR if station is severely starved (`< 10%`) or saturated (`> 90%`).
  * Detour compensation: +0.10 EUR per additional block walked beyond 1 block.
* **Scheme 3: Hybrid Coordination:** Crowdsourced incentives are active strictly in peripheral Residential zones. Physical vans are dedicated exclusively to Central and University corridors and never enter Residential zones.

---

### 4.3 Performance Evaluation & KPIs
* **Scenario Matrix:** Full 4 x 4 matrix (16 scenarios) evaluated over 30 Monte Carlo random seeds.
* **Primary KPI - Cost Efficiency Ratio:**
  ```
  Cost per Prevented Failure (EUR) = 
        Total Budget Spent (EUR)
      ---------------------------------------------------------
      Unmet Demand (Baseline P0) - Unmet Demand (Current Policy)
  ```
* **Secondary KPIs:**
  * *System Service Level (%):*
    ```
    Service Level (%) = 
             Completed Commuter Trips
      --------------------------------------- × 100%
      Completed Trips + Total Unmet Demand
    ```
  * *Station Starvation & Saturation Duration:* Total minutes spent at `B_i == 0` and `B_i == C_i`.
  * *Average Involuntary Detour:* Mean excess blocks cycled per rejected rider (excluding voluntary incentive diversions).
  * *Average Excess Access Walk:* Mean extra blocks walked on foot by riders forced to use a 2nd/3rd station.
  * *Van Yield:* Repositioned bikes per block driven.

---

## 5. Master Parameters & Calibrated Values

| Parameter | Value | Unit | Description |
| :--- | :--- | :--- | :--- |
| **Grid Dimensions** | `181 x 181` | Cells | 2D city environment (0 to 180) over 8.4 × 8.4 km (`~46.7 m/cell`) |
| **Block Size** | `2 x 2` | Cells | 60 × 60 blocks (`140 m/block`) bounded by roads (`x%3==0 \| y%3==0`) |
| **Total Stations** | `102` | Nodes | Derived from Lisbon GIRA inside 8.4 × 8.4 km; clustered from 184 Porto spots |
| **Station Capacity (`C_i`)**| `10 - 43` | Berths | Scaled from Porto spot clusters to GIRA bounds (`mean 18.8`) |
| **Total Bicycle Fleet** | `766` | Bikes | Initialized uniformly at `~40.2%` station capacity (GIRA 07:00 mean) |
| **Rebalancing Vans** | `2` | Vehicles | Active service fleet (starts at Trindade depot `(105, 66)`) |
| **Van Cargo Capacity** | `18` | Bikes | Maximum bicycles onboard a van |
| **Shift Duration** | `17` (1020) | Hours (Ticks)| 07:00 to 00:00 operational window (1 tick = 1 min) |
| **Budget Limit (`B_max`)** | `180.00` | EUR | Operational shift spending ceiling |
| **Van Driving Cost** | `0.15` | EUR / block | Fuel, driver wage, and maintenance per 140 m block (`0.05 EUR/cell`) |
| **Handling Labor Cost** | `0.12` | EUR / bike | 35 seconds driver handling time to latch/unlatch |
| **Flat Incentive Reward** | `0.25` | EUR / trip | Credit per diverted commuter drop-off |
| **Van Speed** | `12` (`4`) | Cells (`Blocks`) / tick | ~33.6 km/h urban driving speed |
| **Cycling Speed** | `6` (`2`) | Cells (`Blocks`) / tick | ~16.8 km/h urban riding pace |
| **Walking Speed** | `2` (`2/3`) | Cells (`Blocks`) / tick | ~5.6 km/h walking speed |
| **Walking Radius Cutoff**| `4` (`12`) | Blocks (`Cells`) | 560 m maximum access walking distance (`R_walk`) |
| **Max Detour Tolerance**| `4` (`12`) | Blocks (`Cells`) | 560 m maximum detour cycling accepted for incentives |
| **Patience Threshold** | `5` | Minutes | Maximum wait at empty origin before balking |
| **Objective Weight (Access Walk)**| `0.5` | Weight | `gamma_access` penalty per excess access walk block |
| **Objective Weight (Detour Bike)**| `0.5` | Weight | `gamma_detour` penalty per involuntary cycling detour block |
| **Objective Weight (Wait)**| `0.2` | Weight | `gamma_wait` penalty per minute waiting at docks |
| **Target Fill Ratio** | `0.50` | Ratio | 50% capacity target during rebalancing (`S_i*`) |
| **Starvation Trigger** | `0.20` | Ratio | Low-inventory trigger (20% capacity) |
| **Saturation Trigger** | `0.80` | Ratio | High-inventory trigger (80% capacity) |
| **Battery Discharge** | `1.0%` | SoC / block | Linear drain per 140 m block (`1/3%` per cell) |
| **Battery Recharge** | `0.5%` | SoC / min | Dock charging rate (+1.0% SoC every 2 min) |
| **Min Operational SoC** | `20.0%` | % | Minimum battery required for commuter checkout |

---

## 6. Implementation Notes & Guidelines

* **Modern Mesa 3.x Conventions:**
  * All agents subclass `mesa.Agent` and call `super().__init__(model)`.
  * Legacy schedulers (`RandomActivation`, `BaseScheduler`) are prohibited. Use `self.agents_by_type[CommuterAgent].shuffle_do("step")`, `self.agents_by_type[VanAgent].shuffle_do("step")`, and `self.agents_by_type[StationAgent].do("step")`.
  * Filter collections using native `AgentSet` functions (`select`, `filter`) rather than manual loops.
  * Collect metrics via `mesa.DataCollector`.
* **SolaraViz Dashboard Specification:**
  1. **Animated Grid Canvas:** `181 x 181` cell grid displaying `60 x 60` blocks via cached background layers. Stations drawn with fill glyphs (Green if `20% <= fill <= 80%`, Red if `< 20%` or `> 80%`). Commuters rendered as color-coded dots (walking vs. riding). Vans rendered as vehicle icons displaying current payload (`L_v / 18`).
  2. **Interactive Runtime Controls:** Dropdown menus allowing dynamic runtime selection of `Van Policy` (0–3) and `Incentive Scheme` (0–3). Play/Pause, Step button, and execution speed slider (1 to 60 steps/second).
  3. **Header Clock & Status Panel:** Displays 12-hour clock (07:00–19:00), active phase (`Morning Peak`, `Midday`, `Evening Peak`), cumulative OPEX counter (`spent / 180.00 EUR` with exhaustion badge), and total unmet demand.
  4. **Live Real-Time Charts:** Real-time streaming line plot of cumulative OPEX vs. 180 € ceiling, and active starved/saturated station counts.
* **Batch Runner Experiments:**
  * Headless parameter sweeps using `mesa.batch_run` parallelized over CPU cores, executing 30 iterations for each of the 16 scenario combinations to export CSV metrics for statistical validation.

---

## 7. Phased Implementation Roadmap

* **Step 1 - Urban Spatial Grid, Zoning & Road Network:**
  Construct the `181 x 181` spatial grid environment (coordinates 0 to 180), defining `60 x 60` uniform `2 x 2` building blocks (3,600 blocks @ ~140 m/block), perimeter road corridors along block boundaries where `(x % 3 == 0) or (y % 3 == 0)`, and categorical urban zones from OSM Nominatim geometries. Implement Manhattan corridor road navigation ensuring all agent movements are strictly restricted to road coordinates with zero diagonal traversal through blocks.

* **Step 2 - Docking Station Infrastructure & Capacity Management:**  
  Instantiate `N = 102` docking stations (derived from Lisbon GIRA inside 8.4 × 8.4 km) clustered from Porto's `184` real parking spots (`[10, 43]` berths per station) placed strictly at land road intersections, initialized uniformly at `~40.2%` occupancy (`766` bikes across `1,919` docks). Implement dock occupancy tracking via `docked_bikes` list, check-in and check-out capacity bounds (`0 <= len(docked_bikes) <= C_i`), and monitoring for station starvation (`occupied_docks == 0`) and saturation (`occupied_docks == C_i`) durations.

* **Step 3 - E-Bike Fleet, Battery Dynamics & Charging Lifecycle:**  
  Initialize the e-bike fleet (`766` bikes at `~40.2%` station capacity, 100% SoC), tracking individual battery State of Charge (`0.0%` to `100.0%`). Implement a constant `1.0%` battery discharge per 140 m block (`1/3%` per cell), linear dock recharging (`+0.5%` SoC per minute), and enforce the operational cutoff rule preventing bikes with less than 20% charge from being unlocked by commuters.

* **Step 4 - Commuter Spawn, Zoning OD Demands & App Decision Logic:**  
  Generate commuter arrivals according to time-phased Poisson arrival rates per zone and sample trip destinations using diurnal origin-destination transition matrices for morning and evening peaks. Implement pre-trip app logic that checks stations with charged bikes within a 4-block (560 m) walking radius, greedily selects the nearest valid origin dock, or logs an immediate app balk if no stations qualify.

* **Step 5 - Commuter Trip Execution, Riding Kinetics & Detour Handling:**  
  Model commuter progression from walking to unlocking a bike, cycling along road networks at 6 cells/minute (2 blocks/minute) toward the destination dock, and handling destination saturation. If the target dock is full upon arrival, transition to `REROUTING_BIKING` to cycle to alternative nearby stations and log involuntary cycling detour distance (if rejected by a full dock), excess access walk distance, wait times, and total unmet demand.

* **Step 6 - Economic Engine, OPEX Accounting & Shift Budget Enforcement:**  
  Implement real-time operational expenditure tracking accounting for van travel (`0.15 EUR/block`), bike handling labor (`0.12 EUR/bike`), and incentive payouts (`0.25 EUR/trip`). Enforce the strict 180.00 EUR shift budget ceiling, automatically returning vans to the depot `(105, 66)` and disabling incentive programs if the cap is reached.

* **Step 7 - Rebalancing Van Fleet Logistics & Cargo Servicing:**  
  Deploy the service fleet of 2 rebalancing vans with physical capacities of 18 bicycles each stored in `loaded_bikes`, driving at 12 cells/minute (4 blocks/minute) strictly along road corridors from depot `(105, 66)`. Implement vehicle routing, batch loading at surplus stations, and batch unloading at deficit stations, accurately accounting for physical handling delays (35s per bike) and vehicle capacity bounds.

* **Step 8 - Van Dispatching Policies:**  
  Implement the modular rebalancing policies: baseline inactive fleet at depot (Policy 0), fixed circular schedule visiting stations in ascending ID order (Policy 1), reactive threshold dispatching triggered when stations reach `< 20%` or `> 80%` capacity with nearest-starved pairing (Policy 2), and proactive schedule-driven dispatching that repositions bikes 20 minutes before peak commute surges (Policy 3).

* **Step 9 - Crowdsourced User Incentive Schemes & Hybrid Coordination:**  
  Implement commuter incentive mechanisms: baseline without incentives (Scheme 0), flat credit of 0.25 EUR (Scheme 1), dynamic tiered bonus scaling with station deficit and detour length (Scheme 2), and hybrid coordination where incentives handle peripheral residential zones while service vans target central arterial corridors (Scheme 3).

* **Step 10 - Interactive Dashboard, Verification Battery & Batch Experiments:**  
  Integrate an interactive SolaraViz dashboard featuring live grid animations with color-coded station fill gauges, runtime policy dropdowns, clock controls, and real-time budget plots. Implement an automated invariant verification test suite and configure multi-core batch runs across the 4 x 4 scenario matrix with 30 replications to evaluate cost efficiency and service levels.

---
*End of Simplified Blueprint Specification.*
