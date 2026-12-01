"""Agent 5: Food Safety & Impact AI Assistant — audits safety gaps and computes verified impact."""

from __future__ import annotations

from datetime import timedelta

from agents.base import AgentActivityEntry, AgentResponse, BaseAgent, PlatformContext
from prompts.impact_safety_prompt import IMPACT_SAFETY_SYSTEM_PROMPT
from src.analytics.impact import compute_impact_metrics


class ImpactSafetyAgent(BaseAgent):
    agent_id = "impact_safety_ai"
    agent_name = "Food Safety & Impact AI"
    role_title = "Safety Auditor & Impact Analyst"
    description = (
        "Audits missing prep times, unknown storage, expiry risks & human verification needs; "
        "tracks donated vs matched vs routed food and calculates meals & CO2e avoided."
    )
    system_prompt = IMPACT_SAFETY_SYSTEM_PROMPT
    example_prompts = [
        "Identify donations with missing safety details or at risk of expiry.",
        "Generate today's food rescue impact and safety report.",
        "How much food have we donated, matched, and planned for rescue?",
    ]

    def respond(self, user_message: str, ctx: PlatformContext) -> AgentResponse:
        ref = ctx.reference_time
        donor_names = {d.donor_id: d.name for d in ctx.donors}

        missing_prep = [b for b in ctx.batches if not b.preparation_time_known]
        unknown_storage = [b for b in ctx.batches if not b.storage_known]
        expired = [b for b in ctx.batches if b.expiry_time <= ref]
        near_expiry = [
            b for b in ctx.batches
            if ref < b.expiry_time <= ref + timedelta(hours=2)
        ]
        needs_human = [
            b for b in ctx.batches
            if b.human_verification_required or not b.preparation_time_known or not b.storage_known
        ]

        donated_kg = round(sum(b.quantity_kg for b in ctx.batches), 1)
        matched_kg = round(ctx.match_result.total_matched_kg, 1) if ctx.match_result else 0.0
        routed_kg = round(ctx.route_result.total_routed_kg, 1) if ctx.route_result else 0.0

        # Compute impact metrics using real solver outputs (never fabricating deliveries)
        metrics = None
        if ctx.match_result is not None:
            dropped_ids = {d.allocation_id for d in ctx.route_result.dropped_allocations} if ctx.route_result else set()
            routes = ctx.route_result.routes if ctx.route_result else None
            metrics = compute_impact_metrics(
                batches=ctx.batches,
                allocations=ctx.match_result.allocations,
                routes=routes,
                dropped_allocation_ids=dropped_ids,
                meal_weight_kg=ctx.meal_weight_kg,
                co2e_factor_per_kg=ctx.co2e_factor_per_kg,
            )
            ctx.impact_metrics = metrics

        lines = [
            "**Food Safety Monitoring Audit *(Human Verification Required — AI Never Certifies Safety)*:**",
            f"- **Missing Preparation Time:** `{len(missing_prep)}` batches"
            + (f" ({', '.join(b.batch_id for b in missing_prep[:4])})" if missing_prep else ""),
            f"- **Unknown Storage Condition:** `{len(unknown_storage)}` batches"
            + (f" ({', '.join(b.batch_id for b in unknown_storage[:4])})" if unknown_storage else ""),
            f"- **Already Expired:** `{len(expired)}` batches",
            f"- **Near Expiry (< 2 hrs remaining):** `{len(near_expiry)}` batches",
            f"- **Flagged for Human Safety Check:** `{len(needs_human)}` batches",
        ]
        for b in needs_human[:3]:
            dname = donor_names.get(b.donor_id, b.donor_id)
            lines.append(
                f"  - ⚠️ `{b.batch_id}` ({b.food_name} @ {dname}): "
                f"prep_known={b.preparation_time_known}, storage_known={b.storage_known}, expires {b.expiry_time.strftime('%H:%M')}"
            )

        lines.extend(
            [
                "",
                "**Food Rescue Pipeline Accounting (Separated by Stage):**",
                f"- **Donated / Registered:** `{donated_kg:.1f} kg` across `{len(ctx.batches)}` batches",
                f"- **Matched (MILP Proposed):** `{matched_kg:.1f} kg`",
                f"- **Planned for Pickup/Delivery (VRPTW Routed):** `{routed_kg:.1f} kg` *(awaiting physical delivery confirmation)*",
            ]
        )
        if metrics:
            lines.extend(
                [
                    f"- **Estimated Meals (from planned/matched rescue @ {ctx.meal_weight_kg} kg/meal):** `{metrics.estimated_meals_served:,}` meals",
                    f"- **Estimated CO2e Avoided (@ {ctx.co2e_factor_per_kg}x IPCC/FAO factor):** `{metrics.co2e_avoided_kg:.1f} kg CO2e`",
                ]
            )
        else:
            lines.append("- **Meals & CO2e Estimate:** Run matching/routing first to compute verified rescue impact.")

        grounded = "\n".join(lines)
        reply, used_llm, badge = self._polish_with_llm_if_configured(user_message, grounded)

        status = "Needs Information" if needs_human else "Completed"
        return AgentResponse(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            reply=reply,
            status=status,
            used_live_llm=used_llm,
            mode_badge=badge,
            structured_data={
                "donated_kg": donated_kg,
                "matched_kg": matched_kg,
                "routed_kg": routed_kg,
                "expired_count": len(expired),
                "near_expiry_count": len(near_expiry),
                "human_verification_count": len(needs_human),
            },
            participating_agents=[self.agent_name],
            activity_entries=[
                AgentActivityEntry(
                    agent_id=self.agent_id,
                    agent_name=self.agent_name,
                    status=status,
                    action="audit_safety_and_impact",
                    summary=f"Audited {len(ctx.batches)} batches ({len(needs_human)} need human safety check, {len(near_expiry)} near expiry).",
                )
            ],
        )
