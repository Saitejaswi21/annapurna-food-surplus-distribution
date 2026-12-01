"""Shared types, status tracking, and base class for the six specialised Annapurna AI agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from src.ai.llm_client import call_gemini_text, is_llm_configured
from src.analytics.impact import CO2E_FACTOR_PER_KG, MEAL_WEIGHT_KG
from src.models.schemas import Donor, FoodBatch, ImpactMetrics, NGO, NGORequirement, Vehicle
from src.solver.matcher import MatchResult
from src.solver.router import RoutingResult

AgentStatus = Literal["Idle", "Processing", "Completed", "Needs Information", "Error"]


class ChatMessage(BaseModel):
    """Single message in an agent's isolated conversation history."""

    role: Literal["user", "assistant"]
    content: str
    timestamp: datetime = Field(default_factory=datetime.now)
    mode_label: str = ""
    structured_data: dict[str, Any] = Field(default_factory=dict)


class AgentActivityEntry(BaseModel):
    """Record of an agent participation step in the workflow."""

    timestamp: datetime = Field(default_factory=datetime.now)
    agent_id: str
    agent_name: str
    status: AgentStatus
    action: str
    summary: str


class AgentResponse(BaseModel):
    """Standardized structured output returned by every specialised agent."""

    agent_id: str
    agent_name: str
    reply: str
    status: AgentStatus = "Completed"
    used_live_llm: bool = False
    mode_badge: str = "Demo Fallback Mode (Local Deterministic)"
    structured_data: dict[str, Any] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    participating_agents: list[str] = Field(default_factory=list)
    activity_entries: list[AgentActivityEntry] = Field(default_factory=list)


@dataclass
class PlatformContext:
    """Live snapshot of existing application data passed into agents."""

    reference_time: datetime
    donors: list[Donor] = field(default_factory=list)
    batches: list[FoodBatch] = field(default_factory=list)
    ngos: list[NGO] = field(default_factory=list)
    ngo_requirements: list[NGORequirement] = field(default_factory=list)
    vehicles: list[Vehicle] = field(default_factory=list)
    match_result: Optional[MatchResult] = None
    route_result: Optional[RoutingResult] = None
    impact_metrics: Optional[ImpactMetrics] = None
    max_travel_km: float = 18.0
    distance_penalty_alpha: float = 0.08
    min_viable_batch_kg: float = 5.0
    urban_speed_kmh: float = 22.0
    meal_weight_kg: float = MEAL_WEIGHT_KG
    co2e_factor_per_kg: float = CO2E_FACTOR_PER_KG
    added_batches: list[FoodBatch] = field(default_factory=list)
    added_requirements: list[NGORequirement] = field(default_factory=list)


class BaseAgent:
    """Base interface shared across all 6 specialised chatbots."""

    agent_id: str = "base"
    agent_name: str = "Base Agent"
    role_title: str = "Assistant"
    description: str = ""
    system_prompt: str = ""
    example_prompts: list[str] = []

    def respond(self, user_message: str, ctx: PlatformContext) -> AgentResponse:
        raise NotImplementedError

    def _polish_with_llm_if_configured(
        self,
        user_message: str,
        grounded_facts: str,
    ) -> tuple[str, bool, str]:
        """Use existing Gemini API ONLY if configured & working; otherwise label demo fallback clearly."""
        if not is_llm_configured():
            return grounded_facts, False, "Demo Fallback Mode (Local Rule-Based — No API Key)"

        prompt = (
            f"User message:\n{user_message}\n\n"
            f"Verified application facts (DO NOT invent numbers, matches, routes, ETAs, or safety certifications):\n"
            f"{grounded_facts}\n\n"
            "Write a clear, concise, helpful response grounded strictly in the verified facts above."
        )
        llm_text, err = call_gemini_text(self.system_prompt, prompt, timeout_sec=12.0, temperature=0.15)
        if llm_text:
            return llm_text, True, "Live Gemini LLM (Grounded in App Data)"
        return (
            f"{grounded_facts}\n\n*(Note: Live Gemini unavailable [{err}]; showing verified local fallback output.)*",
            False,
            "Demo Fallback Mode (Gemini Unavailable)",
        )
