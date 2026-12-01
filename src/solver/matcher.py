"""MILP Donor-to-NGO matching engine using Google OR-Tools (SCIP / CBC)."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Optional

from ortools.linear_solver import pywraplp
from pydantic import BaseModel, Field

from src.models.schemas import Donor, FoodBatch, MatchAllocation, NGO
from src.utils.geo import build_distance_and_time_matrices


class UnmatchedBatchLog(BaseModel):
    """Diagnostic entry explaining why part or all of a batch was not matched."""

    batch_id: str
    donor_id: str
    donor_name: str
    food_name: str
    total_kg: float
    matched_kg: float
    unmatched_kg: float
    reasons: list[str] = Field(default_factory=list)


class MatchResult(BaseModel):
    """Complete output of the MILP matching optimization run."""

    allocations: list[MatchAllocation] = Field(default_factory=list)
    solver_status: str
    solve_time_ms: float
    objective_value: float
    total_surplus_kg: float
    total_matched_kg: float
    unmatched_logs: list[UnmatchedBatchLog] = Field(default_factory=list)


def _status_name(status: int) -> str:
    mapping = {
        pywraplp.Solver.OPTIMAL: "OPTIMAL",
        pywraplp.Solver.FEASIBLE: "FEASIBLE",
        pywraplp.Solver.INFEASIBLE: "INFEASIBLE",
        pywraplp.Solver.UNBOUNDED: "UNBOUNDED",
        pywraplp.Solver.ABNORMAL: "ABNORMAL",
        pywraplp.Solver.NOT_SOLVED: "NOT_SOLVED",
    }
    return mapping.get(status, f"UNKNOWN({status})")


def solve_matching(
    batches: list[FoodBatch],
    donors: list[Donor],
    ngos: list[NGO],
    max_travel_km: float = 25.0,
    distance_penalty_alpha: float = 0.08,
    min_viable_batch_kg: float = 5.0,
    urban_speed_kmh: float = 22.0,
    loading_buffer_min: float = 10.0,
    reference_time: Optional[datetime] = None,
) -> MatchResult:
    """Solve the Surplus Food Donor-to-NGO MILP matching problem.

    Maximizes sum(w_i * x_{i,j} - alpha * d_{i,j} * y_{i,j}) subject to supply,
    NGO capacity, minimum viable pickup threshold, dietary compatibility, distance
    radius, and shelf-life/time-window feasibility constraints.
    """
    t0 = time.perf_counter()
    total_surplus_kg = round(sum(b.quantity_kg for b in batches), 2)
    donor_map = {d.donor_id: d for d in donors}

    if not batches or not ngos:
        unmatched = [
            UnmatchedBatchLog(
                batch_id=b.batch_id,
                donor_id=b.donor_id,
                donor_name=donor_map[b.donor_id].name if b.donor_id in donor_map else b.donor_id,
                food_name=b.food_name,
                total_kg=b.quantity_kg,
                matched_kg=0.0,
                unmatched_kg=b.quantity_kg,
                reasons=["No NGOs available" if not ngos else "No batches supplied"],
            )
            for b in batches
        ]
        return MatchResult(
            allocations=[],
            solver_status="OPTIMAL",
            solve_time_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            objective_value=0.0,
            total_surplus_kg=total_surplus_kg,
            total_matched_kg=0.0,
            unmatched_logs=unmatched,
        )

    # Validate every batch references a known donor
    valid_batches = [b for b in batches if b.donor_id in donor_map]
    batch_coords = [(donor_map[b.donor_id].latitude, donor_map[b.donor_id].longitude) for b in valid_batches]
    ngo_coords = [(n.latitude, n.longitude) for n in ngos]

    dist_matrix, time_matrix = build_distance_and_time_matrices(
        batch_coords,
        ngo_coords,
        urban_speed_kmh=urban_speed_kmh,
        loading_buffer_min=loading_buffer_min,
    )

    solver = pywraplp.Solver.CreateSolver("SCIP") or pywraplp.Solver.CreateSolver("CBC")
    if solver is None:
        raise RuntimeError("Neither SCIP nor CBC MILP solver backend is available in OR-Tools.")

    # Pre-filter feasible pairs & record pair-level rejection diagnostics per batch
    feasible_pairs: dict[tuple[int, int], tuple[float, float]] = {}
    batch_reject_reasons: dict[int, set[str]] = {i: set() for i in range(len(valid_batches))}

    for i, batch in enumerate(valid_batches):
        eff_earliest = max(batch.earliest_pickup, reference_time) if reference_time else batch.earliest_pickup
        if batch.quantity_kg < min_viable_batch_kg:
            batch_reject_reasons[i].add(
                f"Batch quantity ({batch.quantity_kg:.1f} kg) below minimum viable threshold ({min_viable_batch_kg:.1f} kg)"
            )
            continue
        if batch.expiry_time <= eff_earliest or batch.pickup_deadline < eff_earliest:
            batch_reject_reasons[i].add("Expired or pickup window closed before dispatch")
            continue

        for j, ngo in enumerate(ngos):
            dist_km = float(dist_matrix[i, j])
            travel_min = float(time_matrix[i, j])

            if batch.dietary_type == "non_veg" and ngo.dietary_preference == "veg_only":
                batch_reject_reasons[i].add("Dietary mismatch (non-veg batch vs veg-only NGO)")
                continue

            if dist_km > max_travel_km:
                batch_reject_reasons[i].add(f"Exceeds max travel radius ({max_travel_km:.1f} km)")
                continue

            if ngo.capacity_kg < min_viable_batch_kg:
                batch_reject_reasons[i].add("NGO capacity below minimum viable batch")
                continue

            earliest_arrival = eff_earliest + timedelta(minutes=travel_min)
            effective_delivery = max(earliest_arrival, ngo.open_time)
            hard_ceiling = min(batch.expiry_time, ngo.close_time)

            if effective_delivery > hard_ceiling:
                batch_reject_reasons[i].add("Time window / shelf-life infeasible before NGO close or expiry")
                continue

            feasible_pairs[(i, j)] = (dist_km, travel_min)

    x_vars: dict[tuple[int, int], pywraplp.Variable] = {}
    y_vars: dict[tuple[int, int], pywraplp.Variable] = {}

    for (i, j) in feasible_pairs:
        batch = valid_batches[i]
        ngo = ngos[j]
        max_transfer = min(batch.quantity_kg, ngo.capacity_kg)
        x_vars[(i, j)] = solver.NumVar(0.0, max_transfer, f"x_{i}_{j}")
        y_vars[(i, j)] = solver.IntVar(0, 1, f"y_{i}_{j}")

    # 1. Supply limit per batch i
    for i, batch in enumerate(valid_batches):
        vars_i = [x_vars[(i, j)] for j in range(len(ngos)) if (i, j) in x_vars]
        if vars_i:
            solver.Add(sum(vars_i) <= batch.quantity_kg, f"supply_{i}")

    # 2. Capacity limit per NGO j
    for j, ngo in enumerate(ngos):
        vars_j = [x_vars[(i, j)] for i in range(len(valid_batches)) if (i, j) in x_vars]
        if vars_j:
            solver.Add(sum(vars_j) <= ngo.capacity_kg, f"capacity_{j}")

    # 3. Minimum viable batch & linking constraints
    for (i, j), x_var in x_vars.items():
        y_var = y_vars[(i, j)]
        batch = valid_batches[i]
        solver.Add(x_var >= min_viable_batch_kg * y_var, f"min_batch_{i}_{j}")
        solver.Add(x_var <= batch.quantity_kg * y_var, f"link_{i}_{j}")

    # Objective: Maximize sum(w_i * x_{i,j} - alpha * d_{i,j} * y_{i,j})
    objective = solver.Objective()
    for (i, j), x_var in x_vars.items():
        dist_km, _ = feasible_pairs[(i, j)]
        w_i = valid_batches[i].spoilage_urgency_weight
        objective.SetCoefficient(x_var, w_i)
        objective.SetCoefficient(y_vars[(i, j)], -distance_penalty_alpha * dist_km)
    objective.SetMaximization()

    status = solver.Solve()
    status_str = _status_name(status)

    allocations: list[MatchAllocation] = []
    matched_by_batch: dict[int, float] = {i: 0.0 for i in range(len(valid_batches))}
    matched_by_ngo: dict[int, float] = {j: 0.0 for j in range(len(ngos))}

    if status in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
        alloc_idx = 1
        for (i, j), x_var in sorted(x_vars.items()):
            qty = round(float(x_var.solution_value()), 2)
            if qty > 1e-4:
                batch = valid_batches[i]
                donor = donor_map[batch.donor_id]
                ngo = ngos[j]
                dist_km, travel_min = feasible_pairs[(i, j)]
                allocations.append(
                    MatchAllocation(
                        allocation_id=f"ALC-{alloc_idx:03d}",
                        batch_id=batch.batch_id,
                        donor_id=donor.donor_id,
                        donor_name=donor.name,
                        ngo_id=ngo.ngo_id,
                        ngo_name=ngo.name,
                        food_name=batch.food_name,
                        food_category=batch.food_category,
                        dietary_type=batch.dietary_type,
                        allocated_kg=qty,
                        distance_km=round(dist_km, 2),
                        estimated_travel_min=round(travel_min, 1),
                        urgency_weight=batch.spoilage_urgency_weight,
                        earliest_pickup=batch.earliest_pickup,
                        pickup_deadline=batch.pickup_deadline,
                        expiry_time=batch.expiry_time,
                        ngo_open_time=ngo.open_time,
                        ngo_close_time=ngo.close_time,
                    )
                )
                matched_by_batch[i] += qty
                matched_by_ngo[j] += qty
                alloc_idx += 1

    unmatched_logs: list[UnmatchedBatchLog] = []
    for i, batch in enumerate(valid_batches):
        donor = donor_map[batch.donor_id]
        matched_kg = round(matched_by_batch[i], 2)
        unmatched_kg = round(max(0.0, batch.quantity_kg - matched_kg), 2)
        if unmatched_kg <= 0.05:
            continue

        reasons: list[str] = []
        feasible_ngos_for_i = [j for (bi, j) in feasible_pairs if bi == i]
        if not feasible_ngos_for_i:
            reasons.extend(sorted(batch_reject_reasons[i]) or ["No feasible NGO match found"])
        else:
            all_full = all(
                (ngos[j].capacity_kg - matched_by_ngo[j]) < min_viable_batch_kg for j in feasible_ngos_for_i
            )
            if all_full:
                reasons.append("Feasible NGO capacity exhausted (or remaining slack < min batch)")
            else:
                reasons.append("Outcompeted by higher-urgency or closer batches / min-split constraint")

        unmatched_logs.append(
            UnmatchedBatchLog(
                batch_id=batch.batch_id,
                donor_id=donor.donor_id,
                donor_name=donor.name,
                food_name=batch.food_name,
                total_kg=batch.quantity_kg,
                matched_kg=matched_kg,
                unmatched_kg=unmatched_kg,
                reasons=reasons,
            )
        )

    solve_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    obj_val = round(float(objective.Value()), 4) if status in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE) else 0.0
    total_matched = round(sum(a.allocated_kg for a in allocations), 2)

    return MatchResult(
        allocations=allocations,
        solver_status=status_str,
        solve_time_ms=solve_ms,
        objective_value=obj_val,
        total_surplus_kg=total_surplus_kg,
        total_matched_kg=total_matched,
        unmatched_logs=unmatched_logs,
    )
