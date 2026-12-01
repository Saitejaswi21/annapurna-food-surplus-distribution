"""Unit tests for Phase 2 Smart Surplus Intake & Shelf-Life Estimator."""

from __future__ import annotations

from datetime import datetime
from unittest.mock import patch

from src.ai.intake_engine import _GeminiIntakePayload, parse_surplus_alert
from src.models.schemas import FoodBatch

REF_TIME = datetime(2026, 12, 1, 14, 0, 0)

SAMPLE_ALERTS = [
    "65 kg veg pulao and dal left over from banquet at Sector 17, cooked at 1 PM, kept warm, needs pickup before 6 PM",
    "Approx 40 kg chicken biryani and salan from hotel buffet, ambient counter 2 hours ago, urgent pickup within 2 hours",
    "120 packs of sealed dry khichdi and whole wheat bread loaves in bakery store room, pickup by 8 PM",
]


def test_fallback_parses_three_messy_alerts_into_valid_food_batches() -> None:
    results = [
        parse_surplus_alert(
            raw_text=msg,
            ambient_temp_c=33.0,
            current_time=REF_TIME,
            donor_id=f"DON-T{idx}",
            use_gemini=False,
        )
        for idx, msg in enumerate(SAMPLE_ALERTS, start=1)
    ]

    for res in results:
        assert res.used_fallback is True
        assert isinstance(res.batch, FoodBatch)
        assert res.batch.quantity_kg > 0
        assert 1.0 <= res.batch.spoilage_urgency_weight <= 3.0
        assert res.batch.pickup_deadline >= res.batch.earliest_pickup
        assert len(res.batch.handling_advisory) > 5

    # Specific semantic checks
    b1, b2, b3 = [r.batch for r in results]
    assert b1.quantity_kg == 65.0
    assert b1.dietary_type == "veg"
    assert b1.storage_condition == "hot_held"
    assert b1.food_category == "cooked_meal"

    assert b2.quantity_kg == 40.0
    assert b2.dietary_type == "non_veg"
    assert b2.storage_condition == "ambient"
    assert b2.spoilage_urgency_weight >= 2.5

    # 120 packs -> 48.0 kg
    assert b3.quantity_kg == 48.0
    assert b3.dietary_type == "veg"
    assert b3.spoilage_urgency_weight < b2.spoilage_urgency_weight


def test_gemini_structured_api_path_with_mocked_client() -> None:
    mock_payload = _GeminiIntakePayload(
        food_name="Veg Pulao and Dal Tadka",
        food_category="cooked_meal",
        quantity_kg=65.0,
        dietary_type="veg",
        storage_condition="hot_held",
        hours_since_prepared=1.0,
        pickup_deadline_hours_from_now=4.0,
        safe_shelf_life_hours=4.2,
        spoilage_urgency_weight=2.65,
        handling_advisory="Keep covered in insulated containers; deliver within 3.2 hrs.",
    )

    with patch("src.ai.intake_engine._call_gemini_structured", return_value=mock_payload):
        res = parse_surplus_alert(
            raw_text=SAMPLE_ALERTS[0],
            ambient_temp_c=31.0,
            current_time=REF_TIME,
            use_gemini=True,
            api_key="dummy-test-key",
            model_name="gemini-2.5-flash",
        )

    assert res.used_fallback is False
    assert res.provider == "gemini:gemini-2.5-flash"
    assert res.batch.food_name == "Veg Pulao and Dal Tadka"
    assert res.batch.quantity_kg == 65.0
    assert res.batch.spoilage_urgency_weight == 2.65


def test_gemini_rate_limit_gracefully_falls_back() -> None:
    with patch("src.ai.intake_engine._call_gemini_structured", side_effect=RuntimeError("429 Resource Exhausted")):
        res = parse_surplus_alert(
            raw_text=SAMPLE_ALERTS[1],
            ambient_temp_c=34.0,
            current_time=REF_TIME,
            use_gemini=True,
            api_key="dummy-test-key",
        )

    assert res.used_fallback is True
    assert isinstance(res.batch, FoodBatch)
    assert res.batch.dietary_type == "non_veg"
    assert any("RuntimeError" in w for w in res.warnings)
