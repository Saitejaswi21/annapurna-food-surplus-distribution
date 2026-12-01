"""Tab 3: Interactive Folium Pickup Routes Map & Dispatch Manifest UI."""

from __future__ import annotations

import json

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from src.models.schemas import Donor, NGO, VehicleRoute
from src.solver.router import RoutingResult

_ROUTE_COLORS = ["#C2410C", "#0F766E", "#7E22CE", "#B45309", "#BE123C", "#1D4ED8"]


def _build_route_map(
    center_lat: float,
    center_lon: float,
    donors: list[Donor],
    ngos: list[NGO],
    routes: list[VehicleRoute],
) -> folium.Map:
    fmap = folium.Map(location=[center_lat, center_lon], zoom_start=12, tiles="OpenStreetMap")

    # Plot Donors
    for d in donors:
        folium.CircleMarker(
            location=[d.latitude, d.longitude],
            radius=6,
            color="#d35400",
            fill=True,
            fill_color="#f39c12",
            fill_opacity=0.85,
            popup=f"<b>Donor:</b> {d.name}<br>{d.donor_type}<br>{d.address}",
            tooltip=f"Donor: {d.name}",
        ).add_to(fmap)

    # Plot NGOs
    for n in ngos:
        folium.CircleMarker(
            location=[n.latitude, n.longitude],
            radius=7,
            color="#145a32",
            fill=True,
            fill_color="#27ae60",
            fill_opacity=0.9,
            popup=(
                f"<b>NGO:</b> {n.name}<br>Capacity: {n.capacity_kg:.0f} kg"
                f"<br>Diet: {n.dietary_preference}<br>Window: {n.open_time.strftime('%H:%M')}-{n.close_time.strftime('%H:%M')}"
            ),
            tooltip=f"NGO: {n.name}",
        ).add_to(fmap)

    # Plot Vehicle Routes & Numbered Stops
    for idx, route in enumerate(routes):
        color = _ROUTE_COLORS[idx % len(_ROUTE_COLORS)]
        if len(route.polyline_coords) >= 2:
            folium.PolyLine(
                locations=route.polyline_coords,
                color=color,
                weight=4,
                opacity=0.85,
                tooltip=f"{route.vehicle_name} ({route.total_delivered_kg:.1f} kg, {route.total_distance_km:.1f} km)",
            ).add_to(fmap)

        for stop in route.stops:
            if stop.node_type == "depot":
                if stop.sequence == 0:
                    folium.Marker(
                        location=[stop.latitude, stop.longitude],
                        icon=folium.Icon(color="darkblue", icon="home", prefix="fa"),
                        tooltip=f"Depot ({route.vehicle_name}): {stop.name}",
                    ).add_to(fmap)
                continue

            badge = f"{stop.sequence}"
            action = "PICKUP" if stop.node_type == "pickup" else "DROP-OFF"
            folium.map.Marker(
                location=[stop.latitude, stop.longitude],
                icon=folium.DivIcon(
                    html=(
                        f'<div style="background:{color};color:white;border-radius:50%;'
                        f'width:22px;height:22px;text-align:center;line-height:22px;'
                        f'font-size:11px;font-weight:bold;border:2px solid white;">{badge}</div>'
                    )
                ),
                popup=(
                    f"<b>{route.vehicle_name} &bull; Stop #{stop.sequence} ({action})</b><br>"
                    f"{stop.name}<br>Food: {stop.food_name or '-'}<br>"
                    f"ETA: {stop.eta.strftime('%H:%M')} | Load Change: {stop.load_change_kg:+.1f} kg<br>"
                    f"Vehicle Load: {stop.cumulative_load_kg:.1f} kg"
                ),
                tooltip=f"{route.vehicle_name} #{stop.sequence}: {action} @ {stop.name}",
            ).add_to(fmap)

    return fmap


def render_routes_tab(center_lat: float, center_lon: float) -> None:
    st.subheader("🗺️ Interactive Pickup & Delivery Routes Map")

    route_res: RoutingResult | None = st.session_state.get("route_result")
    donors: list[Donor] = st.session_state["donors"]
    ngos: list[NGO] = st.session_state["ngos"]

    if route_res is None:
        st.info("Run optimization in Tab 2 to generate vehicle routes.")
        fmap = _build_route_map(center_lat, center_lon, donors, ngos, [])
        st_folium(fmap, width=None, height=480, returned_objects=[])
        return

    if not route_res.routes:
        st.warning("No active vehicle routes generated for the current matched pool.")
        return

    m1, m2, m3 = st.columns(3)
    m1.metric("🚚 Active Vehicles Dispatched", len(route_res.routes))
    m2.metric("🛣️ Total Fleet Distance", f"{route_res.total_distance_km:.2f} km")
    m3.metric("🍲 Total Routed Food", f"{route_res.total_routed_kg:.1f} kg")

    fmap = _build_route_map(center_lat, center_lon, donors, ngos, route_res.routes)
    st_folium(fmap, width=None, height=500, returned_objects=[])
    st.caption("Legend: Blue House = Rescue Depot | Amber = Donor Pickup | Green = NGO Drop-off | Numbered Badges = Stop Sequence")

    st.markdown("#### Turn-by-Turn Dispatch Manifest")
    manifest_rows: list[dict[str, object]] = []
    for route in route_res.routes:
        with st.expander(
            f"🚚 {route.vehicle_name} ({route.driver_name}) — {route.total_delivered_kg:.1f} kg | "
            f"{route.total_distance_km:.2f} km | {route.total_duration_min:.0f} min | Peak Load: {route.peak_load_kg:.1f} kg",
            expanded=True,
        ):
            stop_rows = [
                {
                    "Seq": s.sequence,
                    "Action": s.node_type.upper(),
                    "Location": s.name,
                    "ETA": s.eta.strftime("%H:%M"),
                    "Elapsed (min)": s.eta_minutes_from_start,
                    "Food Item": s.food_name or "-",
                    "Load Change (kg)": s.load_change_kg,
                    "Vehicle Load (kg)": s.cumulative_load_kg,
                }
                for s in route.stops
            ]
            st.dataframe(pd.DataFrame(stop_rows), width="stretch", hide_index=True)

        for s in route.stops:
            manifest_rows.append(
                {
                    "vehicle_id": route.vehicle_id,
                    "vehicle_name": route.vehicle_name,
                    "driver_name": route.driver_name,
                    "sequence": s.sequence,
                    "action": s.node_type,
                    "entity_id": s.entity_id,
                    "location": s.name,
                    "eta": s.eta.isoformat(),
                    "food_name": s.food_name or "",
                    "load_change_kg": s.load_change_kg,
                    "cumulative_load_kg": s.cumulative_load_kg,
                }
            )

    dl1, dl2 = st.columns(2)
    csv_bytes = pd.DataFrame(manifest_rows).to_csv(index=False).encode("utf-8")
    dl1.download_button(
        "Download Dispatch Manifest (CSV)",
        data=csv_bytes,
        file_name="annapurna_dispatch_manifest.csv",
        mime="text/csv",
        width="stretch",
    )
    json_bytes = json.dumps([r.model_dump(mode="json") for r in route_res.routes], indent=2).encode("utf-8")
    dl2.download_button(
        "Download Full Routes (JSON)",
        data=json_bytes,
        file_name="annapurna_vehicle_routes.json",
        mime="application/json",
        width="stretch",
    )
