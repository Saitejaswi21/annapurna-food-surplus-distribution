"""Smart Surplus Intake & Shelf-Life Estimator (Gemini + deterministic fallback)."""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timedelta
from typing import Optional

from pydantic import BaseModel, Field

from src.models.schemas import DietaryType, FoodBatch, FoodCategory, StorageCondition

# Base safe shelf life (hours) at ~25 C ambient before temperature & storage adjustments
_CATEGORY_BASE_SHELF_LIFE_H: dict[FoodCategory, float] = {
    "cooked_meal": 4.0,
    "dairy_produce": 5.0,
    "bakery": 10.0,
    "beverages": 8.0,
    "packaged_dry": 12.0,
}

_NON_VEG_KEYWORDS = (
    "chicken",
    "mutton",
    "lamb",
    "fish",
    "prawn",
    "egg",
    "keema",
    "meat",
    "non-veg",
    "non veg",
    "nonveg",
    "seekh",
    "tandoori chicken",
    "butter chicken",
)

_VEG_OVERRIDE_KEYWORDS = ("veg only", "pure veg", "vegetarian", "veg pulao", "veg biryani", "paneer")

_COOKED_KEYWORDS = (
    "pulao",
    "biryani",
    "dal",
    "rice",
    "curry",
    "curries",
    "sabzi",
    "roti",
    "naan",
    "chapati",
    "rajma",
    "chole",
    "sambar",
    "idli",
    "dosa",
    "khichdi",
    "kheer",
    "halwa",
    "cooked",
    "thali",
    "paneer",
    "chicken",
    "mutton",
)

_BAKERY_KEYWORDS = ("bread", "bun", "cake", "pastry", "muffin", "croissant", "puff", "bakery", "loaf", "biscuit")
_DAIRY_KEYWORDS = ("curd", "yogurt", "milk", "lassi", "buttermilk", "cheese", "kheer", "rasmalai")
_PACKAGED_KEYWORDS = ("packaged", "sealed", "packet", "carton", "dry", "rusk", "chips", "tetra", "ready-to-eat")
_BEVERAGE_KEYWORDS = ("juice", "tea", "coffee", "beverage", "drink", "sharbat")


class _GeminiIntakePayload(BaseModel):
    """Structured JSON schema expected from Gemini extraction."""

    food_name: str = Field(..., min_length=1)
    food_category: FoodCategory
    quantity_kg: float = Field(..., gt=0, le=5000)
    dietary_type: DietaryType
    storage_condition: StorageCondition
    hours_since_prepared: float = Field(default=0.5, ge=0.0, le=24.0)
    pickup_deadline_hours_from_now: float = Field(default=3.0, gt=0.25, le=24.0)
    safe_shelf_life_hours: float = Field(..., gt=0.5, le=48.0)
    spoilage_urgency_weight: float = Field(..., ge=1.0, le=3.0)
    handling_advisory: str = Field(..., min_length=1)


class IntakeResult(BaseModel):
    """Output wrapper returned by the surplus intake engine."""

    batch: FoodBatch
    used_fallback: bool
    provider: str
    warnings: list[str] = Field(default_factory=list)


def _compute_urgency_and_shelf_life(
    category: FoodCategory,
    storage: StorageCondition,
    dietary: DietaryType,
    ambient_temp_c: float,
    hours_since_prepared: float,
) -> tuple[float, float]:
    """Food-safety shelf-life and urgency model for Indian ambient temperatures."""
    base_h = _CATEGORY_BASE_SHELF_LIFE_H[category]

    if storage == "refrigerated":
        storage_factor = 1.75
    elif storage == "hot_held":
        storage_factor = 1.05
    else:  # ambient
        storage_factor = 0.85 if category in ("cooked_meal", "dairy_produce") else 1.0

    # Ambient thermal penalty above 25 C for non-refrigerated food
    temp_penalty = 1.0
    if storage != "refrigerated" and ambient_temp_c > 25.0:
        excess = min(ambient_temp_c - 25.0, 20.0)
        temp_penalty = max(0.55, 1.0 - 0.02 * excess)

    dietary_factor = 0.9 if (dietary == "non_veg" and category == "cooked_meal") else 1.0

    safe_shelf_life_h = round(max(1.5, min(24.0, base_h * storage_factor * temp_penalty * dietary_factor)), 2)
    remaining_h = max(0.5, safe_shelf_life_h - hours_since_prepared)

    # Higher urgency (closer to 3.0) when remaining safe shelf-life is short
    if remaining_h <= 2.0:
        urgency = 2.95
    elif remaining_h <= 3.5:
        urgency = 2.6
    elif remaining_h <= 5.5:
        urgency = 2.1
    elif remaining_h <= 8.0:
        urgency = 1.6
    else:
        urgency = 1.2

    if storage == "ambient" and category in ("cooked_meal", "dairy_produce"):
        urgency = min(3.0, urgency + 0.2)

    return safe_shelf_life_h, round(min(3.0, max(1.0, urgency)), 2)


def _parse_clock_time(match_str: str, ref_time: datetime) -> datetime:
    """Parse '1 PM', '6:30 pm', or '18:00' relative to ref_time's calendar date."""
    m = re.match(r"^\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*$", match_str, re.IGNORECASE)
    if not m:
        return ref_time
    hour = int(m.group(1))
    minute = int(m.group(2) or 0)
    ampm = (m.group(3) or "").lower()
    if ampm == "pm" and hour < 12:
        hour += 12
    elif ampm == "am" and hour == 12:
        hour = 0
    hour = min(23, max(0, hour))
    minute = min(59, max(0, minute))
    return ref_time.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _extract_quantity_kg(text: str) -> tuple[float, list[str]]:
    warnings: list[str] = []
    kg_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|kgs|kilo|kilos|kilogram|kilograms)\b", text, re.IGNORECASE)
    if kg_match:
        return min(5000.0, max(1.0, float(kg_match.group(1)))), warnings

    serv_match = re.search(
        r"(\d+)\s+(?:[A-Za-z-]+\s+){0,3}(?:plates?|meals?|servings?|boxes?|packets?|packs?|thalis?|trays?)\b",
        text,
        re.IGNORECASE,
    )
    if serv_match:
        count = int(serv_match.group(1))
        est_kg = round(max(1.0, count * 0.4), 1)
        warnings.append(f"Converted {count} servings/packs to {est_kg} kg at 0.4 kg/serving.")
        return est_kg, warnings

    warnings.append("No explicit weight found in message; defaulted to 25.0 kg.")
    return 25.0, warnings


def _extract_food_name(text: str, category: FoodCategory) -> str:
    # Look for dish phrase before 'left over', 'surplus', 'available', 'cooked', 'from'
    cleaned = re.sub(
        r"\b\d+(?:\.\d+)?\s*(?:kg|kgs|kilos|kilograms|plates?|meals?|servings?|packs?)\b",
        "",
        text,
        flags=re.IGNORECASE,
    )
    m = re.search(
        r"(?:of\s+)?([A-Za-z][A-Za-z0-9\s,&/-]{3,55}?)(?:\s+(?:left\s*over|leftover|surplus|available|from|cooked|prepared|kept|packed|needs|pickup))",
        cleaned,
        re.IGNORECASE,
    )
    if m:
        candidate = re.sub(r"\s+", " ", m.group(1)).strip(" ,.-")
        if len(candidate) >= 3:
            return candidate.title()

    defaults = {
        "cooked_meal": "Prepared Surplus Meal Trays",
        "bakery": "Assorted Bakery Surplus",
        "packaged_dry": "Packaged Dry Food Cartons",
        "dairy_produce": "Chilled Dairy Surplus",
        "beverages": "Packaged Beverages",
    }
    return defaults[category]


def _rule_based_fallback(
    raw_text: str,
    ambient_temp_c: float,
    ref_time: datetime,
    donor_id: str,
    batch_id: str,
    reason: str,
) -> IntakeResult:
    lower = raw_text.lower()
    warnings: list[str] = [reason]

    quantity_kg, qty_warnings = _extract_quantity_kg(raw_text)
    warnings.extend(qty_warnings)

    # Dietary classification
    has_non_veg = any(kw in lower for kw in _NON_VEG_KEYWORDS)
    has_veg_override = any(kw in lower for kw in _VEG_OVERRIDE_KEYWORDS)
    if has_non_veg and not ("veg" in lower and not "non-veg" in lower and not "non veg" in lower and has_veg_override):
        dietary_type: DietaryType = "non_veg"
    elif "veg" in lower or has_veg_override:
        dietary_type = "veg"
    else:
        dietary_type = "veg"

    # Food category classification
    if any(kw in lower for kw in _PACKAGED_KEYWORDS):
        category: FoodCategory = "packaged_dry"
    elif any(kw in lower for kw in _BAKERY_KEYWORDS):
        category = "bakery"
    elif any(kw in lower for kw in _DAIRY_KEYWORDS):
        category = "dairy_produce"
    elif any(kw in lower for kw in _BEVERAGE_KEYWORDS):
        category = "beverages"
    elif any(kw in lower for kw in _COOKED_KEYWORDS):
        category = "cooked_meal"
    else:
        category = "cooked_meal"

    # Storage condition (use word boundaries to avoid 'hotel' matching 'hot')
    if any(kw in lower for kw in ("fridge", "refrigerat", "chilled", "cold storage", "freezer", "iced")):
        storage: StorageCondition = "refrigerated"
    elif any(kw in lower for kw in ("ambient", "room temp", "room temperature")):
        storage = "ambient"
    elif re.search(r"\b(kept warm|hot[- ]held|hot|chafing|insulated|bain marie|thermo)\b", lower):
        storage = "hot_held"
    else:
        storage = "ambient"

    # Cooked timestamp parsing
    cooked_at = ref_time - timedelta(minutes=30)
    cooked_match = re.search(
        r"(?:cooked|prepared|made|packed)\s+(?:at|around)?\s*(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)",
        lower,
    )
    ago_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:hr|hrs|hour|hours)\s+ago", lower)
    if cooked_match:
        parsed = _parse_clock_time(cooked_match.group(1), ref_time)
        if parsed > ref_time + timedelta(hours=1):
            parsed -= timedelta(days=1)
        cooked_at = parsed
    elif ago_match:
        cooked_at = ref_time - timedelta(hours=float(ago_match.group(1)))

    hours_since_prepared = max(0.0, (ref_time - cooked_at).total_seconds() / 3600.0)

    safe_shelf_life_h, urgency = _compute_urgency_and_shelf_life(
        category=category,
        storage=storage,
        dietary=dietary_type,
        ambient_temp_c=ambient_temp_c,
        hours_since_prepared=hours_since_prepared,
    )

    expiry_time = cooked_at + timedelta(hours=safe_shelf_life_h)

    # Pickup deadline parsing
    deadline_match = re.search(
        r"(?:before|by|until|till|pickup\s+before)\s+(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)",
        lower,
    )
    within_match = re.search(r"within\s+(\d+(?:\.\d+)?)\s*(?:hr|hrs|hour|hours)", lower)

    earliest_pickup = ref_time
    if deadline_match:
        pickup_deadline = _parse_clock_time(deadline_match.group(1), ref_time)
        if pickup_deadline <= earliest_pickup:
            pickup_deadline += timedelta(hours=12)
    elif within_match:
        pickup_deadline = earliest_pickup + timedelta(hours=float(within_match.group(1)))
    else:
        default_window_h = max(1.0, min(4.0, safe_shelf_life_h - hours_since_prepared))
        pickup_deadline = earliest_pickup + timedelta(hours=default_window_h)

    if pickup_deadline < earliest_pickup:
        pickup_deadline = earliest_pickup + timedelta(hours=1.5)

    remaining_hours = max(0.5, (expiry_time - ref_time).total_seconds() / 3600.0)
    if storage == "refrigerated":
        advisory = f"Maintain cold chain (<5 C); deliver within {remaining_hours:.1f} hrs."
    elif category == "cooked_meal":
        advisory = f"Keep covered; prioritize dispatch and deliver within {remaining_hours:.1f} hrs."
    elif category == "bakery":
        advisory = f"Pack in dry breathable crates; distribute within {remaining_hours:.1f} hrs."
    else:
        advisory = f"Check packaging seal integrity; distribute within {remaining_hours:.1f} hrs."

    food_name = _extract_food_name(raw_text, category)

    batch = FoodBatch(
        batch_id=batch_id,
        donor_id=donor_id,
        food_name=food_name,
        food_category=category,
        quantity_kg=round(quantity_kg, 1),
        dietary_type=dietary_type,
        storage_condition=storage,
        cooked_or_packed_at=cooked_at,
        earliest_pickup=earliest_pickup,
        pickup_deadline=pickup_deadline,
        safe_shelf_life_hours=safe_shelf_life_h,
        expiry_time=expiry_time,
        spoilage_urgency_weight=urgency,
        handling_advisory=advisory,
        source_text=raw_text,
    )
    return IntakeResult(
        batch=batch,
        used_fallback=True,
        provider="rule_based_fallback",
        warnings=warnings,
    )


def _call_gemini_structured(
    raw_text: str,
    ambient_temp_c: float,
    ref_time: datetime,
    api_key: str,
    model_name: str,
) -> _GeminiIntakePayload:
    """Invoke Google Gemini API using structured JSON output."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = (
        "You are a food-safety and surplus-rescue logistics intake analyst in India.\n"
        f"Current timestamp: {ref_time.isoformat()}\n"
        f"Ambient temperature: {ambient_temp_c:.1f} C\n"
        f"Donor alert message:\n\"\"\"{raw_text}\"\"\"\n\n"
        "Extract structured surplus food details, estimate safe_shelf_life_hours (from preparation time) "
        "accounting for food category, storage condition, and ambient temperature, assign a normalized "
        "spoilage_urgency_weight between 1.0 (long-life dry/packaged) and 3.0 (highly perishable cooked food "
        "at warm ambient), and write a concise volunteer handling_advisory."
    )

    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=_GeminiIntakePayload,
            temperature=0.1,
        ),
    )

    parsed_obj = getattr(response, "parsed", None)
    if isinstance(parsed_obj, _GeminiIntakePayload):
        return parsed_obj
    raw_json = (response.text or "").strip()
    return _GeminiIntakePayload.model_validate(json.loads(raw_json))


def parse_surplus_alert(
    raw_text: str,
    ambient_temp_c: float = 30.0,
    current_time: Optional[datetime] = None,
    donor_id: str = "DON-CUSTOM",
    batch_id: Optional[str] = None,
    use_gemini: bool = True,
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
) -> IntakeResult:
    """Convert an unstructured donor alert into a validated ``FoodBatch``.

    Uses Google Gemini structured JSON output when ``GEMINI_API_KEY`` is available and
    ``use_gemini`` is True; seamlessly falls back to a deterministic regex + food-safety
    lookup table offline or on API errors.
    """
    if not raw_text or not raw_text.strip():
        raise ValueError("raw_text cannot be empty.")

    ref_time = current_time or datetime.now().replace(second=0, microsecond=0)
    resolved_batch_id = batch_id or f"BAT-{uuid.uuid4().hex[:6].upper()}"
    resolved_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "").strip()
    resolved_model = model_name or os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    if not use_gemini or not resolved_key:
        reason = "Gemini disabled by caller; used offline rule-based parser." if not use_gemini else (
            "GEMINI_API_KEY not configured; used offline rule-based food-safety fallback."
        )
        return _rule_based_fallback(
            raw_text=raw_text,
            ambient_temp_c=ambient_temp_c,
            ref_time=ref_time,
            donor_id=donor_id,
            batch_id=resolved_batch_id,
            reason=reason,
        )

    try:
        payload = _call_gemini_structured(
            raw_text=raw_text,
            ambient_temp_c=ambient_temp_c,
            ref_time=ref_time,
            api_key=resolved_key,
            model_name=resolved_model,
        )
        cooked_at = ref_time - timedelta(hours=payload.hours_since_prepared)
        earliest_pickup = ref_time
        pickup_deadline = ref_time + timedelta(hours=payload.pickup_deadline_hours_from_now)
        expiry_time = cooked_at + timedelta(hours=payload.safe_shelf_life_hours)

        batch = FoodBatch(
            batch_id=resolved_batch_id,
            donor_id=donor_id,
            food_name=payload.food_name.strip(),
            food_category=payload.food_category,
            quantity_kg=round(payload.quantity_kg, 1),
            dietary_type=payload.dietary_type,
            storage_condition=payload.storage_condition,
            cooked_or_packed_at=cooked_at,
            earliest_pickup=earliest_pickup,
            pickup_deadline=pickup_deadline,
            safe_shelf_life_hours=round(payload.safe_shelf_life_hours, 2),
            expiry_time=expiry_time,
            spoilage_urgency_weight=round(min(3.0, max(1.0, payload.spoilage_urgency_weight)), 2),
            handling_advisory=payload.handling_advisory.strip(),
            source_text=raw_text,
        )
        return IntakeResult(
            batch=batch,
            used_fallback=False,
            provider=f"gemini:{resolved_model}",
            warnings=[],
        )
    except Exception as exc:
        return _rule_based_fallback(
            raw_text=raw_text,
            ambient_temp_c=ambient_temp_c,
            ref_time=ref_time,
            donor_id=donor_id,
            batch_id=resolved_batch_id,
            reason=f"Gemini API unavailable ({type(exc).__name__}); used offline food-safety fallback.",
        )
