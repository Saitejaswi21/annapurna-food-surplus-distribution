"""Main Streamlit application for Annapurna — Save Food, Share Happiness."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

# Ensure project root is on sys.path regardless of launch directory
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.analytics import ImpactLedger, compute_impact_metrics
from src.data import generate_seed_dataset
from src.solver import optimize_routes, solve_matching
from src.ui.styles import inject_custom_css, render_waste_avoided_banner
from src.ui.tab_agents_hub import render_agents_hub_tab
from src.ui.tab_impact import render_impact_tab
from src.ui.tab_intake import render_intake_tab
from src.ui.tab_matching import render_matching_tab
from src.ui.tab_routes import render_routes_tab

load_dotenv()

st.set_page_config(
    page_title="Annapurna — Save Food, Share Happiness",
    page_icon="🍲",
    layout="wide",
    initial_sidebar_state="expanded",
)

_CITY_PRESETS: dict[str, tuple[float, float]] = {
    "Delhi NCR": (28.6139, 77.2090),
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Chandigarh": (30.7333, 76.7794),
    "Hyderabad": (17.3850, 78.4867),
}


def _init_state(city_name: str, lat: float, lon: float, seed: int) -> None:
    dataset = generate_seed_dataset(
        city_name=city_name,
        center_lat=lat,
        center_lon=lon,
        seed=seed,
    )
    st.session_state["dataset_meta"] = (city_name, seed)
    st.session_state["reference_time"] = dataset.reference_time
    st.session_state["donors"] = dataset.donors
    st.session_state["batches"] = list(dataset.batches)
    st.session_state["ngos"] = dataset.ngos
    st.session_state["vehicles"] = dataset.vehicles
    st.session_state["match_result"] = None
    st.session_state["route_result"] = None
    st.session_state["current_impact"] = None
    st.session_state["pending_intake"] = None
    st.session_state.setdefault("intake_raw_text", "")


def main() -> None:
    inject_custom_css()
    ledger = ImpactLedger(db_path=PROJECT_ROOT / "data" / "impact_ledger.db")

    with st.sidebar:
        st.markdown(
            """
            <div class="sidebar-brand-card">
                <div class="sidebar-brand-row">
                    <div style="font-size:2rem; line-height:1;">🍲</div>
                    <div>
                        <div class="sidebar-brand-title">Annapurna</div>
                        <div class="sidebar-brand-tagline">Save Food, Share Happiness</div>
                    </div>
                </div>
                <div class="emoji-parade" aria-hidden="true">
                    <span>🍛</span><span>🥘</span><span>🫓</span><span>🥗</span><span>🍮</span><span>🚚</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.header("🎛️ Optimization Controls")
        city_name = st.selectbox("Operating City", list(_CITY_PRESETS.keys()), index=0)
        center_lat, center_lon = _CITY_PRESETS[city_name]
        seed = st.number_input("Scenario Seed", min_value=1, max_value=9999, value=42, step=1)

        if (
            "dataset_meta" not in st.session_state
            or st.session_state["dataset_meta"] != (city_name, int(seed))
        ):
            _init_state(city_name, center_lat, center_lon, int(seed))

        if st.button("Reset Seed Pool", width="stretch"):
            _init_state(city_name, center_lat, center_lon, int(seed))
            st.rerun()

        st.divider()
        max_travel_km = st.slider("Max Travel Radius (km)", min_value=3.0, max_value=35.0, value=18.0, step=1.0)
        alpha = st.slider("Distance Penalty (alpha)", min_value=0.0, max_value=0.5, value=0.08, step=0.01)
        min_batch_kg = st.slider("Min Viable Pickup (kg)", min_value=2.0, max_value=25.0, value=5.0, step=1.0)
        urban_speed_kmh = st.slider("Urban Avg Speed (km/h)", min_value=12.0, max_value=40.0, value=22.0, step=1.0)
        max_vehicles = len(st.session_state["vehicles"])
        fleet_size = st.slider("Active Pickup Fleet", min_value=1, max_value=max_vehicles, value=max_vehicles, step=1)

        st.divider()
        gemini_ready = bool(os.getenv("GEMINI_API_KEY", "").strip())
        st.caption(f"Gemini API: {'Configured' if gemini_ready else 'Offline Fallback Mode'}")

    def run_pipeline() -> None:
        ref_time = st.session_state["reference_time"]
        batches = st.session_state["batches"]
        donors = st.session_state["donors"]
        ngos = st.session_state["ngos"]
        vehicles = st.session_state["vehicles"][:fleet_size]

        match_res = solve_matching(
            batches=batches,
            donors=donors,
            ngos=ngos,
            max_travel_km=max_travel_km,
            distance_penalty_alpha=alpha,
            min_viable_batch_kg=min_batch_kg,
            urban_speed_kmh=urban_speed_kmh,
            reference_time=ref_time,
        )
        route_res = optimize_routes(
            allocations=match_res.allocations,
            donors=donors,
            ngos=ngos,
            vehicles=vehicles,
            urban_speed_kmh=urban_speed_kmh,
        )
        dropped_ids = {d.allocation_id for d in route_res.dropped_allocations}
        impact = compute_impact_metrics(
            batches=batches,
            allocations=match_res.allocations,
            routes=route_res.routes,
            dropped_allocation_ids=dropped_ids,
        )
        ledger.record_run(impact)

        st.session_state["match_result"] = match_res
        st.session_state["route_result"] = route_res
        st.session_state["current_impact"] = impact

    # Auto-run once on initial load so the dashboard is immediately populated with real solver results
    if st.session_state.get("match_result") is None:
        run_pipeline()

    cumulative = ledger.get_cumulative_summary()
    render_waste_avoided_banner(st.session_state.get("current_impact"), cumulative, city_name)

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "🤖 1. AI Agents Hub",
            "📥 2. AI Surplus Intake",
            "⚖️ 3. Matching & Constraints",
            "🗺️ 4. Pickup Routes Map",
            "📊 5. Impact & What-If Simulator",
        ]
    )

    with tab1:
        render_agents_hub_tab(
            ledger=ledger,
            max_travel_km=max_travel_km,
            alpha=alpha,
            min_batch_kg=min_batch_kg,
            urban_speed_kmh=urban_speed_kmh,
            fleet_size=fleet_size,
        )
    with tab2:
        render_intake_tab(st.session_state["reference_time"])
    with tab3:
        render_matching_tab(on_run_optimization=run_pipeline)
    with tab4:
        render_routes_tab(center_lat, center_lon)
    with tab5:
        render_impact_tab(
            ledger=ledger,
            reference_time=st.session_state["reference_time"],
            max_travel_km=max_travel_km,
            alpha=alpha,
            urban_speed_kmh=urban_speed_kmh,
            fleet_size=fleet_size,
        )


if __name__ == "__main__":
    main()
