"""AI Agents Hub UI: 6 specialised chatbots with native st.chat_message, st.chat_input & activity panel."""

from __future__ import annotations

import streamlit as st

from agents import AgentManager, PlatformContext
from src.analytics import ImpactLedger, compute_impact_metrics

_STATUS_STYLE = {
    "Idle": ("#E5E7EB", "#374151"),
    "Processing": ("#FEF3C7", "#92400E"),
    "Completed": ("#DCFCE7", "#166534"),
    "Needs Information": ("#FFEDD5", "#9A3412"),
    "Error": ("#FEE2E2", "#991B1B"),
}


def _status_badge_html(status: str) -> str:
    bg, fg = _STATUS_STYLE.get(status, ("#E5E7EB", "#374151"))
    return (
        f'<span style="background:{bg};color:{fg};padding:2px 9px;border-radius:999px;'
        f'font-size:0.74rem;font-weight:700;">{status}</span>'
    )


def render_agents_hub_tab(
    ledger: ImpactLedger,
    max_travel_km: float,
    alpha: float,
    min_batch_kg: float,
    urban_speed_kmh: float,
    fleet_size: int,
) -> None:
    st.subheader("🤖 AI Agents Hub & Master AI Coordinator")
    st.caption(
        "Six specialised food-rescue agents collaborating over real OR-Tools optimization & live data. "
        "Runs live Gemini when `GEMINI_API_KEY` is configured, or transparent local demo fallback otherwise."
    )

    manager = AgentManager()
    AgentManager.init_state(st.session_state)
    st.session_state.setdefault("active_agent_id", "master_coordinator")
    st.session_state.setdefault("ngo_requirements", [])

    items = manager.list_agents()
    master_item = items[0]
    specialist_items = items[1:]

    # 1. Prominent Master AI Coordinator card
    m_status = st.session_state["agent_statuses"].get(master_item.agent.agent_id, "Idle")
    m_act = st.session_state["agent_last_activity"].get(master_item.agent.agent_id, "Ready")
    st.markdown(
        f"""
        <div style="background:linear-gradient(135deg,#14532D 0%,#1B6B45 100%);color:#FFFDF7;
                    border-radius:14px;padding:1rem 1.25rem;margin-bottom:0.75rem;
                    border:1.5px solid rgba(253,230,138,0.45);box-shadow:0 4px 14px rgba(20,83,45,0.22);">
            <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
                <div>
                    <span style="font-size:1.25rem;font-weight:800;">{master_item.icon} {master_item.agent.agent_name}</span>
                    <span style="margin-left:0.5rem;font-size:0.85rem;color:#D1FAE5;">&bull; {master_item.agent.role_title}</span>
                </div>
                {_status_badge_html(m_status)}
            </div>
            <div style="font-size:0.88rem;color:#ECFDF5;margin-top:0.35rem;">{master_item.agent.description}</div>
            <div style="font-size:0.78rem;color:#FDE68A;margin-top:0.4rem;">Recent: {m_act}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("🧠 Open Master AI Coordinator Chat", width="stretch", type="primary"):
        st.session_state["active_agent_id"] = master_item.agent.agent_id

    # 2. Five Specialist Agent Cards
    cols = st.columns(5)
    for col, item in zip(cols, specialist_items):
        aid = item.agent.agent_id
        status = st.session_state["agent_statuses"].get(aid, "Idle")
        last_act = st.session_state["agent_last_activity"].get(aid, "Ready")
        is_selected = st.session_state["active_agent_id"] == aid
        border = f"2px solid {item.accent_color}" if is_selected else "1px solid rgba(20,83,45,0.22)"
        with col:
            st.markdown(
                f"""
                <div style="background:#FFFDF8;border:{border};border-radius:12px;padding:0.75rem;min-height:175px;">
                    <div style="display:flex;justify-content:space-between;align-items:center;gap:0.25rem;">
                        <strong style="font-size:0.92rem;color:#14532D;">{item.icon} {item.agent.agent_name}</strong>
                    </div>
                    <div style="margin:0.3rem 0;">{_status_badge_html(status)}</div>
                    <div style="font-size:0.76rem;color:#374151;line-height:1.35;">{item.agent.description[:95]}...</div>
                    <div style="font-size:0.72rem;color:#7C2D12;margin-top:0.4rem;"><em>{last_act[:55]}</em></div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            if st.button(f"Open Chat", key=f"open_{aid}", width="stretch"):
                st.session_state["active_agent_id"] = aid

    st.divider()

    # 3. Active Chat Workspace (left) + Agent Activity Panel (right)
    active_id = st.session_state["active_agent_id"]
    active_item = manager.registry[active_id]
    active_agent = active_item.agent

    chat_col, activity_col = st.columns([1.85, 1.0])

    with chat_col:
        h1, h2 = st.columns([3.2, 1.0])
        h1.markdown(f"### {active_item.icon} {active_agent.agent_name} — *{active_agent.role_title}*")
        if h2.button("🔄 Reset Chat", key=f"reset_{active_id}", width="stretch"):
            AgentManager.reset_conversation(active_id, st.session_state)
            st.rerun()

        # Quick suggested prompts
        st.caption("Quick Demo Prompts:")
        q_cols = st.columns(len(active_agent.example_prompts))
        triggered_prompt: str | None = None
        for idx, (qcol, ex) in enumerate(zip(q_cols, active_agent.example_prompts)):
            short = ex if len(ex) <= 46 else ex[:43] + "..."
            if qcol.button(short, key=f"ex_{active_id}_{idx}", width="stretch"):
                triggered_prompt = ex

        # Isolated conversation history via native st.chat_message
        history = st.session_state["agent_histories"][active_id]
        if not history:
            with st.chat_message("assistant"):
                st.markdown(
                    f"Hello! I am **{active_agent.agent_name}** (*{active_agent.role_title}*). "
                    f"Click a quick demo prompt above or type your message below."
                )
        for msg in history:
            with st.chat_message(msg.role):
                if msg.mode_label:
                    st.caption(f"Mode: {msg.mode_label}")
                st.markdown(msg.content)

        user_typed = st.chat_input(
            f"Message {active_agent.agent_name}...",
            key=f"chat_input_{active_id}",
        )
        prompt_to_run = triggered_prompt or user_typed

        if prompt_to_run:
            ctx = PlatformContext(
                reference_time=st.session_state["reference_time"],
                donors=st.session_state["donors"],
                batches=st.session_state["batches"],
                ngos=st.session_state["ngos"],
                ngo_requirements=st.session_state["ngo_requirements"],
                vehicles=st.session_state["vehicles"][:fleet_size],
                match_result=st.session_state.get("match_result"),
                route_result=st.session_state.get("route_result"),
                impact_metrics=st.session_state.get("current_impact"),
                max_travel_km=max_travel_km,
                distance_penalty_alpha=alpha,
                min_viable_batch_kg=min_batch_kg,
                urban_speed_kmh=urban_speed_kmh,
            )
            with st.spinner(f"{active_agent.agent_name} is processing..."):
                res = manager.run_turn(active_id, prompt_to_run, ctx, st.session_state)

            # Sync real updates back to existing app session_state
            st.session_state["batches"] = ctx.batches
            st.session_state["ngos"] = ctx.ngos
            st.session_state["ngo_requirements"] = ctx.ngo_requirements
            if ctx.match_result is not None:
                st.session_state["match_result"] = ctx.match_result
            if ctx.route_result is not None:
                st.session_state["route_result"] = ctx.route_result
            if ctx.match_result is not None:
                dropped_ids = (
                    {d.allocation_id for d in ctx.route_result.dropped_allocations}
                    if ctx.route_result
                    else set()
                )
                impact = compute_impact_metrics(
                    batches=ctx.batches,
                    allocations=ctx.match_result.allocations,
                    routes=ctx.route_result.routes if ctx.route_result else None,
                    dropped_allocation_ids=dropped_ids,
                )
                st.session_state["current_impact"] = impact
                ledger.record_run(impact)

            if res.participating_agents:
                st.toast(f"Activated: {', '.join(res.participating_agents)}", icon="🤖")
            st.rerun()

        last_struct = st.session_state["agent_last_structured"].get(active_id)
        if last_struct:
            with st.expander("Structured Output Inspector (JSON)", expanded=False):
                st.json(last_struct)

    with activity_col:
        st.markdown("### 📋 Agent Activity Panel")
        st.caption("Live trace showing which agents participated and what each step completed.")
        logs = st.session_state.get("agent_activity_log", [])
        if not logs:
            st.info("No agent workflow steps recorded yet. Send a message to any agent or the Master Coordinator.")
        else:
            for entry in logs[:15]:
                st.markdown(
                    f"""
                    <div style="background:#FFFDF8;border-left:4px solid #14532D;border-radius:8px;
                                padding:0.55rem 0.7rem;margin-bottom:0.45rem;
                                border-top:1px solid rgba(20,83,45,0.12);
                                border-right:1px solid rgba(20,83,45,0.12);
                                border-bottom:1px solid rgba(20,83,45,0.12);">
                        <div style="display:flex;justify-content:space-between;align-items:center;">
                            <strong style="font-size:0.84rem;color:#14532D;">{entry.agent_name}</strong>
                            {_status_badge_html(entry.status)}
                        </div>
                        <div style="font-size:0.78rem;color:#1F2937;margin-top:0.2rem;">{entry.summary}</div>
                        <div style="font-size:0.7rem;color:#6B7280;margin-top:0.15rem;">{entry.timestamp.strftime('%H:%M:%S')} &bull; {entry.action}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
