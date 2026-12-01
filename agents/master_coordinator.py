"""Agent 6: Master AI Coordinator — orchestrates all five specialised agents & real solvers."""

from __future__ import annotations

import re

from agents.base import AgentActivityEntry, AgentResponse, BaseAgent, PlatformContext
from agents.donor_agent import DonorAgent
from agents.impact_safety_agent import ImpactSafetyAgent
from agents.matching_agent import MatchingAgent
from agents.ngo_agent import NGOAgent
from agents.volunteer_agent import VolunteerAgent
from prompts.master_prompt import MASTER_SYSTEM_PROMPT


class MasterCoordinatorAgent(BaseAgent):
    agent_id = "master_coordinator"
    agent_name = "Master AI Coordinator"
    role_title = "Central Multi-Agent Orchestrator"
    description = (
        "Routes requests across Donor AI, NGO AI, Smart Matching AI, Volunteer & Route AI, "
        "and Food Safety & Impact AI; synthesizes real solver results and human-approval gates."
    )
    system_prompt = MASTER_SYSTEM_PROMPT
    example_prompts = [
        "I have 40 vegetarian meal boxes prepared at 5 PM. They are available for pickup before 8 PM.",
        "Find NGOs for my available food and optimize delivery routes.",
        "Which donations are most urgent or at risk of expiry?",
        "Generate today's coordinated food safety & impact report.",
    ]

    def __init__(
        self,
        donor_agent: DonorAgent,
        ngo_agent: NGOAgent,
        matching_agent: MatchingAgent,
        volunteer_agent: VolunteerAgent,
        safety_agent: ImpactSafetyAgent,
    ) -> None:
        self.donor_agent = donor_agent
        self.ngo_agent = ngo_agent
        self.matching_agent = matching_agent
        self.volunteer_agent = volunteer_agent
        self.safety_agent = safety_agent

    def respond(self, user_message: str, ctx: PlatformContext) -> AgentResponse:
        text = user_message.strip()
        lower = text.lower()

        is_donation = bool(
            re.search(r"\b(donate|available|left\s*over|leftover|surplus|meal boxes|prepared|cooked|kg\s+of|pulao|biryani|bread)\b", lower)
            and re.search(r"\d+", lower)
        )
        is_ngo = bool(re.search(r"\b(ngo|shelter|orphanage|beneficiaries|feeding\s+\d+)\b", lower) and not is_donation)
        is_route_or_volunteer = any(k in lower for k in ("route", "volunteer", "driver", "vehicle", "pickup", "eta", "dispatch"))
        is_match = any(k in lower for k in ("match", "find ngo", "allocate", "unallocated", "unmatched", "why this ngo"))
        is_safety_or_impact = any(
            k in lower
            for k in ("safety", "expiry", "expire", "urgent", "impact", "report", "rescued", "meals", "co2", "verify")
        )

        activities: list[AgentActivityEntry] = []
        participating: list[str] = [self.agent_name]
        sections: list[str] = []
        missing_all: list[str] = []
        used_llm_any = False

        # Full end-to-end donation -> NGO -> matching -> volunteer -> safety coordination
        if is_donation:
            d_res = self.donor_agent.respond(text, ctx)
            participating.append(self.donor_agent.agent_name)
            activities.extend(d_res.activity_entries)
            missing_all.extend(d_res.missing_fields)
            used_llm_any = used_llm_any or d_res.used_live_llm
            sections.append(f"### 1. Donor AI Extraction\n{d_res.reply}")

            n_res = self.ngo_agent.respond("Show current NGOs and requirements", ctx)
            participating.append(self.ngo_agent.agent_name)
            activities.extend(n_res.activity_entries)
            sections.append(
                f"### 2. NGO Demand Pool Check\nChecked `{len(ctx.ngos)}` NGOs (total capacity `{sum(n.capacity_kg for n in ctx.ngos):.0f} kg`)."
            )

            m_res = self.matching_agent.respond("Run OR-Tools MILP matching with new donation", ctx)
            participating.append(self.matching_agent.agent_name)
            activities.extend(m_res.activity_entries)
            sections.append(
                f"### 3. Smart Matching AI (OR-Tools MILP)\n"
                f"Status `{m_res.structured_data.get('solver_status')}` — "
                f"`{m_res.structured_data.get('allocation_count')}` proposed matches "
                f"(`{m_res.structured_data.get('total_matched_kg', 0.0):.1f} kg`). *Requires human approval before final dispatch.*"
            )

            v_res = self.volunteer_agent.respond("Prepare VRPTW pickup plan for proposed matches", ctx)
            participating.append(self.volunteer_agent.agent_name)
            activities.extend(v_res.activity_entries)
            sections.append(
                f"### 4. Volunteer & Route AI (OR-Tools VRPTW)\n"
                f"Status `{v_res.structured_data.get('routing_status', 'PENDING')}` — "
                f"`{v_res.structured_data.get('active_vehicles', 0)}` vehicles planned, "
                f"`{v_res.structured_data.get('total_distance_km', 0.0):.2f} km` total route distance."
            )

            s_res = self.safety_agent.respond("Audit food safety & impact", ctx)
            participating.append(self.safety_agent.agent_name)
            activities.extend(s_res.activity_entries)
            sections.append(
                f"### 5. Food Safety & Impact AI Audit\n"
                f"Flagged `{s_res.structured_data.get('human_verification_count', 0)}` batches for human safety verification; "
                f"near-expiry lots: `{s_res.structured_data.get('near_expiry_count', 0)}`."
            )
        else:
            if is_ngo:
                n_res = self.ngo_agent.respond(text, ctx)
                participating.append(self.ngo_agent.agent_name)
                activities.extend(n_res.activity_entries)
                missing_all.extend(n_res.missing_fields)
                sections.append(f"### NGO AI\n{n_res.reply}")

            if is_match or is_route_or_volunteer or not (is_ngo or is_safety_or_impact):
                m_res = self.matching_agent.respond(text, ctx)
                participating.append(self.matching_agent.agent_name)
                activities.extend(m_res.activity_entries)
                sections.append(f"### Smart Matching AI\n{m_res.reply}")

            if is_route_or_volunteer or not (is_ngo or is_match or is_safety_or_impact):
                v_res = self.volunteer_agent.respond(text, ctx)
                participating.append(self.volunteer_agent.agent_name)
                activities.extend(v_res.activity_entries)
                sections.append(f"### Volunteer & Route AI\n{v_res.reply}")

            if is_safety_or_impact or not (is_ngo or is_match or is_route_or_volunteer):
                s_res = self.safety_agent.respond(text, ctx)
                participating.append(self.safety_agent.agent_name)
                activities.extend(s_res.activity_entries)
                sections.append(f"### Food Safety & Impact AI\n{s_res.reply}")

        coord_entry = AgentActivityEntry(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            status="Completed",
            action="coordinate_workflow",
            summary=f"Coordinated {', '.join(participating[1:]) or 'platform data'} cleanly.",
        )
        activities.append(coord_entry)

        header = (
            f"**Coordinated Multi-Agent Summary** *(Agents Activated: {', '.join(participating)})*\n\n"
        )
        footer = (
            "\n\n---\n**Human Approval Gate:** Proposed donor–NGO matches and safety-flagged batches require operator review in **Matching** / **Safety** before physical dispatch is confirmed."
        )
        grounded = header + "\n\n".join(sections) + footer
        reply, used_llm, badge = self._polish_with_llm_if_configured(text, grounded)
        used_llm = used_llm or used_llm_any

        return AgentResponse(
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            reply=reply,
            status="Needs Information" if missing_all else "Completed",
            used_live_llm=used_llm,
            mode_badge=badge,
            structured_data={
                "participating_agents": participating,
                "missing_fields": missing_all,
                "batches_in_pool": len(ctx.batches),
                "matched_kg": ctx.match_result.total_matched_kg if ctx.match_result else 0.0,
                "routed_kg": ctx.route_result.total_routed_kg if ctx.route_result else 0.0,
            },
            missing_fields=missing_all,
            participating_agents=participating,
            activity_entries=activities,
        )
