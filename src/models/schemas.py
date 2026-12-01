"""Typed Pydantic v2 domain schemas for Annapurna (Surplus Food Redistribution Platform)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

FoodCategory = Literal[
    "cooked_meal",
    "bakery",
    "packaged_dry",
    "dairy_produce",
    "beverages",
]
DietaryType = Literal["veg", "non_veg"]
StorageCondition = Literal["refrigerated", "hot_held", "ambient"]
DonorType = Literal[
    "commercial_kitchen",
    "wedding_banquet",
    "hostel_mess",
    "hotel_caterer",
    "bakery_outlet",
]
NGODietaryPreference = Literal["veg_only", "any"]
StopNodeType = Literal["depot", "pickup", "dropoff"]
BatchStatus = Literal["registered", "matched", "collected", "delivered", "expired"]
ApprovalStatus = Literal["pending_approval", "approved", "rejected"]
DeliveryStatus = Literal["assigned", "picked_up", "delivered", "cancelled"]
CollectionPreference = Literal["volunteer_delivery", "self_pickup", "either"]
UrgencyLevel = Literal["normal", "high", "critical"]


class FoodBatch(BaseModel):
    """Represents a surplus food lot available from a donor."""

    batch_id: str = Field(..., min_length=1)
    donor_id: str = Field(..., min_length=1)
    food_name: str = Field(..., min_length=1)
    food_category: FoodCategory
    quantity_kg: float = Field(..., gt=0, le=5000)
    dietary_type: DietaryType
    storage_condition: StorageCondition
    cooked_or_packed_at: datetime
    earliest_pickup: datetime
    pickup_deadline: datetime
    safe_shelf_life_hours: float = Field(..., gt=0, le=720)
    expiry_time: datetime
    spoilage_urgency_weight: float = Field(default=1.5, ge=1.0, le=3.0)
    handling_advisory: str = Field(default="")
    source_text: Optional[str] = Field(default=None)
    # Multi-agent & safety tracking fields (with safe defaults for backward compatibility)
    preparation_time_known: bool = True
    storage_known: bool = True
    human_verification_required: bool = False
    safety_verified: bool = False
    safety_notes: str = ""
    is_demo: bool = False
    status: BatchStatus = "registered"

    @model_validator(mode="after")
    def _validate_pickup_window(self) -> "FoodBatch":
        if self.pickup_deadline < self.earliest_pickup:
            raise ValueError(
                f"pickup_deadline ({self.pickup_deadline}) cannot precede "
                f"earliest_pickup ({self.earliest_pickup}) for batch {self.batch_id}"
            )
        return self


class Donor(BaseModel):
    """Commercial kitchen, banquet hall, hostel mess, or caterer donating surplus."""

    donor_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    donor_type: DonorType
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    address: str = Field(..., min_length=1)
    contact_phone: str = Field(default="")
    batches: list[FoodBatch] = Field(default_factory=list)


class NGO(BaseModel):
    """Receiving shelter, community kitchen, or NGO."""

    ngo_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    address: str = Field(..., min_length=1)
    capacity_kg: float = Field(..., gt=0, le=10000)
    dietary_preference: NGODietaryPreference = "any"
    open_time: datetime
    close_time: datetime
    has_cold_storage: bool = False
    contact_phone: str = Field(default="")

    @model_validator(mode="after")
    def _validate_receiving_window(self) -> "NGO":
        if self.close_time <= self.open_time:
            raise ValueError(
                f"close_time ({self.close_time}) must be after open_time ({self.open_time}) "
                f"for NGO {self.ngo_id}"
            )
        return self


class NGORequirement(BaseModel):
    """Structured food demand record submitted by an NGO or shelter."""

    requirement_id: str = Field(..., min_length=1)
    ngo_id: str = Field(..., min_length=1)
    ngo_name: str = Field(..., min_length=1)
    beneficiary_count: int = Field(..., ge=1, le=50000)
    required_kg: float = Field(..., gt=0, le=10000)
    preferred_categories: list[FoodCategory] = Field(default_factory=lambda: ["cooked_meal"])
    dietary_preference: NGODietaryPreference = "any"
    location_address: str = Field(..., min_length=1)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    preferred_delivery_start: datetime
    preferred_delivery_end: datetime
    storage_capacity_kg: float = Field(..., gt=0, le=10000)
    has_cold_storage: bool = False
    collection_preference: CollectionPreference = "volunteer_delivery"
    urgency_level: UrgencyLevel = "normal"
    status: Literal["open", "partially_fulfilled", "fulfilled"] = "open"
    notes: str = ""
    is_demo: bool = False
    created_at: datetime = Field(default_factory=datetime.now)


class Vehicle(BaseModel):
    """Volunteer or fleet vehicle used for pickup and delivery."""

    vehicle_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    driver_name: str = Field(..., min_length=1)
    max_payload_kg: float = Field(..., gt=0, le=5000)
    depot_latitude: float = Field(..., ge=-90.0, le=90.0)
    depot_longitude: float = Field(..., ge=-180.0, le=180.0)
    depot_address: str = Field(default="Central Rescue Hub")
    shift_start: datetime
    shift_end: datetime
    is_refrigerated: bool = False
    avg_speed_kmh: float = Field(default=22.0, gt=0, le=100)

    @model_validator(mode="after")
    def _validate_shift_window(self) -> "Vehicle":
        if self.shift_end <= self.shift_start:
            raise ValueError(
                f"shift_end ({self.shift_end}) must be after shift_start ({self.shift_start}) "
                f"for vehicle {self.vehicle_id}"
            )
        return self


class MatchAllocation(BaseModel):
    """Represents a solver-produced match between a FoodBatch and an NGO."""

    allocation_id: str = Field(..., min_length=1)
    batch_id: str = Field(..., min_length=1)
    donor_id: str = Field(..., min_length=1)
    donor_name: str = Field(..., min_length=1)
    ngo_id: str = Field(..., min_length=1)
    ngo_name: str = Field(..., min_length=1)
    food_name: str = Field(..., min_length=1)
    food_category: FoodCategory
    dietary_type: DietaryType
    allocated_kg: float = Field(..., gt=0)
    distance_km: float = Field(..., ge=0)
    estimated_travel_min: float = Field(..., ge=0)
    urgency_weight: float = Field(..., ge=1.0, le=3.0)
    earliest_pickup: datetime
    pickup_deadline: datetime
    expiry_time: datetime
    ngo_open_time: datetime
    ngo_close_time: datetime


class MatchApprovalRecord(BaseModel):
    """Persistent match allocation with human approval status and AI rationale."""

    allocation_id: str
    batch_id: str
    donor_id: str
    donor_name: str
    ngo_id: str
    ngo_name: str
    food_name: str
    food_category: FoodCategory
    dietary_type: DietaryType
    allocated_kg: float
    distance_km: float
    estimated_travel_min: float
    urgency_weight: float
    explanation: str
    approval_status: ApprovalStatus = "pending_approval"
    approved_by: str = ""
    updated_at: datetime = Field(default_factory=datetime.now)


class VolunteerDispatchRecord(BaseModel):
    """Persistent volunteer pickup/delivery assignment linked to an approved match."""

    dispatch_id: str
    allocation_id: str
    batch_id: str
    vehicle_id: str
    vehicle_name: str
    driver_name: str
    donor_name: str
    ngo_name: str
    food_name: str
    allocated_kg: float
    pickup_eta: datetime
    dropoff_eta: datetime
    delivery_status: DeliveryStatus = "assigned"
    handling_advisory: str = ""
    updated_at: datetime = Field(default_factory=datetime.now)


class RouteStop(BaseModel):
    """Single stop along a vehicle's pickup-and-delivery route."""

    sequence: int = Field(..., ge=0)
    node_type: StopNodeType
    entity_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    eta: datetime
    eta_minutes_from_start: float = Field(..., ge=0)
    load_change_kg: float
    cumulative_load_kg: float = Field(..., ge=-1e-6)
    allocation_id: Optional[str] = None
    batch_id: Optional[str] = None
    food_name: Optional[str] = None

    @field_validator("cumulative_load_kg")
    @classmethod
    def _clamp_tiny_negative(cls, value: float) -> float:
        return 0.0 if -1e-6 <= value < 0.0 else value


class VehicleRoute(BaseModel):
    """Complete optimized route assigned to a single vehicle."""

    vehicle_id: str = Field(..., min_length=1)
    vehicle_name: str = Field(..., min_length=1)
    driver_name: str = Field(..., min_length=1)
    stops: list[RouteStop] = Field(default_factory=list)
    total_distance_km: float = Field(..., ge=0)
    total_duration_min: float = Field(..., ge=0)
    peak_load_kg: float = Field(..., ge=0)
    total_delivered_kg: float = Field(..., ge=0)
    polyline_coords: list[tuple[float, float]] = Field(default_factory=list)


class ImpactMetrics(BaseModel):
    """Auditable food-rescue social, economic, and environmental KPIs."""

    run_id: str = Field(..., min_length=1)
    timestamp: datetime
    total_surplus_kg: float = Field(..., ge=0)
    food_rescued_kg: float = Field(..., ge=0)
    unmatched_kg: float = Field(..., ge=0)
    rescue_rate_pct: float = Field(..., ge=0, le=100)
    estimated_meals_served: int = Field(..., ge=0)
    co2e_avoided_kg: float = Field(..., ge=0)
    economic_value_saved_inr: float = Field(..., ge=0)
    total_route_distance_km: float = Field(..., ge=0)
    kg_rescued_per_km: float = Field(..., ge=0)
    avg_shelf_life_margin_min: float = Field(..., ge=0)
    active_rescues: int = Field(..., ge=0)


class SafetyAlert(BaseModel):
    """Food safety monitoring flag requiring human review or urgent action."""

    alert_id: str
    batch_id: str
    food_name: str
    donor_name: str
    severity: Literal["critical", "warning", "info"]
    reason: str
    requires_human_verification: bool = True
    resolved: bool = False


class ActivityEvent(BaseModel):
    """Persistent operational timeline entry."""

    event_id: str
    timestamp: datetime
    actor: str
    event_type: str
    summary: str
    details: str = ""


class WorkflowStepState(BaseModel):
    """Tracks one step of the 12-stage automated rescue workflow."""

    step_key: str
    label: str
    agent_name: str
    status: Literal["pending", "in_progress", "completed", "blocked", "needs_approval"] = "pending"
    detail: str = ""
    updated_at: Optional[datetime] = None


class PipelineTotals(BaseModel):
    """Strict separation of donated, matched, collected, and delivered food totals."""

    donated_kg: float = 0.0
    matched_kg: float = 0.0
    approved_kg: float = 0.0
    collected_kg: float = 0.0
    delivered_kg: float = 0.0
    expired_kg: float = 0.0
    pending_approval_count: int = 0
