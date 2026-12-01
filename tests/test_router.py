"""Unit tests for Phase 4 OR-Tools VRPTW Pickup & Delivery Route Optimizer."""

from __future__ import annotations

from datetime import datetime, timedelta

from src.models.schemas import Donor, MatchAllocation, NGO, Vehicle
from src.solver.router import optimize_routes

NOW = datetime(2026, 12, 1, 13, 0, 0)


def _sample_entities() -> tuple[list[Donor], list[NGO], list[Vehicle], list[MatchAllocation]]:
    donors = [
        Donor(
            donor_id="D1",
            name="Kitchen North",
            donor_type="commercial_kitchen",
            latitude=28.6400,
            longitude=77.2100,
            address="Civil Lines",
        ),
        Donor(
            donor_id="D2",
            name="Banquet South",
            donor_type="wedding_banquet",
            latitude=28.5800,
            longitude=77.2200,
            address="Saket",
        ),
    ]
    ngos = [
        NGO(
            ngo_id="N1",
            name="Shelter Central",
            latitude=28.6250,
            longitude=77.2150,
            address="Paharganj",
            capacity_kg=200.0,
            dietary_preference="any",
            open_time=NOW,
            close_time=NOW + timedelta(hours=6),
        ),
        NGO(
            ngo_id="N2",
            name="Shelter South",
            latitude=28.5650,
            longitude=77.2250,
            address="Kalkaji",
            capacity_kg=200.0,
            dietary_preference="veg_only",
            open_time=NOW,
            close_time=NOW + timedelta(hours=6),
        ),
    ]
    vehicles = [
        Vehicle(
            vehicle_id="V1",
            name="Rescue Van 1",
            driver_name="Rajesh",
            max_payload_kg=120.0,
            depot_latitude=28.6139,
            depot_longitude=77.2090,
            shift_start=NOW,
            shift_end=NOW + timedelta(hours=6),
        )
    ]
    allocations = [
        MatchAllocation(
            allocation_id="ALC-1",
            batch_id="B1",
            donor_id="D1",
            donor_name="Kitchen North",
            ngo_id="N1",
            ngo_name="Shelter Central",
            food_name="Veg Pulao",
            food_category="cooked_meal",
            dietary_type="veg",
            allocated_kg=50.0,
            distance_km=2.0,
            estimated_travel_min=15.0,
            urgency_weight=2.6,
            earliest_pickup=NOW,
            pickup_deadline=NOW + timedelta(hours=3),
            expiry_time=NOW + timedelta(hours=4),
            ngo_open_time=NOW,
            ngo_close_time=NOW + timedelta(hours=6),
        ),
        MatchAllocation(
            allocation_id="ALC-2",
            batch_id="B2",
            donor_id="D2",
            donor_name="Banquet South",
            ngo_id="N2",
            ngo_name="Shelter South",
            food_name="Dal & Rice",
            food_category="cooked_meal",
            dietary_type="veg",
            allocated_kg=60.0,
            distance_km=2.0,
            estimated_travel_min=15.0,
            urgency_weight=2.4,
            earliest_pickup=NOW,
            pickup_deadline=NOW + timedelta(hours=3),
            expiry_time=NOW + timedelta(hours=4),
            ngo_open_time=NOW,
            ngo_close_time=NOW + timedelta(hours=6),
        ),
    ]
    return donors, ngos, vehicles, allocations


def test_router_respects_precedence_payload_and_expiry() -> None:
    donors, ngos, vehicles, allocations = _sample_entities()
    res = optimize_routes(allocations, donors, ngos, vehicles)

    assert res.dropped_allocations == []
    assert len(res.routes) == 1
    route = res.routes[0]
    assert route.total_delivered_kg == 110.0
    assert route.peak_load_kg <= 120.0 + 1e-6

    # Every stop load stays within [0, max_payload_kg]
    for stop in route.stops:
        assert 0.0 <= stop.cumulative_load_kg <= 120.0 + 1e-6

    # Every delivery occurs strictly after its pickup and before expiry
    alloc_map = {a.allocation_id: a for a in allocations}
    pickup_seq: dict[str, int] = {}
    dropoff_seq: dict[str, int] = {}
    for stop in route.stops:
        if stop.node_type == "pickup" and stop.allocation_id:
            pickup_seq[stop.allocation_id] = stop.sequence
        elif stop.node_type == "dropoff" and stop.allocation_id:
            dropoff_seq[stop.allocation_id] = stop.sequence
            assert stop.eta <= alloc_map[stop.allocation_id].expiry_time

    for alc_id in alloc_map:
        assert pickup_seq[alc_id] < dropoff_seq[alc_id]


def test_router_gracefully_drops_over_capacity_allocation() -> None:
    donors, ngos, vehicles, allocations = _sample_entities()
    # Shrink vehicle payload so ALC-2 (60 kg) fits, or shrink to 55 kg so ALC-2 cannot fit
    vehicles[0] = vehicles[0].model_copy(update={"max_payload_kg": 55.0})

    res = optimize_routes(allocations, donors, ngos, vehicles)
    assert len(res.routes) == 1
    assert res.routes[0].total_delivered_kg == 50.0
    assert len(res.dropped_allocations) == 1
    assert res.dropped_allocations[0].allocation_id == "ALC-2"
