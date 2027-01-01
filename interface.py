"""
interface.py - Connection between all .py files, where the modelling 
            of the agents behaviour and visualization of the simulation takes place.
"""

import html
import io
import re
import time
from typing import Optional
from PIL import Image
import numpy as np
import solara
import mesa
from matplotlib.figure import Figure
from matplotlib.patches import Patch, Rectangle
from matplotlib.lines import Line2D
from agents import Person
from constants import (
    BASEMAP_PATH,
    BLOCK_SIZE,
    ROAD_INTERVAL,
    ZONE_BUSINESS_OFFICE,
    ZONE_CENTRAL,
    ZONE_RESIDENTIAL,
    ZONE_TRANSPORT_HUB,
    ZONE_UNIVERSITY,
    ZONE_WATER,
    NUM_VANS,
)
from colors import (
    COLOR_DEPOT,
    COLOR_DEPOT_HOVER,
    COLOR_GRID_LINE,
    COLOR_ROAD,
    COLOR_STATION,
    COLOR_STATION_HOVER,
    COLOR_TOOLTIP_BG,
    COLOR_TOOLTIP_DEPOT_STROKE,
    COLOR_TOOLTIP_DEPOT_TEXT,
    COLOR_TOOLTIP_STROKE,
    COLOR_TOOLTIP_TEXT,
    ZONE_COLORS,
)
from model import BikeSharingModel
from policies import POLICIES

# Load Real Cartographic Basemap (Porto) if present
_BASEMAP_IMG = None
if BASEMAP_PATH.exists():
    try:
        _raw_img = Image.open(BASEMAP_PATH)
        _BASEMAP_IMG = np.flipud(np.array(_raw_img))
    except Exception:
        _BASEMAP_IMG = None

# In-memory cache of pre-baked static map + 60x60 zone blocks (keyed by opacity & grid dimensions)
_BG_CACHE: dict[tuple, np.ndarray] = {}


def _get_static_basemap_bg(grid, block_opacity: float) -> Optional[np.ndarray]:
    """Pre-renders static Porto basemap + 60x60 zone blocks once per opacity value."""
    if _BASEMAP_IMG is None:
        return None
    key = (round(float(block_opacity), 2), grid.width, grid.height, ROAD_INTERVAL)
    if key in _BG_CACHE:
        return _BG_CACHE[key]

    fig_bg = Figure(figsize=(8.0, 8.0), dpi=150)
    ax_bg = fig_bg.add_axes([0, 0, 1, 1])
    ax_bg.imshow(
        _BASEMAP_IMG,
        origin="lower",
        extent=(-0.5, grid.width - 0.5, -0.5, grid.height - 0.5),
        zorder=1,
    )

    margin = 0.20
    n_blocks_x = grid.width // ROAD_INTERVAL
    n_blocks_y = grid.height // ROAD_INTERVAL
    for bx in range(n_blocks_x):
        for by in range(n_blocks_y):
            cx = ROAD_INTERVAL * bx + 1
            cy = ROAD_INTERVAL * by + 1
            zone = grid.zone_map[cy, cx]
            if zone == ZONE_WATER or zone not in ZONE_COLORS:
                continue
            hex_col = ZONE_COLORS[zone]
            ax_bg.add_patch(
                Rectangle(
                    (ROAD_INTERVAL * bx + 1 - 0.5 + margin, ROAD_INTERVAL * by + 1 - 0.5 + margin),
                    BLOCK_SIZE - 2 * margin,
                    BLOCK_SIZE - 2 * margin,
                    facecolor=hex_col,
                    edgecolor=hex_col,
                    alpha=block_opacity,
                    linewidth=0.35,
                    zorder=2,
                )
            )

    ax_bg.set_xlim(-0.5, grid.width - 0.5)
    ax_bg.set_ylim(-0.5, grid.height - 0.5)
    ax_bg.set_axis_off()

    buf = io.BytesIO()
    fig_bg.savefig(buf, format="png", dpi=150)
    buf.seek(0)
    bg_arr = np.flipud(np.array(Image.open(buf)))
    _BG_CACHE[key] = bg_arr
    return bg_arr


@solara.component
def MapView(model, tick: int = 0, show_basemap: bool = True, block_opacity: float = 0.40):
    """Renders the 181x181 Porto Map (60x60 blocks @ 140 m/block) with background caching."""
    grid = model.grid
    fig = Figure(figsize=(8.5, 7.0), dpi=110)
    ax = fig.subplots()

    # 1. Base Layer: Cached Real Cartographic Map + 60x60 Blocks OR Classic Solid Matrix
    bg_arr = _get_static_basemap_bg(grid, block_opacity) if show_basemap else None
    if bg_arr is not None:
        ax.imshow(
            bg_arr,
            origin="lower",
            extent=(-0.5, grid.width - 0.5, -0.5, grid.height - 0.5),
            zorder=1,
        )
    else:
        ax.imshow(
            grid.rgb_matrix,
            origin="lower",
            extent=(-0.5, grid.width - 0.5, -0.5, grid.height - 0.5),
            interpolation="nearest",
            zorder=1,
        )

    # 2. Data-Driven Docking Stations with Interactive GID Anchors
    station_agents_by_id = {
        ag.station_id: ag for ag in getattr(model, "station_agents", []) if ag.station_id is not None
    }
    if hasattr(grid, "stations_metadata") and grid.stations_metadata:
        for st in grid.stations_metadata:
            line = ax.plot(
                st["x"],
                st["y"],
                marker="D",
                markersize=5.2,
                color=COLOR_STATION,
                markeredgecolor="white",
                markeredgewidth=0.8,
                zorder=4,
            )[0]
            line.set_gid(f"station_{st['id']}")

    # 3. Central Fleet Depot (anchored dynamically at Trindade)
    depot_x, depot_y = getattr(grid, "depot_pos", (105, 66))
    d_line = ax.plot(
        depot_x,
        depot_y,
        marker="s",
        markersize=7.5,
        color=COLOR_DEPOT,
        markeredgecolor="black",
        markeredgewidth=1.2,
        zorder=5,
    )[0]
    d_line.set_gid("depot_station")

    people = [p for p in model.agents_by_type.get(Person, []) if p.pos is not None]
    if people:
        ax.scatter(
            [p.pos[0] for p in people],
            [p.pos[1] for p in people],
            c=[p.color for p in people],
            s=16,
            edgecolors="black",
            linewidths=0.4,
            zorder=6,
        )

    if model.vans:
        ax.scatter(
            [v.pos[0] for v in model.vans],
            [v.pos[1] for v in model.vans],
            marker="^",
            s=55,
            c="black",
            edgecolors="white",
            zorder=7,
        )

    ax.set_xlim(-0.5, grid.width - 0.5)
    ax.set_ylim(-0.5, grid.height - 0.5)
    ax.set_aspect("equal")
    tick_step = 6 * ROAD_INTERVAL  # every 6 blocks (18 cells = 840 m)
    ax.set_xticks(range(0, grid.width, tick_step))
    ax.set_yticks(range(0, grid.height, tick_step))
    ax.tick_params(axis="both", which="major", labelsize=8)
    ax.grid(color=COLOR_GRID_LINE, linestyle=":", linewidth=0.5, alpha=0.30)

    num_stations = len(grid.stations_metadata) if hasattr(grid, "stations_metadata") and grid.stations_metadata else 0

    # Compact legend covering the 5 functional zones + stations
    legend_elements = [
        Patch(facecolor=ZONE_COLORS[ZONE_RESIDENTIAL], edgecolor="grey", label="Residential"),
        Patch(facecolor=ZONE_COLORS[ZONE_CENTRAL], edgecolor="grey", label="Central"),
        Patch(facecolor=ZONE_COLORS[ZONE_UNIVERSITY], edgecolor="grey", label="University"),
        Patch(facecolor=ZONE_COLORS[ZONE_TRANSPORT_HUB], edgecolor="grey", label="Transport Hub"),
        Patch(facecolor=ZONE_COLORS[ZONE_BUSINESS_OFFICE], edgecolor="grey", label="Business / Office"),
        Patch(facecolor=COLOR_ROAD, edgecolor="grey", label="Road Corridors"),
        Line2D([0], [0], marker="D", color="w", markerfacecolor=COLOR_STATION, markeredgecolor="white", markersize=6, label=f"{num_stations} Stations"),
        Line2D([0], [0], marker="s", color="w", markerfacecolor=COLOR_DEPOT, markeredgecolor="black", markersize=7, label="Trindade Depot"),
    ]
    ax.legend(
        handles=legend_elements,
        loc="upper left",
        bbox_to_anchor=(1.01, 1.0),
        frameon=True,
        fontsize=7.5,
        borderaxespad=0.2,
        labelspacing=0.25,
        handletextpad=0.3,
        handlelength=1.0,
    )
    fig.tight_layout(pad=0.3)

    # Export to interactive SVG and inject hover tooltips for all docks
    buf = io.StringIO()
    fig.savefig(buf, format="svg", bbox_inches="tight")
    svg_str = buf.getvalue()

    # Build strictly isolated per-station hover CSS rules
    hover_rules = []
    if hasattr(grid, "stations_metadata") and grid.stations_metadata:
        for st in grid.stations_metadata:
            sid = st["id"]
            hover_rules.append(f"#station_{sid}:hover .tooltip-{sid} {{ display: inline !important; }}")
    hover_rules.append("#depot_station:hover .tooltip-depot { display: inline !important; }")

    # CSS for light, minimal, compact tooltip aesthetics
    style_css = f"""
    <style>
      [id^="station_"], #depot_station {{
        cursor: pointer;
      }}
      [id^="station_"]:hover use {{
        stroke: {COLOR_STATION_HOVER} !important;
        stroke-width: 1.6px !important;
      }}
      #depot_station:hover use {{
        stroke: {COLOR_DEPOT_HOVER} !important;
        stroke-width: 1.6px !important;
      }}
      .station-tooltip {{
        display: none;
        pointer-events: none;
      }}
      {' '.join(hover_rules)}
      .solara-svg-map-wrapper svg {{
        width: 100% !important;
        height: auto !important;
        max-width: 820px;
        display: block;
        margin: 0 auto;
      }}
    </style>
    """
    svg_str = re.sub(r"(<svg[^>]*>)", r"\1" + style_css, svg_str, count=1)

    # Inject compact light tooltip badges for all stations and depot in a single regex pass
    stations_by_gid = {}
    if hasattr(grid, "stations_metadata") and grid.stations_metadata:
        for st in grid.stations_metadata:
            sid = st["id"]
            ag = station_agents_by_id.get(sid)
            occ = ag.occupied_docks if ag else st.get("initial_bikes", 0)
            cap = ag.capacity if ag else st.get("capacity", 0)
            stations_by_gid[f"station_{sid}"] = (f"tooltip-{sid}", f"{st['name']} ({occ}/{cap})", False)
    stations_by_gid["depot_station"] = ("tooltip-depot", "Trindade Central Depot", True)

    def _inject_badge(match: re.Match) -> str:
        prefix, gid, x_s, y_s, closing = match.groups()
        info = stations_by_gid.get(gid)
        if not info:
            return match.group(0)
        cls_name, raw_label, is_depot = info
        label = html.escape(raw_label)
        x_val, y_val = float(x_s), float(y_s)
        w = max(55.0, len(raw_label) * 4.8 + 10.0)
        h = 13.5
        rx = x_val - w / 2.0
        ry = y_val - 15.5
        stroke = COLOR_TOOLTIP_DEPOT_STROKE if is_depot else COLOR_TOOLTIP_STROKE
        text_fill = COLOR_TOOLTIP_DEPOT_TEXT if is_depot else COLOR_TOOLTIP_TEXT
        weight = "600" if is_depot else "500"
        badge = (
            f'<g class="station-tooltip {cls_name}" pointer-events="none">'
            f'<rect x="{rx:.1f}" y="{ry:.1f}" width="{w:.1f}" height="{h:.1f}" rx="2.5" '
            f'fill="{COLOR_TOOLTIP_BG}" fill-opacity="0.94" stroke="{stroke}" stroke-width="0.6" '
            f'filter="drop-shadow(0 1px 2px rgba(0,0,0,0.10))"/>'
            f'<text x="{x_val:.1f}" y="{ry + 9.8:.1f}" fill="{text_fill}" font-size="7.5" '
            f'font-weight="{weight}" font-family="system-ui, -apple-system, sans-serif" '
            f'text-anchor="middle">{label}</text></g>'
        )
        return prefix + badge + closing

    tooltip_pattern = re.compile(
        r'(<g id="(station_\d+|depot_station)">.*?<use xlink:href="[^"]*" x="([0-9.]+)" y="([0-9.]+)"[^>]*/>\s*</g>\s*)(</g>)',
        re.DOTALL,
    )
    svg_str = tooltip_pattern.sub(_inject_badge, svg_str)

    with solara.Card(margin=0, elevation=1):
        solara.HTML(
            tag="div",
            classes=["solara-svg-map-wrapper"],
            unsafe_innerHTML=svg_str,
        )


@solara.component
def SolaraViz(
    model: mesa.Model,
    components: list,
    model_params: Optional[dict] = None,
    name: str = "Porto Bike Sharing Dashboard",
    play_interval: int = 20,
):
    """Solara dashboard to visualize the simulation."""
    model_ref = solara.use_reactive(model)
    step_tick = solara.use_reactive(0)
    playing = solara.use_reactive(False)
    interval = solara.use_reactive(play_interval)
    seed_val = solara.use_reactive(42)
    n_vans_val = solara.use_reactive(NUM_VANS)
    policy_val = solara.use_reactive("NoRebalancing")
    show_basemap = solara.use_reactive(True)
    block_alpha = solara.use_reactive(0.40)
    rendered = solara.use_ref(0)
    ticks_per_frame = solara.use_reactive(1)


    def mark_rendered():
        rendered.current = step_tick.value

    solara.use_effect(mark_rendered)  

    def simulation_loop():
        while playing.value and model_ref.value.running:
            for _ in range(ticks_per_frame.value):
                if model_ref.value.running:
                    model_ref.value.step()
            step_tick.value = model_ref.value.current_tick

            limit = time.time() + 5 
            while rendered.current != step_tick.value and playing.value and time.time() < limit:
                time.sleep(0.02)
            time.sleep(interval.value / 1000)

    solara.lab.use_task(simulation_loop, dependencies=[playing.value])

    def do_step():
        for _ in range(ticks_per_frame.value):
            if model_ref.value.running:
                model_ref.value.step()
        step_tick.value = model_ref.value.current_tick

    def do_reset():
        playing.value = False
        new_model = model_ref.value.__class__(
            seed=seed_val.value,
            policy=policy_val.value,
            n_vans=n_vans_val.value,
        )
        model_ref.set(new_model)
        step_tick.value = 0

    def toggle_play():
        playing.value = not playing.value

    with solara.AppBar():
        solara.AppBarTitle(name)
        solara.lab.ThemeToggle()

    with solara.Sidebar():
        with solara.Card("Controls", margin=1):
            solara.SliderInt(label="Play Interval (ms)", value=interval, min=1, max=250, step=1)
            with solara.Row(justify="space-between"):
                solara.Button(label="Reset", color="primary", on_click=do_reset)
                solara.Button(
                    label="▶" if not playing.value else "❚❚",
                    color="primary",
                    on_click=toggle_play,
                    disabled=not model_ref.value.running,
                )
                solara.Button(
                    label="Step",
                    color="primary",
                    on_click=do_step,
                    disabled=playing.value or not model_ref.value.running,
                )
            solara.SliderInt(label="Ticks per update", value=ticks_per_frame, min=1, max=30, step=1)

        with solara.Card("Model Parameters", margin=1):
            solara.SliderInt(
                label="Random Seed",
                value=seed_val,
                min=1,
                max=100,
                step=1,
                on_value=lambda v: seed_val.set(v),
            )
            solara.Select(
                            label="Van Policy",
                            value=policy_val,
                            values=["NoRebalancing", "StaticRoute", "Reactive", "Proactive"],
                            on_value=lambda v: policy_val.set(v),
                        )
            solara.SliderInt(
                label="Number of Vans",
                value=n_vans_val,
                min=0,
                max=10,
                step=1,
                on_value=lambda v: n_vans_val.set(v),
            )
            with solara.Card("Metrics", margin=1):
                m = model_ref.value
                solara.Markdown(f"""
            **Z (dissatisfaction):** {m.z:.1f}

            - Origin balks: {m.origin_balks}
            - Total balks: {m.balked}
            - Satisfied users: {m.satisfied}
            - Waiting time: {m.total_waiting_time} min
            - Excess access walk: {m.excess_walk / ROAD_INTERVAL:.1f} blocks
            - Involuntary detour cycling: {m.detour_cycling / ROAD_INTERVAL:.1f} blocks
            - Budget spent: {m.budget:.2f} EUR
            """)

        with solara.Card("Map Display", margin=1):
            solara.Checkbox(label="Real Porto Map (OpenStreetMap)", value=show_basemap)
            solara.SliderFloat(label="Block Opacity", value=block_alpha, min=0.0, max=1.0, step=0.05)

        with solara.Card("Information", margin=1):
            cur_tick = step_tick.value
            hour = 7 + cur_tick // 60
            minute = cur_tick % 60
            solara.Markdown(f"**Step / Minute:** {cur_tick} / {model_ref.value.shift_ticks}")
            solara.Markdown(f"**Simulated Clock:** {hour:02d}:{minute:02d}")
            solara.Markdown(f"**Status:** {'Running' if model_ref.value.running else 'Shift Finished (19:00)'}")

    with solara.Column(style="padding: 6px 16px; width: 100%; align-items: center; justify-content: flex-start;"):
        for comp in components:
            comp_func = comp[0] if isinstance(comp, tuple) else comp
            try:
                comp_func(model_ref.value, tick=step_tick.value, show_basemap=show_basemap.value, block_opacity=block_alpha.value)
            except TypeError:
                comp_func(model_ref.value, tick=step_tick.value)


model_params = {
    "seed": {
        "type": "SliderInt",
        "value": 42,
        "label": "Random Seed",
        "min": 1,
        "max": 100,
        "step": 1,
    },
    "n_vans": {
        "type": "SliderInt",
        "value": NUM_VANS,
        "label": "Number of Vans",
        "min": 0,
        "max": 10,
        "step": 1,
    },
    "policy": {
        "type": "Select",
        "value": "NoRebalancing",
        "label": "Van Policy",
        "values": ["NoRebalancing", "StaticRoute", "Reactive", "Proactive"],
    },
}

model = BikeSharingModel(seed=42, policy="NoRebalancing", n_vans=NUM_VANS)

page = SolaraViz(
    model=model,
    components=[MapView],
    model_params=model_params,
    name="Porto Bike Sharing Dashboard",
)
