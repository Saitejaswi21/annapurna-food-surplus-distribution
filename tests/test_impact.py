"""Unit tests for Phase 5 Waste-Avoided Counter & Impact Analytics Engine."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from src.analytics.impact import ImpactLedger, compute_impact_metrics
from src.models.schemas import FoodBatch, MatchAllocation, RouteStop, VehicleRoute

NOW = datetime(2026, 12, 1, 13, 0, 0)


def _sample_batch(qty: float = 100.0) -> FoodBatch:
    return FoodBatch(
        batch_id="BAT-1",
        donor_id="DON-1",
        food_name="Veg Pulao",
        food_category="cooked_meal",
        quantity_kg=qty,
        dietary_type="veg",
        storage_condition="hot_held",
        cooked_or_packed_at=NOW,
        earliest_pickup=NOW,
        pickup_deadline=NOW + timedelta(hours=3),
        safe_shelf_life_hours=4.0,
        expiry_time=NOW + timedelta(hours=4),
        spoilage_urgency_weight=2.5,
    )


def _sample_alloc(qty: float = 80.0) -> MatchAllocation:
    return MatchAllocation(
        allocation_id="ALC-1",
        batch_id="BAT-1",
        donor_id="DON-1",
        donor_name="Kitchen A",
        ngo_id="NGO-1",
        ngo_name="Shelter B",
        food_name="Veg Pulao",
        food_category="cooked_meal",
        dietary_type="veg",
        allocated_kg=qty,
        distance_km=5.0,
        estimated_travel_min=23.6,
        urgency_weight=2.5,
        earliest_pickup=NOW,
        pickup_deadline=NOW + timedelta(hours=3),
        expiry_time=NOW + timedelta(hours=4),
        ngo_open_time=NOW,
        ngo_close_time=NOW + timedelta(hours=6),
    )


def test_zero_division_safety_when_no_matches_or_surplus() -> None:
    empty_metrics = compute_impact_metrics(batches=[], allocations=[], routes=[])
    assert empty_metrics.total_surplus_kg == 0.0
    assert empty_metrics.food_rescued_kg == 0.0
    assert empty_metrics.rescue_rate_pct == 0.0
    assert empty_metrics.estimated_meals_served == 0
    assert empty_metrics.co2e_avoided_kg == 0.0
    assert empty_metrics.kg_rescued_per_km == 0.0
    assert empty_metrics.avg_shelf_life_margin_min == 0.0

    unmatched_only = compute_impact_metrics(batches=[_sample_batch(50.0)], allocations=[], routes=[])
    assert unmatched_only.unmatched_kg == 50.0
    assert unmatched_only.rescue_rate_pct == 0.0
    assert unmatched_only.kg_rescued_per_km == 0.0


def test_metric_math_and_ledger_persistence(tmp_path: Path) -> None:
    batch = _sample_batch(100.0)
    alloc = _sample_alloc(80.0)
    route = VehicleRoute(
        vehicle_id="VEH-1",
        vehicle_name="Van 1",
        driver_name="Rajesh",
        stops=[
            RouteStop(
                sequence=0,
                node_type="dropoff",
                entity_id="NGO-1",
                name="Shelter B",
                latitude=28.62,
                longitude=77.21,
                eta=NOW + timedelta(hours=1),
                eta_minutes_from_start=60.0,
                load_change_kg=-80.0,
                cumulative_load_kg=0.0,
                allocation_id="ALC-1",
            )
        ],
        total_distance_km=10.0,
        total_duration_min=60.0,
        peak_load_kg=80.0,
        total_delivered_kg=80.0,
        polyline_coords=[(28.61, 77.20), (28.62, 77.21)],
    )

    m1 = compute_impact_metrics([batch], [alloc], [route], run_id="RUN-001", timestamp=NOW)
    assert m1.food_rescued_kg == 80.0
    assert m1.unmatched_kg == 20.0
    assert m1.rescue_rate_pct == 80.0
    assert m1.estimated_meals_served == 200  # 80 / 0.4
    assert m1.co2e_avoided_kg == 200.0       # 80 * 2.5
    assert m1.economic_value_saved_inr == 11200.0  # 80 * 140
    assert m1.kg_rescued_per_km == 8.0       # 80 / 10
    assert m1.avg_shelf_life_margin_min == 180.0  # 4h expiry - 1h eta = 180 min

    db_file = tmp_path / "ledger.db"
    ledger = ImpactLedger(db_path=db_file)
    s1 = ledger.record_run(m1)
    assert s1.total_runs == 1
    assert s1.cumulative_food_rescued_kg == 80.0

    # Record a second run and verify cumulative persistence across new instance
    m2 = compute_impact_metrics([batch], [alloc], [route], run_id="RUN-002", timestamp=NOW + timedelta(minutes=15))
    ledger_reloaded = ImpactLedger(db_path=db_file)
    s2 = ledger_reloaded.record_run(m2)
    assert s2.total_runs == 2
    assert s2.cumulative_food_rescued_kg == 160.0
    assert s2.cumulative_meals_served == 400
    assert s2.cumulative_co2e_avoided_kg == 400.0
    assert len(ledger_reloaded.get_run_history()) == 2
