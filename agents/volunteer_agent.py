"""Agent 4: Volunteer & Route AI Assistant — wraps real OR-Tools VRPTW routing engine."""

from __future__ import annotations

from agents.base import AgentActivityEntry, AgentResponse, BaseAgent, PlatformContext
from prompts.volunteer_prompt import VOLUNTEER_SYSTEM_PROMPT
from src.solver.router import optimize_routes


class VolunteerAgent(BaseAgent):
    agent_id = "volunteer_ai"
    agent_name = "Volunteer & Route AI"
    role_title = "VRPTW Pickup & Delivery Coordinator"
    description = (
        "Coordinates volunteer vehicles using OR-Tools PDPTW/VRPTW routes, real ETAs, "
        "payload limits, pickup-before-delivery precedence, and food-handling guidance."
    )
    system_prompt = VOLUNTEER_SYSTEM_PROMPT
    example_prompts = [
        "Explain the volunteer pickup workflow and show optimized routes.",
        "Which vehicles are available and what are their payloads?",
        "Highlight urgent deliveries and transport handling instructions.",
    ]

    def respond(self, user_message: str, ctx: PlatformContext) -> AgentResponse:
        if ctx.match_result is None or not ctx.match_result.allocations:
            fleet_summary = ", ".join(f"{v.name} ({v.max_payload_kg:.0f} kg)" for v in ctx.vehicles)
            grounded = (
                "**Volunteer Pickup & Delivery Workflow:**\n"
                "1. Confirm donor pickup window, food handling instructions, and vehicle payload capacity.\n"
                "2. Run OR-Tools MILP matching first to obtain confirmed donor–NGO allocations.\n"
                "3. Run OR-Tools PDPTW/VRPTW so every pickup precedes its drop-off on the same vehicle within shift & expiry limits.\n\n"
                f"**Available Fleet (`{len(ctx.vehicles)}` vehicles):** {fleet_summary or 'None'}\n"
                "*No confirmed routes exist yet because matching has not produced allocations.*"
            )
            reply, used_llm, badge = self._polish_with_llm_if_configured(user_message, grounded)
            return AgentResponse(
                agent_id=self.agent_id,
                agent_name=self.agent_name,
                reply=reply,
                status="Needs Information",
                used_live_llm=used_llm,
                mode_badge=badge,
                structured_data={"vehicle_count": len(ctx.vehicles), "routed_kg": 0.0},
                participating_agents=[self.agent_name],
                activity_entries=[
                    AgentActivityEntry(
                        agent_id=self.agent_id,
                        agent_name=self.agent_name,
                        status="Needs Information",
                        action="await_match_allocations",
                        summary="Explained pickup workflow; awaiting confirmed allocations for VRPTW routing.",
                    )
                ],
            )

        route_res = optimize_routes(
            allocations=ctx.match_result.allocations,
            donors=ctx.donors,
            ngos=ctx.ngos,
            vehicles=ctx.vehicles,
            urban_speed_kmh=ctx.urban_speed_kmh,
        )
        ctx.route_result = route_res

        lines = [
            f"**Volunteer Pickup & Delivery Plan (OR-Tools VRPTW `{route_res.status}`, {route_res.solve_time_ms:.1f} ms):**",
            f"- **Dispatched Vehicles:** `{len(route_res.routes)}` / `{len(ctx.vehicles)}` | **Total Distance:** `{route_res.total_distance_km:.2f} km` | **Planned Routed Food:** `{route_res.total_routed_kg:.1f} kg`",
            "- **Workflow Rules:** Same vehicle visits Donor Pickup strictly before NGO Drop-off; 10 min loading buffer per stop; payload & expiry ceilings enforced.",
        ]

        for r in route_res.routes:
            stop_seq = " → ".join(
                f"#{s.sequence} {s.node_type.upper()}:{s.name} ({s.eta.strftime('%H:%M')})"
                for s in r.stops
                if s.node_type != "depot"
            )
            lines.append(
                f"\n- **{r.vehicle_name}** (Driver: {r.driver_name} | {r.total_delivered_kg:.1f} kg | "
                f"{r.total_distance_km:.2f} km | {r.total_duration_min:.0f} min | Peak Load {r.peak_load_kg:.1f} kg):\n"
                f"  {stop_seq}"
            )

        if route_res.dropped_allocations:
            lines.append("\n**Dropped / Unroutable Stops:**")
            for d in route_res.dropped_allocations:
                lines.append(f"- `{d.allocation_id}` ({d.allocated_kg:.1f} kg {d.food_name}): {d.reason}")

        lines.append("\n*Note: Deliveries remain in `planned / assigned` status until volunteers confirm pickup & drop-off.*")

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
                "routing_status": route_res.status,
                "active_vehicles": len(route_res.routes),
                "total_distance_km": route_res.total_distance_km,
                "total_routed_kg": route_res.total_routed_kg,
                "dropped_count": len(route_res.dropped_allocations),
            },
            participating_agents=[self.agent_name],
            activity_entries=[
                AgentActivityEntry(
                    agent_id=self.agent_id,
                    agent_name=self.agent_name,
                    status="Completed",
                    action="optimize_vrptw_routes",
                    summary=f"Generated {len(route_res.routes)} vehicle routes ({route_res.total_routed_kg:.1f} kg, {route_res.total_distance_km:.2f} km).",
                )
            ],
        )
