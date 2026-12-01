"""Agent Manager — registry, isolated conversation histories, statuses, and activity feed."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

from agents.base import AgentActivityEntry, AgentResponse, AgentStatus, BaseAgent, ChatMessage, PlatformContext
from agents.donor_agent import DonorAgent
from agents.impact_safety_agent import ImpactSafetyAgent
from agents.matching_agent import MatchingAgent
from agents.master_coordinator import MasterCoordinatorAgent
from agents.ngo_agent import NGOAgent
from agents.volunteer_agent import VolunteerAgent


@dataclass
class AgentRegistryItem:
    agent: BaseAgent
    icon: str
    accent_color: str
    is_master: bool = False


class AgentManager:
    """Manages all six specialised agents with separate histories, statuses, and activity log."""

    def __init__(self) -> None:
        self.donor_agent = DonorAgent()
        self.ngo_agent = NGOAgent()
        self.matching_agent = MatchingAgent()
        self.volunteer_agent = VolunteerAgent()
        self.safety_agent = ImpactSafetyAgent()
        self.master_agent = MasterCoordinatorAgent(
            donor_agent=self.donor_agent,
            ngo_agent=self.ngo_agent,
            matching_agent=self.matching_agent,
            volunteer_agent=self.volunteer_agent,
            safety_agent=self.safety_agent,
        )

        self.registry: Dict[str, AgentRegistryItem] = {
            self.master_agent.agent_id: AgentRegistryItem(self.master_agent, "🧠", "#14532D", is_master=True),
            self.donor_agent.agent_id: AgentRegistryItem(self.donor_agent, "🍱", "#B45309"),
            self.ngo_agent.agent_id: AgentRegistryItem(self.ngo_agent, "🏠", "#1B6B45"),
            self.matching_agent.agent_id: AgentRegistryItem(self.matching_agent, "⚖️", "#0F766E"),
            self.volunteer_agent.agent_id: AgentRegistryItem(self.volunteer_agent, "🚚", "#C2410C"),
            self.safety_agent.agent_id: AgentRegistryItem(self.safety_agent, "🛡️", "#7C2D12"),
        }

    def list_agents(self) -> list[AgentRegistryItem]:
        return list(self.registry.values())

    def get_agent(self, agent_id: str) -> BaseAgent:
        return self.registry[agent_id].agent

    @staticmethod
    def init_state(session_state: dict) -> None:
        if "agent_histories" not in session_state:
            session_state["agent_histories"] = {
                aid: []
                for aid in (
                    "master_coordinator",
                    "donor_ai",
                    "ngo_ai",
                    "matching_ai",
                    "volunteer_ai",
                    "impact_safety_ai",
                )
            }
        if "agent_statuses" not in session_state:
            session_state["agent_statuses"] = {aid: "Idle" for aid in session_state["agent_histories"]}
        if "agent_last_activity" not in session_state:
            session_state["agent_last_activity"] = {aid: "Ready for queries" for aid in session_state["agent_histories"]}
        if "agent_activity_log" not in session_state:
            session_state["agent_activity_log"] = []
        if "agent_last_structured" not in session_state:
            session_state["agent_last_structured"] = {}

    def run_turn(
        self,
        agent_id: str,
        user_message: str,
        ctx: PlatformContext,
        session_state: dict,
    ) -> AgentResponse:
        self.init_state(session_state)
        agent = self.get_agent(agent_id)
        session_state["agent_statuses"][agent_id] = "Processing"

        session_state["agent_histories"][agent_id].append(
            ChatMessage(role="user", content=user_message)
        )

        try:
            res = agent.respond(user_message, ctx)
            session_state["agent_statuses"][agent_id] = res.status
            session_state["agent_last_structured"][agent_id] = res.structured_data
            session_state["agent_histories"][agent_id].append(
                ChatMessage(
                    role="assistant",
                    content=res.reply,
                    mode_label=res.mode_badge,
                    structured_data=res.structured_data,
                )
            )
            for act in res.activity_entries:
                session_state["agent_statuses"][act.agent_id] = act.status
                session_state["agent_last_activity"][act.agent_id] = act.summary
                session_state["agent_activity_log"].insert(0, act)
            session_state["agent_activity_log"] = session_state["agent_activity_log"][:60]
            return res
        except Exception as exc:
            err_msg = f"Agent error ({type(exc).__name__}): {exc}"
            session_state["agent_statuses"][agent_id] = "Error"
            session_state["agent_last_activity"][agent_id] = err_msg
            act = AgentActivityEntry(
                agent_id=agent_id,
                agent_name=agent.agent_name,
                status="Error",
                action="error",
                summary=err_msg,
            )
            session_state["agent_activity_log"].insert(0, act)
            res = AgentResponse(
                agent_id=agent_id,
                agent_name=agent.agent_name,
                reply=err_msg,
                status="Error",
                mode_badge="Error Handler",
                activity_entries=[act],
            )
            session_state["agent_histories"][agent_id].append(
                ChatMessage(role="assistant", content=err_msg, mode_label="Error")
            )
            return res

    @staticmethod
    def reset_conversation(agent_id: str, session_state: dict) -> None:
        AgentManager.init_state(session_state)
        session_state["agent_histories"][agent_id] = []
        session_state["agent_statuses"][agent_id] = "Idle"
        session_state["agent_last_activity"][agent_id] = "Conversation reset"
        session_state["agent_last_structured"].pop(agent_id, None)
