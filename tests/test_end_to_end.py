"""End-to-end integration test for the full MoFPI Surplus Food Rescue pipeline."""

from __future__ import annotations

from pathlib import Path

from src.ai import parse_surplus_alert
from src.analytics import ImpactLedger, compute_impact_metrics
from src.data import generate_seed_dataset
from src.solver import optimize_routes, solve_matching


def test_full_pipeline_seed_intake_match_route_impact(tmp_path: Path) -> None:
    dataset = generate_seed_dataset(seed=42)

    # Ingest a messy alert and append to the seed pool
    intake = parse_surplus_alert(
        raw_text="65 kg veg pulao and dal left over from banquet at Sector 17, cooked at 1 PM, kept warm, needs pickup before 6 PM",
        ambient_temp_c=31.0,
        current_time=dataset.reference_time,
        donor_id=dataset.donors[0].donor_id,
        use_gemini=False,
    )
    all_batches = [*dataset.batches, intake.batch]

    match_res = solve_matching(
        batches=all_batches,
        donors=dataset.donors,
        ngos=dataset.ngos,
        reference_time=dataset.reference_time,
    )
    assert match_res.solver_status in ("OPTIMAL", "FEASIBLE")
    assert match_res.total_matched_kg > 0

    route_res = optimize_routes(
        allocations=match_res.allocations,
        donors=dataset.donors,
        ngos=dataset.ngos,
        vehicles=dataset.vehicles,
    )
    assert len(route_res.routes) >= 1
    assert route_res.total_routed_kg > 0

    dropped_ids = {d.allocation_id for d in route_res.dropped_allocations}
    metrics = compute_impact_metrics(
        batches=all_batches,
        allocations=match_res.allocations,
        routes=route_res.routes,
        dropped_allocation_ids=dropped_ids,
    )
    assert metrics.food_rescued_kg == route_res.total_routed_kg
    assert metrics.estimated_meals_served > 0
    assert metrics.co2e_avoided_kg > 0

    ledger = ImpactLedger(db_path=tmp_path / "e2e_ledger.db")
    summary = ledger.record_run(metrics)
    assert summary.total_runs == 1
    assert summary.cumulative_food_rescued_kg == metrics.food_rescued_kg
