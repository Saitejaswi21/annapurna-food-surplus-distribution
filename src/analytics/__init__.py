"""Auditable waste-avoided counter and social/environmental impact analytics."""

from src.analytics.impact import (
    CO2E_FACTOR_PER_KG,
    DEFAULT_CATEGORY_VALUE_INR,
    MEAL_WEIGHT_KG,
    CategoryBreakdownRow,
    CumulativeImpactSummary,
    ImpactLedger,
    compute_category_breakdown,
    compute_impact_metrics,
)

__all__ = [
    "CO2E_FACTOR_PER_KG",
    "CategoryBreakdownRow",
    "CumulativeImpactSummary",
    "DEFAULT_CATEGORY_VALUE_INR",
    "ImpactLedger",
    "MEAL_WEIGHT_KG",
    "compute_category_breakdown",
    "compute_impact_metrics",
]
