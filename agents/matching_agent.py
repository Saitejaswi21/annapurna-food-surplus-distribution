"""Agent 3: Smart Matching AI Assistant — wraps real OR-Tools MILP matching with explainable rationale."""

from __future__ import annotations

from agents.base import AgentActivityEntry, AgentResponse, BaseAgent, PlatformContext
from prompts.matching_prompt import MATCHING_SYSTEM_PROMPT
from src.solver.matcher import solve_matching


class MatchingAgent(BaseAgent):
    agent_id = "matching_ai"
    agent_name = "Smart Matching AI"
    role_title = "OR-Tools MILP Match Explainer"
    description = (
        "Runs the deterministic OR-Tools MILP optimizer, explains why matches are recommended, "
        "prioritizes perishable batches, and diagnoses unmatched surplus."
    )
    system_prompt = MATCHING_SYSTEM_PROMPT
    example_prompts = [
        "Explain the matching criteria and run OR-Tools matching on the live pool.",
        "Find NGOs for my available food and show top urgency matches.",
        "Why is any food currently unmatched?",
    ]

    def respond(self, user_message: str, ctx: PlatformContext) -> AgentResponse:
        if not ctx.batches or not ctx.ngos:
            return AgentResponse(
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                status="Needs Information",
                reply="Cannot run matching because either surplus food batches or NGOs are empty in the live pool.",
                participating_agents=[self.agent_name],
            )

        match_res = solve_matching(
            batches=ctx.batches,
            donors=ctx.donors,
            ngos=ctx.ngos,
            max_travel_km=ctx.max_travel_km,
            distance_penalty_alpha=ctx.distance_penalty_alpha,
            min_viable_batch_kg=ctx.min_viable_batch_kg,
            urban_speed_kmh=ctx.urban_speed_kmh,
            reference_time=ctx.reference_time,
        )
        ctx.match_result = match_res

        lines = [
            "**Matching Criteria Used by OR-Tools MILP (`SCIP/CBC`):**",
            f"- Maximizes urgency-weighted rescue (`w_i ∈ [1.0, 3.0]`) minus travel penalty (`α={ctx.distance_penalty_alpha:.2f} × km`).",
            f"- Hard constraints: Donor supply limit, NGO capacity, minimum viable pickup (`{ctx.min_viable_batch_kg:.1f} kg`), dietary compatibility (`non_veg` blocked from `veg_only` NGOs), max radius (`{ctx.max_travel_km:.1f} km`), and arrival before `min(expiry_time, ngo_close_time)`.",
            "",
            f"**Real Solver Outcome (`{match_res.solver_status}`, {match_res.solve_time_ms:.1f} ms):**",
            f"- **Recommended Allocations:** `{len(match_res.allocations)}` matches totaling **{match_res.total_matched_kg:.1f} / {match_res.total_surplus_kg:.1f} kg** *(pending human confirmation/dispatch unless already approved)*.",
        ]

        sorted_allocs = sorted(match_res.allocations, key=lambda a: (-a.urgency_weight, a.distance_km))
        for a in sorted_allocs[:6]:
            lines.append(
                f"- **{a.allocation_id}:** {a.allocated_kg:.1f} kg `{a.food_name}` ({a.donor_name}) → **{a.ngo_name}** | "
                f"Urgency `{a.urgency_weight:.2f}`, Distance `{a.distance_km:.2f} km` (~`{a.estimated_travel_min:.0f} min`)"
            )
        if len(sorted_allocs) > 6:
            lines.append(f"- *...and {len(sorted_allocs) - 6} additional feasible allocations.*")

        if match_res.unmatched_logs:
            lines.append("\n**Unmatched Surplus & Diagnostic Reasons:**")
            for u in match_res.unmatched_logs[:5]:
                lines.append(f"- `{u.batch_id}` ({u.food_name}, {u.unmatched_kg:.1f} kg unallocated): {'; '.join(u.reasons)}")
        else:
            lines.append("\n**Unmatched Surplus:** None — 100% of feasible surplus matched.")

        grounded = "\n".join(lines)
        reply, used_llm, badge = self._polish_with_llm_if_configured(user_message, grounded)

        return AgentResponse(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            reply=reply,
            status="Completed",
            used_live_llm=used_llm,
            mode_badge=badge,
            structured_data={
                "solver_status": match_res.solver_status,
                "solve_time_ms": match_res.solve_time_ms,
                "total_matched_kg": match_res.total_matched_kg,
                "allocation_count": len(match_res.allocations),
                "unmatched_count": len(match_res.unmatched_logs),
            },
            participating_agents=[self.agent_name],
            activity_entries=[
                AgentActivityEntry(
                    agent_id=self.agent_id,
                    agent_name=self.agent_name,
                    status="Completed",
                    action="solve_milp_matching",
                    summary=f"OR-Tools MILP ({match_res.solver_status}) matched {match_res.total_matched_kg:.1f} kg across {len(match_res.allocations)} pairs.",
                )
            ],
        )
