"""Agent 2: NGO AI Assistant — collects and explains NGO demand, dietary rules, and capacity."""

from __future__ import annotations

import re
import uuid
from datetime import timedelta

from agents.base import AgentActivityEntry, AgentResponse, BaseAgent, PlatformContext
from prompts.ngo_prompt import NGO_SYSTEM_PROMPT
from src.models.schemas import FoodCategory, NGO, NGODietaryPreference, NGORequirement, UrgencyLevel


class NGOAgent(BaseAgent):
    agent_id = "ngo_ai"
    agent_name = "NGO AI"
    role_title = "NGO Demand & Beneficiary Specialist"
    description = (
        "Captures beneficiary counts, food quantity & categories, dietary restrictions, "
        "delivery windows, storage capacity, and urgency from shelters and NGOs."
    )
    system_prompt = NGO_SYSTEM_PROMPT
    example_prompts = [
        "What requirements do you need from an NGO to receive surplus food?",
        "We are Hope Shelter in Sector 14 feeding 120 people, veg only, need 48 kg cooked meals before 9 PM, have cold storage.",
        "Show current NGOs and remaining capacity in the live pool.",
    ]

    def respond(self, user_message: str, ctx: PlatformContext) -> AgentResponse:
        text = user_message.strip()
        lower = text.lower()

        # Informational / directory query
        if any(kw in lower for kw in ("what requirement", "what info", "what do you need", "how to register", "show current ngo", "list ngo", "existing ngo")):
            total_cap = sum(n.capacity_kg for n in ctx.ngos)
            veg_only_cnt = sum(1 for n in ctx.ngos if n.dietary_preference == "veg_only")
            lines = [
                "**NGO Requirements Checklist (for Accurate Matching):**",
                "1. **NGO / Shelter Name & Location** (address or sector for distance calculation)",
                "2. **Beneficiary Count & Required Quantity (kg)** (e.g., 120 people ≈ 48 kg at 0.4 kg/meal)",
                "3. **Dietary Restrictions** (`veg_only` vs `any`)",
                "4. **Preferred Food Categories** (`cooked_meal`, `bakery`, `packaged_dry`, `dairy_produce`)",
                "5. **Receiving Time Window** (open & close hours) and **Collection Preference** (volunteer delivery vs self-pickup)",
                "6. **Storage Capacity & Cold Storage Availability** (`has_cold_storage`)",
                "7. **Urgency Level** (`normal`, `high`, or `critical`)",
                "",
                f"**Live Pool Snapshot:** `{len(ctx.ngos)}` registered NGOs (`{veg_only_cnt}` veg-only, total capacity `{total_cap:.1f} kg`).",
            ]
            for n in ctx.ngos[:5]:
                lines.append(
                    f"- **{n.name}** (`{n.ngo_id}`): {n.capacity_kg:.0f} kg cap | `{n.dietary_preference}` | "
                    f"{n.open_time.strftime('%H:%M')}–{n.close_time.strftime('%H:%M')} | Cold storage: {'Yes' if n.has_cold_storage else 'No'}"
                )

            grounded = "\n".join(lines)
            reply, used_llm, badge = self._polish_with_llm_if_configured(text, grounded)
            return AgentResponse(
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                reply=reply,
                status="Completed",
                used_live_llm=used_llm,
                mode_badge=badge,
                structured_data={"ngo_count": len(ctx.ngos), "total_capacity_kg": total_cap},
                participating_agents=[self.agent_name],
                activity_entries=[
                    AgentActivityEntry(
                        agent_id=self.agent_id,
                        agent_name=self.agent_name,
                        status="Completed",
                        action="explain_ngo_requirements",
                        summary=f"Shared NGO intake criteria and summarized {len(ctx.ngos)} active NGOs ({total_cap:.0f} kg capacity).",
                    )
                ],
            )

        # Extract NGO requirement from natural language
        ben_match = re.search(r"(\d+)\s*(?:people|persons|beneficiaries|residents|children|meals|plates)\b", lower)
        kg_match = re.search(r"(\d+(?:\.\d+)?)\s*(?:kg|kgs|kilos|kilograms)\b", lower)
        beneficiaries = int(ben_match.group(1)) if ben_match else None
        required_kg = float(kg_match.group(1)) if kg_match else (round(beneficiaries * ctx.meal_weight_kg, 1) if beneficiaries else None)

        diet_pref: NGODietaryPreference = "veg_only" if any(k in lower for k in ("veg only", "veg-only", "pure veg", "vegetarian only")) else "any"
        cold = any(k in lower for k in ("cold storage", "fridge", "refrigerat", "chiller"))
        collection_pref = "self_pickup" if "self pickup" in lower or "self-pickup" in lower else "volunteer_delivery"
        urgency: UrgencyLevel = "critical" if "critical" in lower or "emergency" in lower else ("high" if "urgent" in lower else "normal")

        cats: list[FoodCategory] = []
        if any(k in lower for k in ("cooked", "meal", "rice", "pulao", "dal", "curry")):
            cats.append("cooked_meal")
        if any(k in lower for k in ("bakery", "bread", "bun")):
            cats.append("bakery")
        if any(k in lower for k in ("dry", "packaged", "biscuit", "ration")):
            cats.append("packaged_dry")
        if not cats:
            cats = ["cooked_meal"]

        name_match = re.search(r"(?:we are|ngo|shelter|home|kitchen)\s+([A-Za-z][A-Za-z0-9\s'&-]{2,40}?)(?:\s+(?:in|at|feeding|need|with|,|$))", text, re.IGNORECASE)
        ngo_name = name_match.group(1).strip().title() if name_match else ""

        missing: list[str] = []
        if not ngo_name:
            missing.append("NGO / shelter name")
        if required_kg is None:
            missing.append("beneficiary count or required quantity (kg)")

        if missing:
            lines = [
                "**Partial NGO Requirement Captured — Clarification Needed:**",
                f"- Dietary preference detected: `{diet_pref}` | Cold storage: `{'Yes' if cold else 'No'}` | Categories: `{', '.join(cats)}`",
                "\nPlease provide the missing details so I can register your requirement:",
            ] + [f"- **{m}**" for m in missing]
            grounded = "\n".join(lines)
            reply, used_llm, badge = self._polish_with_llm_if_configured(text, grounded)
            return AgentResponse(
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                reply=reply,
                status="Needs Information",
                used_live_llm=used_llm,
                mode_badge=badge,
                missing_fields=missing,
                participating_agents=[self.agent_name],
                activity_entries=[
                    AgentActivityEntry(
                        agent_id=self.agent_id,
                        agent_name=self.agent_name,
                        status="Needs Information",
                        action="clarify_ngo_requirement",
                        summary=f"Requested missing NGO fields: {', '.join(missing)}.",
                    )
                ],
            )

        base_ngo = ctx.ngos[0] if ctx.ngos else None
        ref_lat = base_ngo.latitude if base_ngo else 28.6139
        ref_lon = base_ngo.longitude if base_ngo else 77.2090
        req_id = f"REQ-{uuid.uuid4().hex[:5].upper()}"
        ngo_id = f"NGO-{uuid.uuid4().hex[:5].upper()}"

        new_ngo = NGO(
            ngo_id=ngo_id,
            name=ngo_name,
            latitude=round(ref_lat + 0.008, 6),
            longitude=round(ref_lon + 0.006, 6),
            address=f"{ngo_name} Service Zone",
            capacity_kg=float(required_kg),
            dietary_preference=diet_pref,
            open_time=ctx.reference_time,
            close_time=ctx.reference_time + timedelta(hours=6),
            has_cold_storage=cold,
        )
        new_req = NGORequirement(
            requirement_id=req_id,
            ngo_id=ngo_id,
            ngo_name=ngo_name,
            beneficiary_count=beneficiaries or max(1, int(round(float(required_kg) / ctx.meal_weight_kg))),
            required_kg=float(required_kg),
            preferred_categories=cats,
            dietary_preference=diet_pref,
            location_address=new_ngo.address,
            latitude=new_ngo.latitude,
            longitude=new_ngo.longitude,
            preferred_delivery_start=new_ngo.open_time,
            preferred_delivery_end=new_ngo.close_time,
            storage_capacity_kg=float(required_kg),
            has_cold_storage=cold,
            collection_preference=collection_pref,  # type: ignore[arg-type]
            urgency_level=urgency,
            notes=text,
        )
        ctx.ngos.append(new_ngo)
        ctx.ngo_requirements.append(new_req)
        ctx.added_requirements.append(new_req)

        grounded = (
            f"**Registered NGO Requirement (`{new_req.requirement_id}`):**\n"
            f"- **NGO / Shelter:** {new_req.ngo_name} (`{new_ngo.ngo_id}`)\n"
            f"- **Beneficiaries:** {new_req.beneficiary_count} people\n"
            f"- **Required Quantity:** {new_req.required_kg:.1f} kg\n"
            f"- **Dietary Restriction:** `{new_req.dietary_preference}` | **Cold Storage:** {'Yes' if cold else 'No'}\n"
            f"- **Delivery Window:** {new_req.preferred_delivery_start.strftime('%H:%M')}–{new_req.preferred_delivery_end.strftime('%H:%M')} (`{collection_pref}`)\n"
            f"- **Urgency:** `{urgency}` | **Categories:** `{', '.join(cats)}`\n"
            f"- Added to live NGO matching pool (`{len(ctx.ngos)}` total NGOs)."
        )
        reply, used_llm, badge = self._polish_with_llm_if_configured(text, grounded)
        return AgentResponse(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            reply=reply,
            status="Completed",
            used_live_llm=used_llm,
            mode_badge=badge,
            structured_data={"ngo_requirement": new_req.model_dump(mode="json")},
            participating_agents=[self.agent_name],
            activity_entries=[
                AgentActivityEntry(
                    agent_id=self.agent_id,
                    agent_name=self.agent_name,
                    status="Completed",
                    action="register_ngo_requirement",
                    summary=f"Registered {new_req.ngo_name} demand: {new_req.required_kg:.1f} kg ({new_req.beneficiary_count} beneficiaries).",
                )
            ],
        )
