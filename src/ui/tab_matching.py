"""Tab 2: OR-Tools MILP Matching & Constraint Diagnostics UI."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.models.schemas import Donor, FoodBatch, NGO
from src.solver.matcher import MatchResult
from src.solver.router import RoutingResult


def render_matching_tab(on_run_optimization) -> None:
    st.subheader("⚖️ Donor-to-NGO MILP Matching & Constraint Diagnostics")
    st.caption(
        "Adjust constraints in the left sidebar (`Max Travel Radius`, `Distance Penalty α`, "
        "`Urban Speed`, `Fleet Size`) and run the OR-Tools MILP + VRPTW pipeline."
    )

    col_btn, col_info = st.columns([1.2, 2.8])
    if col_btn.button("🚀 Run Optimization (MILP + VRPTW)", type="primary", width="stretch"):
        on_run_optimization()
        st.toast("Optimization complete! Matches, routes & meals updated.", icon="🍲")

    match_res: MatchResult | None = st.session_state.get("match_result")
    route_res: RoutingResult | None = st.session_state.get("route_result")

    if match_res is None:
        col_info.info("Click **Run Optimization (MILP + VRPTW)** to compute optimal donor-NGO matches and vehicle routes.")
    else:
        col_info.success(
            f"MILP Status: **{match_res.solver_status}** ({match_res.solve_time_ms:.1f} ms) | "
            f"Matched: **{match_res.total_matched_kg:.1f} / {match_res.total_surplus_kg:.1f} kg** | "
            f"VRPTW Status: **{route_res.status if route_res else 'N/A'}** "
            f"({route_res.solve_time_ms if route_res else 0.0:.1f} ms)"
        )

        st.markdown("#### Matched Donor-to-NGO Allocations")
        if match_res.allocations:
            alloc_df = pd.DataFrame(
                [
                    {
                        "Allocation": a.allocation_id,
                        "Batch": a.batch_id,
                        "Donor": a.donor_name,
                        "Food Item": a.food_name,
                        "Diet": "🌿 Veg" if a.dietary_type == "veg" else "🍗 Non-Veg",
                        "NGO": a.ngo_name,
                        "Allocated (kg)": a.allocated_kg,
                        "Urgency": a.urgency_weight,
                        "Distance (km)": a.distance_km,
                        "Est. Transit (min)": a.estimated_travel_min,
                        "Expires At": a.expiry_time.strftime("%H:%M"),
                    }
                    for a in match_res.allocations
                ]
            )
            st.dataframe(alloc_df, width="stretch", hide_index=True)
        else:
            st.warning("No feasible Donor-to-NGO allocations were found under current constraints.")

        if match_res.unmatched_logs:
            st.markdown("#### Unmatched Surplus Diagnostics (MILP)")
            unmatched_df = pd.DataFrame(
                [
                    {
                        "Batch": u.batch_id,
                        "Donor": u.donor_name,
                        "Food Item": u.food_name,
                        "Total (kg)": u.total_kg,
                        "Matched (kg)": u.matched_kg,
                        "Unmatched (kg)": u.unmatched_kg,
                        "Diagnostic Reasons": "; ".join(u.reasons),
                    }
                    for u in match_res.unmatched_logs
                ]
            )
            st.dataframe(unmatched_df, width="stretch", hide_index=True)

        if route_res and route_res.dropped_allocations:
            st.markdown("#### Dropped Stops During Vehicle Routing (VRPTW)")
            dropped_df = pd.DataFrame(
                [
                    {
                        "Allocation": d.allocation_id,
                        "Batch": d.batch_id,
                        "Food Item": d.food_name,
                        "Donor": d.donor_name,
                        "NGO": d.ngo_name,
                        "Allocated (kg)": d.allocated_kg,
                        "Reason": d.reason,
                    }
                    for d in route_res.dropped_allocations
                ]
            )
            st.dataframe(dropped_df, width="stretch", hide_index=True)

    st.divider()
    with st.expander("Live Surplus Pool & NGO Capacities"):
        batches: list[FoodBatch] = st.session_state["batches"]
        donors: list[Donor] = st.session_state["donors"]
        ngos: list[NGO] = st.session_state["ngos"]
        donor_names = {d.donor_id: d.name for d in donors}

        t1, t2 = st.tabs([f"Food Batches ({len(batches)})", f"NGOs ({len(ngos)})"])
        with t1:
            b_df = pd.DataFrame(
                [
                    {
                        "Batch ID": b.batch_id,
                        "Donor": donor_names.get(b.donor_id, b.donor_id),
                        "Food": b.food_name,
                        "Category": b.food_category,
                        "Diet": b.dietary_type,
                        "Storage": b.storage_condition,
                        "Qty (kg)": b.quantity_kg,
                        "Urgency": b.spoilage_urgency_weight,
                        "Window": f"{b.earliest_pickup.strftime('%H:%M')}-{b.pickup_deadline.strftime('%H:%M')}",
                        "Expiry": b.expiry_time.strftime("%H:%M"),
                    }
                    for b in batches
                ]
            )
            st.dataframe(b_df, width="stretch", hide_index=True)
        with t2:
            n_df = pd.DataFrame(
                [
                    {
                        "NGO ID": n.ngo_id,
                        "Name": n.name,
                        "Capacity (kg)": n.capacity_kg,
                        "Diet Pref": n.dietary_preference,
                        "Cold Storage": "Yes" if n.has_cold_storage else "No",
                        "Receiving Window": f"{n.open_time.strftime('%H:%M')}-{n.close_time.strftime('%H:%M')}",
                    }
                    for n in ngos
                ]
            )
            st.dataframe(n_df, width="stretch", hide_index=True)
