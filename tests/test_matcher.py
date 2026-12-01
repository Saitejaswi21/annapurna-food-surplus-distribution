"""Unit tests for Phase 3 OR-Tools MILP Donor-to-NGO Matching Engine."""

from __future__ import annotations

from datetime import datetime, timedelta

from src.models.schemas import Donor, FoodBatch, NGO
from src.solver.matcher import solve_matching

NOW = datetime(2026, 12, 1, 13, 0, 0)


def _make_donor(donor_id: str, lat: float = 28.6139, lon: float = 77.2090) -> Donor:
    return Donor(
        donor_id=donor_id,
        name=f"Kitchen {donor_id}",
        donor_type="commercial_kitchen",
        latitude=lat,
        longitude=lon,
        address="Test Sector",
    )


def _make_ngo(
    ngo_id: str,
    capacity_kg: float,
    pref: str = "any",
    lat: float = 28.6200,
    lon: float = 77.2150,
    open_offset_h: int = 0,
    close_offset_h: int = 6,
) -> NGO:
    return NGO(
        ngo_id=ngo_id,
        name=f"Shelter {ngo_id}",
        latitude=lat,
        longitude=lon,
        address="Test Nagar",
        capacity_kg=capacity_kg,
        dietary_preference=pref,  # type: ignore[arg-type]
        open_time=NOW + timedelta(hours=open_offset_h),
        close_time=NOW + timedelta(hours=close_offset_h),
    )


def _make_batch(
    batch_id: str,
    donor_id: str,
    qty_kg: float,
    dietary: str = "veg",
    urgency: float = 2.0,
    expiry_offset_h: float = 4.0,
) -> FoodBatch:
    return FoodBatch(
        batch_id=batch_id,
        donor_id=donor_id,
        food_name=f"Food {batch_id}",
        food_category="cooked_meal",
        quantity_kg=qty_kg,
        dietary_type=dietary,  # type: ignore[arg-type]
        storage_condition="hot_held",
        cooked_or_packed_at=NOW - timedelta(minutes=30),
        earliest_pickup=NOW,
        pickup_deadline=NOW + timedelta(hours=3),
        safe_shelf_life_hours=max(0.5, expiry_offset_h + 0.5),
        expiry_time=NOW + timedelta(hours=expiry_offset_h),
        spoilage_urgency_weight=urgency,
    )


def test_expired_batch_is_never_matched_and_logged() -> None:
    donors = [_make_donor("D1")]
    ngos = [_make_ngo("N1", capacity_kg=100.0)]
    expired_batch = _make_batch("B_EXP", "D1", qty_kg=40.0, expiry_offset_h=-0.5)

    res = solve_matching([expired_batch], donors, ngos, reference_time=NOW)
    assert res.solver_status in ("OPTIMAL", "FEASIBLE")
    assert res.allocations == []
    assert res.total_matched_kg == 0.0
    assert len(res.unmatched_logs) == 1
    assert res.unmatched_logs[0].batch_id == "B_EXP"
    assert any("Expired" in r for r in res.unmatched_logs[0].reasons)


def test_veg_only_ngo_rejects_non_veg_batch() -> None:
    donors = [_make_donor("D1")]
    veg_ngo = _make_ngo("N_VEG", capacity_kg=100.0, pref="veg_only")
    non_veg_batch = _make_batch("B_NV", "D1", qty_kg=50.0, dietary="non_veg")

    res = solve_matching([non_veg_batch], donors, [veg_ngo], reference_time=NOW)
    assert res.allocations == []
    assert len(res.unmatched_logs) == 1
    assert any("Dietary mismatch" in r for r in res.unmatched_logs[0].reasons)


def test_overloaded_capacity_prioritizes_higher_urgency_and_respects_min_batch() -> None:
    donors = [_make_donor("D1"), _make_donor("D2")]
    ngos = [_make_ngo("N1", capacity_kg=60.0, pref="any")]

    low_urgency = _make_batch("B_LOW", "D1", qty_kg=50.0, urgency=1.2, expiry_offset_h=8.0)
    high_urgency = _make_batch("B_HIGH", "D2", qty_kg=50.0, urgency=2.9, expiry_offset_h=3.0)

    res = solve_matching(
        [low_urgency, high_urgency],
        donors,
        ngos,
        min_viable_batch_kg=5.0,
        reference_time=NOW,
    )
    assert res.solver_status == "OPTIMAL"
    assert abs(res.total_matched_kg - 60.0) < 1e-4

    by_batch = {a.batch_id: a.allocated_kg for a in res.allocations}
    assert by_batch["B_HIGH"] == 50.0
    assert by_batch["B_LOW"] == 10.0

    # Verify all allocations respect minimum viable threshold and NGO capacity
    for alloc in res.allocations:
        assert alloc.allocated_kg >= 5.0
    assert sum(a.allocated_kg for a in res.allocations if a.ngo_id == "N1") <= 60.0 + 1e-4
