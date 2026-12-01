"""Capacitated Pickup & Delivery Route Optimizer (PDPTW / VRPTW) via Google OR-Tools."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from pydantic import BaseModel, Field

from src.models.schemas import Donor, MatchAllocation, NGO, RouteStop, Vehicle, VehicleRoute
from src.utils.geo import haversine_distance_matrix


class DroppedAllocation(BaseModel):
    """Allocation that could not be feasibly routed by the available fleet."""

    allocation_id: str
    batch_id: str
    food_name: str
    donor_name: str
    ngo_name: str
    allocated_kg: float
    reason: str


class RoutingResult(BaseModel):
    """Complete VRPTW optimization output."""

    routes: list[VehicleRoute] = Field(default_factory=list)
    dropped_allocations: list[DroppedAllocation] = Field(default_factory=list)
    status: str
    solve_time_ms: float
    total_distance_km: float
    total_routed_kg: float


@dataclass
class _NodeMeta:
    node_type: Literal["depot", "pickup", "dropoff"]
    entity_id: str
    name: str
    lat: float
    lon: float
    demand_scaled: int
    service_min: int
    win_start_min: int
    win_end_min: int
    allocation: MatchAllocation | None = None


def optimize_routes(
    allocations: list[MatchAllocation],
    donors: list[Donor],
    ngos: list[NGO],
    vehicles: list[Vehicle],
    urban_speed_kmh: float = 22.0,
    service_time_min: int = 10,
    time_limit_sec: int = 3,
) -> RoutingResult:
    """Solve the Capacitated PDPTW / VRPTW for matched donor-NGO allocations."""
    t0 = time.perf_counter()

    if not allocations:
        return RoutingResult(
            routes=[],
            dropped_allocations=[],
            status="OPTIMAL",
            solve_time_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            total_distance_km=0.0,
            total_routed_kg=0.0,
        )

    if not vehicles:
        dropped = [
            DroppedAllocation(
                allocation_id=a.allocation_id,
                batch_id=a.batch_id,
                food_name=a.food_name,
                donor_name=a.donor_name,
                ngo_name=a.ngo_name,
                allocated_kg=a.allocated_kg,
                reason="No vehicles available in fleet",
            )
            for a in allocations
        ]
        return RoutingResult(
            routes=[],
            dropped_allocations=dropped,
            status="NO_VEHICLES",
            solve_time_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            total_distance_km=0.0,
            total_routed_kg=0.0,
        )

    donor_map = {d.donor_id: d for d in donors}
    ngo_map = {n.ngo_id: n for n in ngos}

    horizon_start = min(v.shift_start for v in vehicles)
    max_dt = max(
        [v.shift_end for v in vehicles]
        + [a.expiry_time for a in allocations]
        + [a.ngo_close_time for a in allocations]
    )
    horizon_minutes = max(720, int(math.ceil((max_dt - horizon_start).total_seconds() / 60.0)) + 60)

    def _to_min(dt: datetime) -> int:
        return int(round((dt - horizon_start).total_seconds() / 60.0))

    nodes: list[_NodeMeta] = []
    starts: list[int] = []
    ends: list[int] = []

    for v in vehicles:
        s_min = max(0, _to_min(v.shift_start))
        e_min = max(s_min + 1, _to_min(v.shift_end))
        starts.append(len(nodes))
        nodes.append(
            _NodeMeta(
                node_type="depot",
                entity_id=v.vehicle_id,
                name=v.depot_address,
                lat=v.depot_latitude,
                lon=v.depot_longitude,
                demand_scaled=0,
                service_min=0,
                win_start_min=s_min,
                win_end_min=e_min,
            )
        )
        ends.append(len(nodes))
        nodes.append(
            _NodeMeta(
                node_type="depot",
                entity_id=v.vehicle_id,
                name=v.depot_address,
                lat=v.depot_latitude,
                lon=v.depot_longitude,
                demand_scaled=0,
                service_min=0,
                win_start_min=s_min,
                win_end_min=e_min,
            )
        )

    max_fleet_payload = max(v.max_payload_kg for v in vehicles)
    pre_dropped: list[DroppedAllocation] = []
    pd_pairs: list[tuple[int, int, MatchAllocation]] = []

    for alloc in allocations:
        donor = donor_map.get(alloc.donor_id)
        ngo = ngo_map.get(alloc.ngo_id)
        if donor is None or ngo is None:
            pre_dropped.append(
                DroppedAllocation(
                    allocation_id=alloc.allocation_id,
                    batch_id=alloc.batch_id,
                    food_name=alloc.food_name,
                    donor_name=alloc.donor_name,
                    ngo_name=alloc.ngo_name,
                    allocated_kg=alloc.allocated_kg,
                    reason="Missing donor or NGO coordinates",
                )
            )
            continue

        if alloc.allocated_kg > max_fleet_payload + 1e-6:
            pre_dropped.append(
                DroppedAllocation(
                    allocation_id=alloc.allocation_id,
                    batch_id=alloc.batch_id,
                    food_name=alloc.food_name,
                    donor_name=alloc.donor_name,
                    ngo_name=alloc.ngo_name,
                    allocated_kg=alloc.allocated_kg,
                    reason=f"Allocation ({alloc.allocated_kg:.1f} kg) exceeds max vehicle payload ({max_fleet_payload:.1f} kg)",
                )
            )
            continue

        p_start = max(0, _to_min(alloc.earliest_pickup))
        p_end = _to_min(min(alloc.pickup_deadline, alloc.expiry_time))
        d_start = max(0, _to_min(alloc.ngo_open_time))
        d_end = _to_min(min(alloc.ngo_close_time, alloc.expiry_time))

        if p_end < p_start or d_end < d_start or d_end < p_start:
            pre_dropped.append(
                DroppedAllocation(
                    allocation_id=alloc.allocation_id,
                    batch_id=alloc.batch_id,
                    food_name=alloc.food_name,
                    donor_name=alloc.donor_name,
                    ngo_name=alloc.ngo_name,
                    allocated_kg=alloc.allocated_kg,
                    reason="Expired or infeasible pickup/NGO time window",
                )
            )
            continue

        scaled_qty = max(1, int(round(alloc.allocated_kg * 10)))
        p_idx = len(nodes)
        nodes.append(
            _NodeMeta(
                node_type="pickup",
                entity_id=donor.donor_id,
                name=donor.name,
                lat=donor.latitude,
                lon=donor.longitude,
                demand_scaled=scaled_qty,
                service_min=service_time_min,
                win_start_min=p_start,
                win_end_min=min(horizon_minutes, p_end),
                allocation=alloc,
            )
        )
        d_idx = len(nodes)
        nodes.append(
            _NodeMeta(
                node_type="dropoff",
                entity_id=ngo.ngo_id,
                name=ngo.name,
                lat=ngo.latitude,
                lon=ngo.longitude,
                demand_scaled=-scaled_qty,
                service_min=service_time_min,
                win_start_min=d_start,
                win_end_min=min(horizon_minutes, d_end),
                allocation=alloc,
            )
        )
        pd_pairs.append((p_idx, d_idx, alloc))

    if not pd_pairs:
        return RoutingResult(
            routes=[],
            dropped_allocations=pre_dropped,
            status="NO_ROUTABLE_STOPS",
            solve_time_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            total_distance_km=0.0,
            total_routed_kg=0.0,
        )

    coords = [(n.lat, n.lon) for n in nodes]
    dist_km_matrix = haversine_distance_matrix(coords)

    manager = pywrapcp.RoutingIndexManager(len(nodes), len(vehicles), starts, ends)
    routing = pywrapcp.RoutingModel(manager)

    # Distance cost callback (in 10m units for integer precision)
    def distance_callback(from_index: int, to_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        return int(round(float(dist_km_matrix[from_node, to_node]) * 100.0))

    dist_cb_idx = routing.RegisterTransitCallback(distance_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(dist_cb_idx)

    # Travel + service time callback (minutes)
    def time_callback(from_index: int, to_index: int) -> int:
        from_node = manager.IndexToNode(from_index)
        to_node = manager.IndexToNode(to_index)
        if from_node == to_node:
            return 0
        drive_min = int(math.ceil((float(dist_km_matrix[from_node, to_node]) / urban_speed_kmh) * 60.0))
        return nodes[from_node].service_min + drive_min

    time_cb_idx = routing.RegisterTransitCallback(time_callback)
    routing.AddDimension(
        time_cb_idx,
        horizon_minutes,  # allow waiting at NGO/donor if arriving early
        horizon_minutes,
        False,
        "Time",
    )
    time_dim = routing.GetDimensionOrDie("Time")

    for node_idx, meta in enumerate(nodes):
        if meta.node_type == "depot":
            continue
        index = manager.NodeToIndex(node_idx)
        time_dim.CumulVar(index).SetRange(meta.win_start_min, meta.win_end_min)

    for v_idx, v in enumerate(vehicles):
        s_meta = nodes[starts[v_idx]]
        e_meta = nodes[ends[v_idx]]
        time_dim.CumulVar(routing.Start(v_idx)).SetRange(s_meta.win_start_min, s_meta.win_end_min)
        time_dim.CumulVar(routing.End(v_idx)).SetRange(e_meta.win_start_min, e_meta.win_end_min)
        routing.AddVariableMinimizedByFinalizer(time_dim.CumulVar(routing.Start(v_idx)))
        routing.AddVariableMinimizedByFinalizer(time_dim.CumulVar(routing.End(v_idx)))

    # Capacity dimension (0.1 kg units)
    def demand_callback(from_index: int) -> int:
        return nodes[manager.IndexToNode(from_index)].demand_scaled

    demand_cb_idx = routing.RegisterUnaryTransitCallback(demand_callback)
    vehicle_capacities = [max(1, int(round(v.max_payload_kg * 10))) for v in vehicles]
    routing.AddDimensionWithVehicleCapacity(
        demand_cb_idx,
        0,
        vehicle_capacities,
        True,
        "Capacity",
    )

    # Pickup & delivery precedence + atomic disjunctions
    solver = routing.solver()
    for p_node, d_node, alloc in pd_pairs:
        p_idx = manager.NodeToIndex(p_node)
        d_idx = manager.NodeToIndex(d_node)
        penalty = int(round(100_000 * alloc.urgency_weight * alloc.allocated_kg))
        routing.AddDisjunction([p_idx], penalty)
        routing.AddDisjunction([d_idx], penalty)
        routing.AddPickupAndDelivery(p_idx, d_idx)
        solver.Add(routing.VehicleVar(p_idx) == routing.VehicleVar(d_idx))
        solver.Add(routing.ActiveVar(p_idx) == routing.ActiveVar(d_idx))
        solver.Add(time_dim.CumulVar(p_idx) <= time_dim.CumulVar(d_idx))

    search_params = pywrapcp.DefaultRoutingSearchParameters()
    search_params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    search_params.local_search_metaheuristic = routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    search_params.time_limit.FromSeconds(max(1, time_limit_sec))

    solution = routing.SolveWithParameters(search_params)

    status_map = {
        0: "ROUTING_NOT_SOLVED",
        1: "OPTIMAL",
        2: "FEASIBLE",
        3: "FAIL",
        4: "FAIL_TIMEOUT",
        5: "INVALID",
    }
    status_str = status_map.get(routing.status(), f"STATUS_{routing.status()}")

    if solution is None:
        dropped = pre_dropped + [
            DroppedAllocation(
                allocation_id=alloc.allocation_id,
                batch_id=alloc.batch_id,
                food_name=alloc.food_name,
                donor_name=alloc.donor_name,
                ngo_name=alloc.ngo_name,
                allocated_kg=alloc.allocated_kg,
                reason="Routing solver found no feasible solution within time limit",
            )
            for _, _, alloc in pd_pairs
        ]
        return RoutingResult(
            routes=[],
            dropped_allocations=dropped,
            status=status_str,
            solve_time_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            total_distance_km=0.0,
            total_routed_kg=0.0,
        )

    routes: list[VehicleRoute] = []
    routed_alloc_ids: set[str] = set()

    for v_idx, vehicle in enumerate(vehicles):
        index = routing.Start(v_idx)
        stops: list[RouteStop] = []
        polyline: list[tuple[float, float]] = []
        cum_load_kg = 0.0
        peak_load_kg = 0.0
        delivered_kg = 0.0
        route_dist_scaled = 0
        seq = 0
        start_time_min = solution.Value(time_dim.CumulVar(index))

        while not routing.IsEnd(index):
            node_idx = manager.IndexToNode(index)
            meta = nodes[node_idx]
            eta_min = float(solution.Value(time_dim.CumulVar(index)))
            load_change = meta.demand_scaled / 10.0
            cum_load_kg = round(cum_load_kg + load_change, 2)
            peak_load_kg = max(peak_load_kg, cum_load_kg)
            if meta.node_type == "dropoff" and meta.allocation is not None:
                delivered_kg += meta.allocation.allocated_kg
                routed_alloc_ids.add(meta.allocation.allocation_id)

            stops.append(
                RouteStop(
                    sequence=seq,
                    node_type=meta.node_type,
                    entity_id=meta.entity_id,
                    name=meta.name,
                    latitude=meta.lat,
                    longitude=meta.lon,
                    eta=horizon_start + timedelta(minutes=eta_min),
                    eta_minutes_from_start=round(max(0.0, eta_min - start_time_min), 1),
                    load_change_kg=round(load_change, 2),
                    cumulative_load_kg=max(0.0, cum_load_kg),
                    allocation_id=meta.allocation.allocation_id if meta.allocation else None,
                    batch_id=meta.allocation.batch_id if meta.allocation else None,
                    food_name=meta.allocation.food_name if meta.allocation else None,
                )
            )
            polyline.append((meta.lat, meta.lon))
            next_index = solution.Value(routing.NextVar(index))
            route_dist_scaled += routing.GetArcCostForVehicle(index, next_index, v_idx)
            index = next_index
            seq += 1

        # End depot stop
        end_node_idx = manager.IndexToNode(index)
        end_meta = nodes[end_node_idx]
        end_eta_min = float(solution.Value(time_dim.CumulVar(index)))
        stops.append(
            RouteStop(
                sequence=seq,
                node_type="depot",
                entity_id=end_meta.entity_id,
                name=end_meta.name,
                latitude=end_meta.lat,
                longitude=end_meta.lon,
                eta=horizon_start + timedelta(minutes=end_eta_min),
                eta_minutes_from_start=round(max(0.0, end_eta_min - start_time_min), 1),
                load_change_kg=0.0,
                cumulative_load_kg=0.0,
            )
        )
        polyline.append((end_meta.lat, end_meta.lon))

        # Only include vehicles that actually perform at least one pickup/dropoff
        if delivered_kg > 0:
            routes.append(
                VehicleRoute(
                    vehicle_id=vehicle.vehicle_id,
                    vehicle_name=vehicle.name,
                    driver_name=vehicle.driver_name,
                    stops=stops,
                    total_distance_km=round(route_dist_scaled / 100.0, 2),
                    total_duration_min=round(max(0.0, end_eta_min - start_time_min), 1),
                    peak_load_kg=round(peak_load_kg, 2),
                    total_delivered_kg=round(delivered_kg, 2),
                    polyline_coords=polyline,
                )
            )

    dropped_by_solver = [
        DroppedAllocation(
            allocation_id=alloc.allocation_id,
            batch_id=alloc.batch_id,
            food_name=alloc.food_name,
            donor_name=alloc.donor_name,
            ngo_name=alloc.ngo_name,
            allocated_kg=alloc.allocated_kg,
            reason="Dropped by VRPTW due to fleet capacity, shift, or time-window constraint",
        )
        for _, _, alloc in pd_pairs
        if alloc.allocation_id not in routed_alloc_ids
    ]

    total_dist = round(sum(r.total_distance_km for r in routes), 2)
    total_routed = round(sum(r.total_delivered_kg for r in routes), 2)

    return RoutingResult(
        routes=routes,
        dropped_allocations=pre_dropped + dropped_by_solver,
        status=status_str,
        solve_time_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        total_distance_km=total_dist,
        total_routed_kg=total_routed,
    )
