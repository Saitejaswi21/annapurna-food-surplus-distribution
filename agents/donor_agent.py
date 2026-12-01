"""Agent 1: Donor AI Assistant — parses natural-language surplus donations and flags missing info."""

from __future__ import annotations

import re

from agents.base import AgentActivityEntry, AgentResponse, BaseAgent, PlatformContext
from prompts.donor_prompt import DONOR_SYSTEM_PROMPT
from src.ai.intake_engine import parse_surplus_alert


class DonorAgent(BaseAgent):
    agent_id = "donor_ai"
    agent_name = "Donor AI"
    role_title = "Surplus Donation Intake Specialist"
    description = (
        "Understands informal kitchen/banquet messages, extracts food, quantity, prep time, "
        "storage, diet & pickup deadline, detects urgency, and asks follow-up questions."
    )
    system_prompt = DONOR_SYSTEM_PROMPT
    example_prompts = [
        "I have 40 vegetarian meal boxes prepared at 5 PM. They are available for pickup before 8 PM.",
        "65 kg veg pulao and dal left over from banquet at Sector 17, cooked at 1 PM, kept warm, needs pickup before 6 PM",
        "Approx 30 kg chicken biryani from hotel buffet, ambient temp, urgent pickup within 2 hours",
    ]

    def respond(self, user_message: str, ctx: PlatformContext) -> AgentResponse:
        text = user_message.strip()
        if not text:
            return AgentResponse(
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                status="Needs Information",
                reply="Please describe the surplus food you'd like to donate (food item, quantity/boxes, prep time, storage, location, and pickup deadline).",
                missing_fields=["food_name", "quantity", "pickup_deadline"],
                participating_agents=[self.agent_name],
            )

        lower = text.lower()
        default_donor = ctx.donors[0] if ctx.donors else None
        donor_id = default_donor.donor_id if default_donor else "DON-001"

        intake = parse_surplus_alert(
            raw_text=text,
            ambient_temp_c=30.0,
            current_time=ctx.reference_time,
            donor_id=donor_id,
            use_gemini=True,
        )
        batch = intake.batch

        # Check explicitly what details were present vs missing in the user's message
        prep_known = bool(
            re.search(r"\b(prepared|cooked|made|packed)\s+(at|around)?\s*\d", lower)
            or re.search(r"\d+\s*(hr|hrs|hour|hours)\s+ago", lower)
        )
        storage_known = bool(
            re.search(r"\b(fridge|refrigerat|chilled|cold|freezer|kept warm|hot|chafing|insulated|ambient|room temp)\b", lower)
        )
        location_known = bool(
            re.search(r"\b(sector|road|rd|marg|nagar|hotel|banquet|hostel|kitchen|block|gate|at\s+[a-z]{3,})\b", lower)
        )
        deadline_known = bool(
            re.search(r"\b(before|by|until|till|within)\s+\d", lower)
        )
        qty_known = bool(
            re.search(r"\d+(?:\.\d+)?\s*(?:kg|kgs|kilo|kilos|kilograms)\b", lower)
            or re.search(r"\d+\s+(?:[a-z-]+\s+){0,3}(?:plates?|meals?|servings?|boxes?|packets?|packs?|thalis?|trays?)\b", lower)
        )

        missing_fields: list[str] = []
        if not qty_known:
            missing_fields.append("quantity / unit")
        if not prep_known:
            missing_fields.append("preparation time")
        if not storage_known:
            missing_fields.append("storage condition (hot-held / refrigerated / ambient)")
        if not location_known:
            missing_fields.append("pickup location / kitchen address")
        if not deadline_known:
            missing_fields.append("pickup deadline")

        # Mark safety flags accurately on extracted batch
        batch = batch.model_copy(
            update={
                "preparation_time_known": prep_known,
                "storage_known": storage_known,
                "human_verification_required": (not prep_known or not storage_known),
            }
        )

        # Avoid duplicate batch registration in same session
        already_added = any(
            b.food_name.lower() == batch.food_name.lower()
            and abs(b.quantity_kg - batch.quantity_kg) < 0.2
            and b.pickup_deadline.strftime("%H:%M") == batch.pickup_deadline.strftime("%H:%M")
            for b in ctx.batches
        )
        registered_now = False
        if qty_known and deadline_known and not already_added:
            ctx.batches.append(batch)
            ctx.added_batches.append(batch)
            registered_now = True

        urgency_label = (
            "HIGH / URGENT"
            if batch.spoilage_urgency_weight >= 2.5
            else ("MEDIUM" if batch.spoilage_urgency_weight >= 1.8 else "LOW")
        )
        unit_note = "boxes/packs converted @ 0.4 kg/box" if any(w in lower for w in ("box", "boxes", "pack", "packs", "plate", "plates", "meal")) else "kg"

        lines = [
            f"**Extracted Donation Record (`{batch.batch_id}`):**",
            f"- **Food Item:** {batch.food_name} (`{batch.food_category}`)",
            f"- **Quantity:** {batch.quantity_kg:.1f} kg ({unit_note})",
            f"- **Dietary Category:** `{batch.dietary_type}`",
            f"- **Preparation Time:** {batch.cooked_or_packed_at.strftime('%H:%M') if prep_known else 'Not specified (assumed estimate — verify)'}",
            f"- **Storage Condition:** `{batch.storage_condition}`" + ("" if storage_known else " *(assumed ambient — unconfirmed)*"),
            f"- **Pickup Window:** {batch.earliest_pickup.strftime('%H:%M')} – {batch.pickup_deadline.strftime('%H:%M')}",
            f"- **Urgency Level:** **{urgency_label}** (weight `{batch.spoilage_urgency_weight:.2f}/3.0`, shelf life `{batch.safe_shelf_life_hours:.1f} hrs`)",
            f"- **Location:** {'Mentioned in text' if location_known else f'Defaulted to {default_donor.name if default_donor else donor_id} (please confirm exact pickup address)'}",
            f"- **Handling Advisory:** {batch.handling_advisory}",
        ]
        if registered_now:
            lines.append(f"\n**Pool Status:** Validated and added to the live surplus pool (`{len(ctx.batches)}` total batches).")
        elif already_added:
            lines.append("\n**Pool Status:** Already present in the live surplus pool (duplicate prevented).")
        else:
            lines.append("\n**Pool Status:** Held pending missing quantity/deadline details before registration.")

        if missing_fields:
            lines.append("\n**Follow-up Questions Needed:**")
            for mf in missing_fields:
                lines.append(f"- Please confirm **{mf}**.")

        grounded = "\n".join(lines)
        reply, used_llm, badge = self._polish_with_llm_if_configured(text, grounded)
        if not intake.used_fallback:
            used_llm = True
            badge = f"Live Gemini Intake ({intake.provider})"

        status = "Needs Information" if missing_fields else "Completed"
        return AgentResponse(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            reply=reply,
            status=status,
            used_live_llm=used_llm,
            mode_badge=badge,
            structured_data={
                "batch": batch.model_dump(mode="json"),
                "registered_in_pool": registered_now,
                "duplicate_skipped": already_added,
                "missing_fields": missing_fields,
            },
            missing_fields=missing_fields,
            participating_agents=[self.agent_name],
            activity_entries=[
                AgentActivityEntry(
                    agent_id=self.agent_id,
                    agent_name=self.agent_name,
                    status=status,
                    action="extract_donation",
                    summary=f"Extracted {batch.quantity_kg:.1f} kg {batch.food_name} ({batch.dietary_type}); urgency {batch.spoilage_urgency_weight:.2f}/3.0.",
                )
            ],
        )
