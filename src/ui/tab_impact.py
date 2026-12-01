"""Tab 4: Impact Analytics, Category Charts & What-If Scenario Simulator UI."""

from __future__ import annotations

from datetime import datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src.analytics import ImpactLedger, compute_category_breakdown, compute_impact_metrics
from src.models.schemas import Donor, FoodBatch, ImpactMetrics, NGO, Vehicle
from src.solver import optimize_routes, solve_matching
from src.solver.matcher import MatchResult
from src.solver.router import RoutingResult


def render_impact_tab(
    ledger: ImpactLedger,
    reference_time: datetime,
    max_travel_km: float,
    alpha: float,
    urban_speed_kmh: float,
    fleet_size: int,
) -> None:
    st.subheader("📊 Impact Analytics & What-If Scenario Simulator")

    batches: list[FoodBatch] = st.session_state["batches"]
    donors: list[Donor] = st.session_state["donors"]
    ngos: list[NGO] = st.session_state["ngos"]
    vehicles: list[Vehicle] = st.session_state["vehicles"][:fleet_size]
    match_res: MatchResult | None = st.session_state.get("match_result")
    route_res: RoutingResult | None = st.session_state.get("route_result")
    metrics: ImpactMetrics | None = st.session_state.get("current_impact")

    if metrics is None or match_res is None or route_res is None:
        st.info("Run optimization in Tab 2 to inspect rescued vs. wasted analytics and run What-If simulations.")
        return

    dropped_ids = {d.allocation_id for d in route_res.dropped_allocations}
    cat_rows = compute_category_breakdown(batches, match_res.allocations, dropped_ids)

    c1, c2 = st.columns([1.4, 1.0])
    with c1:
        st.markdown("#### 🍛 Rescued vs. Unrescued Food by Category")
        fig = go.Figure(
            data=[
                go.Bar(
                    name="Rescued (kg)",
                    x=[r.food_category for r in cat_rows],
                    y=[r.rescued_kg for r in cat_rows],
                    marker_color="#1B6B45",
                ),
                go.Bar(
                    name="Unrescued / Wasted (kg)",
                    x=[r.food_category for r in cat_rows],
                    y=[r.wasted_kg for r in cat_rows],
                    marker_color="#C2410C",
                ),
            ]
        )
        fig.update_layout(barmode="stack", height=360, margin=dict(l=20, r=20, t=30, b=20), yaxis_title="Kilograms (kg)")
        st.plotly_chart(fig, width="stretch")

    with c2:
        st.markdown("#### ⚡ Routing & Food-Safety Efficiency")
        st.metric("🎯 Rescue Rate", f"{metrics.rescue_rate_pct:.1f}%")
        st.metric("🚚 Kg Rescued per km Driven", f"{metrics.kg_rescued_per_km:.2f} kg/km")
        st.metric("⏱️ Avg Shelf-Life Margin at Delivery", f"{metrics.avg_shelf_life_margin_min:.1f} min")
        st.metric("📦 Unmatched / Unrouted Surplus", f"{metrics.unmatched_kg:.1f} kg")

    st.divider()
    st.markdown("#### 🔮 What-If Scenario Simulator (Real Solver Re-Run)")
    st.caption("Simulate fleet or NGO capacity changes and observe exact solver delta in meals saved.")

    w1, w2, w3 = st.columns(3)
    add_refrig_van = w1.checkbox("Add +1 Refrigerated Van (250 kg)", value=True)
    extend_ngo_hours = w2.checkbox("Extend NGO Receiving Window (+1.5 hrs)", value=False)
    boost_ngo_capacity = w3.checkbox("Increase NGO Capacity (+25%)", value=False)

    if st.button("🔮 Simulate Scenario", type="primary"):
        sim_ngos = [
            n.model_copy(
                update={
                    "close_time": n.close_time + timedelta(minutes=90 if extend_ngo_hours else 0),
                    "capacity_kg": round(n.capacity_kg * (1.25 if boost_ngo_capacity else 1.0), 1),
                }
            )
            for n in ngos
        ]
        sim_vehicles = list(vehicles)
        if add_refrig_van and sim_vehicles:
            base_v = sim_vehicles[0]
            sim_vehicles.append(
                base_v.model_copy(
                    update={
                        "vehicle_id": "VEH-SIM",
                        "name": "Extra Refrigerated Van (Sim)",
                        "driver_name": "Sim Volunteer",
                        "max_payload_kg": 250.0,
                        "is_refrigerated": True,
                    }
                )
            )

        sim_match = solve_matching(
            batches=batches,
            donors=donors,
            ngos=sim_ngos,
            max_travel_km=max_travel_km,
            distance_penalty_alpha=alpha,
            urban_speed_kmh=urban_speed_kmh,
            reference_time=reference_time,
        )
        sim_route = optimize_routes(
            allocations=sim_match.allocations,
            donors=donors,
            ngos=sim_ngos,
            vehicles=sim_vehicles,
            urban_speed_kmh=urban_speed_kmh,
        )
        sim_dropped = {d.allocation_id for d in sim_route.dropped_allocations}
        sim_metrics = compute_impact_metrics(
            batches=batches,
            allocations=sim_match.allocations,
            routes=sim_route.routes,
            dropped_allocation_ids=sim_dropped,
        )

        delta_kg = round(sim_metrics.food_rescued_kg - metrics.food_rescued_kg, 1)
        delta_meals = sim_metrics.estimated_meals_served - metrics.estimated_meals_served
        delta_co2 = round(sim_metrics.co2e_avoided_kg - metrics.co2e_avoided_kg, 1)

        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Simulated Rescued", f"{sim_metrics.food_rescued_kg:.1f} kg", delta=f"{delta_kg:+.1f} kg")
        s2.metric("Simulated Meals", f"{sim_metrics.estimated_meals_served:,}", delta=f"{delta_meals:+,} meals")
        s3.metric("Simulated CO2e Avoided", f"{sim_metrics.co2e_avoided_kg:.1f} kg", delta=f"{delta_co2:+.1f} kg")
        s4.metric("Simulated Rescue Rate", f"{sim_metrics.rescue_rate_pct:.1f}%", delta=f"{sim_metrics.rescue_rate_pct - metrics.rescue_rate_pct:+.1f}%")

    st.divider()
    with st.expander("Persistent Dispatch Ledger History"):
        history = ledger.get_run_history(limit=25)
        if history:
            h_df = pd.DataFrame(
                [
                    {
                        "Run ID": h.run_id,
                        "Timestamp": h.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                        "Rescued (kg)": h.food_rescued_kg,
                        "Rescue Rate (%)": h.rescue_rate_pct,
                        "Meals": h.estimated_meals_served,
                        "CO2e Avoided (kg)": h.co2e_avoided_kg,
                        "Value Saved (INR)": h.economic_value_saved_inr,
                        "Distance (km)": h.total_route_distance_km,
                    }
                    for h in history
                ]
            )
            st.dataframe(h_df, width="stretch", hide_index=True)
            if st.button("Clear Cumulative Ledger"):
                ledger.reset()
                st.rerun()
        else:
            st.caption("No dispatch runs recorded yet.")
