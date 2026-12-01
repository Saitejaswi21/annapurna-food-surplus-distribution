"""Phase 1 Verification Script: Seed Generation, Pydantic Validation & Matrix Check."""

from __future__ import annotations

import sys
from pathlib import Path

# Allow direct execution from repo root
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.data.seed_generator import generate_seed_dataset
from src.models.schemas import Donor, FoodBatch, NGO, Vehicle
from src.utils.geo import build_distance_and_time_matrices


def main() -> None:
    dataset = generate_seed_dataset()

    # Re-validate every record explicitly through Pydantic model_validate
    validated_donors = [Donor.model_validate(d.model_dump()) for d in dataset.donors]
    validated_batches = [FoodBatch.model_validate(b.model_dump()) for b in dataset.batches]
    validated_ngos = [NGO.model_validate(n.model_dump()) for n in dataset.ngos]
    validated_vehicles = [Vehicle.model_validate(v.model_dump()) for v in dataset.vehicles]

    donor_coords = [(d.latitude, d.longitude) for d in validated_donors]
    ngo_coords = [(n.latitude, n.longitude) for n in validated_ngos]
    all_coords = donor_coords + ngo_coords

    d_n_dist, d_n_time = build_distance_and_time_matrices(donor_coords, ngo_coords)
    full_dist, full_time = build_distance_and_time_matrices(all_coords, zero_diagonal=True)

    total_surplus_kg = sum(b.quantity_kg for b in validated_batches)
    total_ngo_cap_kg = sum(n.capacity_kg for n in validated_ngos)
    total_fleet_cap_kg = sum(v.max_payload_kg for v in validated_vehicles)

    print(f"City: {dataset.city_name} ({dataset.center_lat}, {dataset.center_lon})")
    print(f"Validated Donors:   {len(validated_donors)}")
    print(f"Validated Batches:  {len(validated_batches)} (Total Surplus: {total_surplus_kg:.1f} kg)")
    print(f"Validated NGOs:     {len(validated_ngos)} (Total Capacity: {total_ngo_cap_kg:.1f} kg)")
    print(f"Validated Vehicles: {len(validated_vehicles)} (Total Fleet Payload: {total_fleet_cap_kg:.1f} kg)")
    print(f"Donor->NGO Distance Matrix Shape: {d_n_dist.shape}, Time Matrix Shape: {d_n_time.shape}")
    print(f"Full Node Distance Matrix Shape:  {full_dist.shape}, Time Matrix Shape: {full_time.shape}")
    print(
        f"Donor->NGO Distance Range: {d_n_dist.min():.2f} km .. {d_n_dist.max():.2f} km | "
        f"Travel Time Range: {d_n_time.min():.1f} min .. {d_n_time.max():.1f} min"
    )
    print("PHASE 1 VERIFICATION PASSED: Zero schema errors.")


if __name__ == "__main__":
    main()
