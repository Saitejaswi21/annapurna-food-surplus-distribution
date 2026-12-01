"""Impact analytics engine and persistent SQLite Waste-Avoided Ledger."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Optional

from pydantic import BaseModel

from src.models.schemas import FoodBatch, FoodCategory, ImpactMetrics, MatchAllocation, VehicleRoute

MEAL_WEIGHT_KG = 0.4
CO2E_FACTOR_PER_KG = 2.5  # IPCC / FAO food-waste emissions factor (kg CO2e per kg food waste)

DEFAULT_CATEGORY_VALUE_INR: dict[FoodCategory, float] = {
    "cooked_meal": 140.0,
    "bakery": 180.0,
    "packaged_dry": 120.0,
    "dairy_produce": 200.0,
    "beverages": 90.0,
}


class CategoryBreakdownRow(BaseModel):
    """Per-category rescued vs. unrescued kg summary."""

    food_category: FoodCategory
    total_surplus_kg: float
    rescued_kg: float
    wasted_kg: float


class CumulativeImpactSummary(BaseModel):
    """Aggregated cross-run metrics persisted in the ledger."""

    total_runs: int
    cumulative_food_rescued_kg: float
    cumulative_meals_served: int
    cumulative_co2e_avoided_kg: float
    cumulative_value_saved_inr: float
    cumulative_distance_km: float
    latest_active_rescues: int


def compute_impact_metrics(
    batches: list[FoodBatch],
    allocations: list[MatchAllocation],
    routes: Optional[list[VehicleRoute]] = None,
    dropped_allocation_ids: Optional[set[str]] = None,
    meal_weight_kg: float = MEAL_WEIGHT_KG,
    co2e_factor_per_kg: float = CO2E_FACTOR_PER_KG,
    category_value_inr: Optional[dict[FoodCategory, float]] = None,
    run_id: Optional[str] = None,
    timestamp: Optional[datetime] = None,
) -> ImpactMetrics:
    """Compute auditable social, economic, and routing KPIs for one optimization run."""
    if meal_weight_kg <= 0:
        raise ValueError("meal_weight_kg must be positive.")

    val_map = category_value_inr or DEFAULT_CATEGORY_VALUE_INR
    dropped_ids = dropped_allocation_ids or set()
    active_allocs = [a for a in allocations if a.allocation_id not in dropped_ids]

    total_surplus_kg = round(sum(b.quantity_kg for b in batches), 2)

    if routes is not None:
        food_rescued_kg = round(sum(r.total_delivered_kg for r in routes), 2)
        total_dist_km = round(sum(r.total_distance_km for r in routes), 2)
    else:
        food_rescued_kg = round(sum(a.allocated_kg for a in active_allocs), 2)
        total_dist_km = round(sum(a.distance_km for a in active_allocs), 2)

    unmatched_kg = round(max(0.0, total_surplus_kg - food_rescued_kg), 2)
    rescue_rate_pct = round((food_rescued_kg / total_surplus_kg) * 100.0, 1) if total_surplus_kg > 0 else 0.0
    rescue_rate_pct = min(100.0, max(0.0, rescue_rate_pct))

    estimated_meals = int(round(food_rescued_kg / meal_weight_kg)) if food_rescued_kg > 0 else 0
    co2e_avoided = round(food_rescued_kg * co2e_factor_per_kg, 2)

    economic_value = round(
        sum(a.allocated_kg * val_map.get(a.food_category, 140.0) for a in active_allocs),
        2,
    )

    kg_per_km = round(food_rescued_kg / total_dist_km, 2) if total_dist_km > 0 else 0.0

    # Average shelf-life margin (minutes remaining before expiry at dropoff ETA)
    margins: list[float] = []
    if routes:
        alloc_expiry = {a.allocation_id: a.expiry_time for a in active_allocs}
        for route in routes:
            for stop in route.stops:
                if stop.node_type == "dropoff" and stop.allocation_id in alloc_expiry:
                    margin_min = (alloc_expiry[stop.allocation_id] - stop.eta).total_seconds() / 60.0
                    margins.append(max(0.0, margin_min))
    avg_margin_min = round(sum(margins) / len(margins), 1) if margins else 0.0

    return ImpactMetrics(
        run_id=run_id or f"RUN-{uuid.uuid4().hex[:8].upper()}",
        timestamp=timestamp or datetime.now().replace(microsecond=0),
        total_surplus_kg=total_surplus_kg,
        food_rescued_kg=food_rescued_kg,
        unmatched_kg=unmatched_kg,
        rescue_rate_pct=rescue_rate_pct,
        estimated_meals_served=estimated_meals,
        co2e_avoided_kg=co2e_avoided,
        economic_value_saved_inr=economic_value,
        total_route_distance_km=total_dist_km,
        kg_rescued_per_km=kg_per_km,
        avg_shelf_life_margin_min=avg_margin_min,
        active_rescues=len(active_allocs),
    )


def compute_category_breakdown(
    batches: list[FoodBatch],
    allocations: list[MatchAllocation],
    dropped_allocation_ids: Optional[set[str]] = None,
) -> list[CategoryBreakdownRow]:
    """Aggregate rescued vs. unrescued kg grouped by food category."""
    dropped = dropped_allocation_ids or set()
    surplus_by_cat: dict[FoodCategory, float] = {}
    rescued_by_cat: dict[FoodCategory, float] = {}

    for b in batches:
        surplus_by_cat[b.food_category] = surplus_by_cat.get(b.food_category, 0.0) + b.quantity_kg
    for a in allocations:
        if a.allocation_id not in dropped:
            rescued_by_cat[a.food_category] = rescued_by_cat.get(a.food_category, 0.0) + a.allocated_kg

    rows: list[CategoryBreakdownRow] = []
    for cat in sorted(surplus_by_cat):
        total = round(surplus_by_cat[cat], 2)
        rescued = round(min(total, rescued_by_cat.get(cat, 0.0)), 2)
        rows.append(
            CategoryBreakdownRow(
                food_category=cat,
                total_surplus_kg=total,
                rescued_kg=rescued,
                wasted_kg=round(max(0.0, total - rescued), 2),
            )
        )
    return rows


class ImpactLedger:
    """Lightweight SQLite persistence for cumulative waste-avoided metrics."""

    def __init__(self, db_path: str | Path = "data/impact_ledger.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS impact_runs (
                    run_id TEXT PRIMARY KEY,
                    timestamp TEXT NOT NULL,
                    total_surplus_kg REAL NOT NULL,
                    food_rescued_kg REAL NOT NULL,
                    unmatched_kg REAL NOT NULL,
                    rescue_rate_pct REAL NOT NULL,
                    estimated_meals_served INTEGER NOT NULL,
                    co2e_avoided_kg REAL NOT NULL,
                    economic_value_saved_inr REAL NOT NULL,
                    total_route_distance_km REAL NOT NULL,
                    kg_rescued_per_km REAL NOT NULL,
                    avg_shelf_life_margin_min REAL NOT NULL,
                    active_rescues INTEGER NOT NULL
                )
                """
            )
            conn.commit()

    def record_run(self, metrics: ImpactMetrics) -> CumulativeImpactSummary:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO impact_runs (
                    run_id, timestamp, total_surplus_kg, food_rescued_kg, unmatched_kg,
                    rescue_rate_pct, estimated_meals_served, co2e_avoided_kg,
                    economic_value_saved_inr, total_route_distance_km, kg_rescued_per_km,
                    avg_shelf_life_margin_min, active_rescues
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    metrics.run_id,
                    metrics.timestamp.isoformat(),
                    metrics.total_surplus_kg,
                    metrics.food_rescued_kg,
                    metrics.unmatched_kg,
                    metrics.rescue_rate_pct,
                    metrics.estimated_meals_served,
                    metrics.co2e_avoided_kg,
                    metrics.economic_value_saved_inr,
                    metrics.total_route_distance_km,
                    metrics.kg_rescued_per_km,
                    metrics.avg_shelf_life_margin_min,
                    metrics.active_rescues,
                ),
            )
            conn.commit()
        return self.get_cumulative_summary()

    def get_cumulative_summary(self) -> CumulativeImpactSummary:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*),
                    COALESCE(SUM(food_rescued_kg), 0.0),
                    COALESCE(SUM(estimated_meals_served), 0),
                    COALESCE(SUM(co2e_avoided_kg), 0.0),
                    COALESCE(SUM(economic_value_saved_inr), 0.0),
                    COALESCE(SUM(total_route_distance_km), 0.0)
                FROM impact_runs
                """
            ).fetchone()
            latest = conn.execute(
                "SELECT active_rescues FROM impact_runs ORDER BY timestamp DESC, rowid DESC LIMIT 1"
            ).fetchone()

        return CumulativeImpactSummary(
            total_runs=int(row[0]),
            cumulative_food_rescued_kg=round(float(row[1]), 2),
            cumulative_meals_served=int(row[2]),
            cumulative_co2e_avoided_kg=round(float(row[3]), 2),
            cumulative_value_saved_inr=round(float(row[4]), 2),
            cumulative_distance_km=round(float(row[5]), 2),
            latest_active_rescues=int(latest[0]) if latest else 0,
        )

    def get_run_history(self, limit: int = 50) -> list[ImpactMetrics]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    run_id, timestamp, total_surplus_kg, food_rescued_kg, unmatched_kg,
                    rescue_rate_pct, estimated_meals_served, co2e_avoided_kg,
                    economic_value_saved_inr, total_route_distance_km, kg_rescued_per_km,
                    avg_shelf_life_margin_min, active_rescues
                FROM impact_runs
                ORDER BY timestamp DESC, rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            ImpactMetrics(
                run_id=r[0],
                timestamp=datetime.fromisoformat(r[1]),
                total_surplus_kg=r[2],
                food_rescued_kg=r[3],
                unmatched_kg=r[4],
                rescue_rate_pct=r[5],
                estimated_meals_served=r[6],
                co2e_avoided_kg=r[7],
                economic_value_saved_inr=r[8],
                total_route_distance_km=r[9],
                kg_rescued_per_km=r[10],
                avg_shelf_life_margin_min=r[11],
                active_rescues=r[12],
            )
            for r in rows
        ]

    def reset(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM impact_runs")
            conn.commit()
