"""Tests for the 6-agent AI Agents Hub and the required Hackathon Demo Test."""

from __future__ import annotations

from agents import AgentManager, PlatformContext
from src.data import generate_seed_dataset

DEMO_DONATION = "I have 40 vegetarian meal boxes prepared at 5 PM. They are available for pickup before 8 PM."


def _build_ctx() -> PlatformContext:
    dataset = generate_seed_dataset(seed=42)
    return PlatformContext(
        reference_time=dataset.reference_time,
        donors=dataset.donors,
        batches=list(dataset.batches),
        ngos=dataset.ngos,
        vehicles=dataset.vehicles,
    )


def test_all_six_agents_demo_scenario_and_histories() -> None:
    manager = AgentManager()
    state: dict = {}
    AgentManager.init_state(state)
    ctx = _build_ctx()

    # 1. Donor AI extracts the 40 vegetarian meal boxes donation
    d_res = manager.run_turn("donor_ai", DEMO_DONATION, ctx, state)
    assert d_res.agent_id == "donor_ai"
    assert d_res.structured_data["batch"]["quantity_kg"] == 16.0  # 40 * 0.4 kg
    assert d_res.structured_data["batch"]["dietary_type"] == "veg"
    assert "storage condition" in " ".join(d_res.missing_fields)

    # 2. NGO AI explains what requirements are needed
    n_res = manager.run_turn("ngo_ai", "What requirements do you need from an NGO?", ctx, state)
    assert n_res.status == "Completed"
    assert "Beneficiary Count" in n_res.reply

    # 3. Matching AI explains matching criteria & runs real OR-Tools MILP
    m_res = manager.run_turn("matching_ai", "Explain matching criteria and run matching.", ctx, state)
    assert m_res.status == "Completed"
    assert m_res.structured_data["solver_status"] in ("OPTIMAL", "FEASIBLE")
    assert m_res.structured_data["total_matched_kg"] > 0

    # 4. Volunteer AI explains pickup workflow & runs real OR-Tools VRPTW
    v_res = manager.run_turn("volunteer_ai", "Explain the pickup workflow and show routes.", ctx, state)
    assert v_res.status == "Completed"
    assert v_res.structured_data["total_routed_kg"] > 0

    # 5. Safety AI identifies missing verification details (unknown storage from demo donation)
    s_res = manager.run_turn("impact_safety_ai", "Check food safety and impact.", ctx, state)
    assert s_res.structured_data["human_verification_count"] >= 1
    assert "Human Verification Required" in s_res.reply

    # 6. Master AI Coordinator coordinates all 5 agents cleanly on the sample donation
    ctx2 = _build_ctx()
    coord_res = manager.run_turn("master_coordinator", DEMO_DONATION, ctx2, state)
    assert coord_res.agent_id == "master_coordinator"
    for expected in ("Donor AI", "NGO AI", "Smart Matching AI", "Volunteer & Route AI", "Food Safety & Impact AI"):
        assert expected in coord_res.participating_agents
    assert "Human Approval Gate" in coord_res.reply

    # Separate histories & activity panel populated
    assert len(state["agent_histories"]["donor_ai"]) == 2
    assert len(state["agent_histories"]["master_coordinator"]) == 2
    assert len(state["agent_activity_log"]) >= 6
