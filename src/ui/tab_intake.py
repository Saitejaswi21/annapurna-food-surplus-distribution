"""Tab 1: AI Surplus Intake & Shelf-Life Estimator UI."""

from __future__ import annotations

from datetime import datetime, timedelta

import streamlit as st

from src.ai import parse_surplus_alert
from src.models.schemas import DietaryType, Donor, FoodBatch, FoodCategory, StorageCondition

_SAMPLE_ALERTS: dict[str, str] = {
    "🍛 Banquet Surplus (Veg Hot-Held)": (
        "65 kg veg pulao and dal tadka left over from wedding banquet, "
        "cooked at 1 PM, kept warm in chafing dishes, needs pickup before 6 PM"
    ),
    "🍗 Hotel Buffet (Non-Veg Ambient)": (
        "Approx 42 kg chicken biryani and mirchi salan from hotel conference buffet, "
        "kept at room temp 2 hours ago, urgent pickup within 2 hours"
    ),
    "🥖 Bakery & Dry Packs": (
        "110 packs of sealed khichdi meal boxes and whole wheat bread loaves in dry store, "
        "pickup by 8:30 PM"
    ),
}

_CAT_EMOJI = {
    "cooked_meal": "🍛",
    "bakery": "🥖",
    "packaged_dry": "📦",
    "dairy_produce": "🥛",
    "beverages": "🥤",
}


def render_intake_tab(reference_time: datetime) -> None:
    st.subheader("📥 AI Surplus Alert Parser & Shelf-Life Risk Estimator")
    st.caption(
        "Paste an unstructured WhatsApp/SMS alert from a kitchen, banquet, or hostel. "
        "Uses Google Gemini structured JSON extraction when `GEMINI_API_KEY` is set, or the offline food-safety fallback."
    )

    col_samples = st.columns(len(_SAMPLE_ALERTS))
    for col, (label, text) in zip(col_samples, _SAMPLE_ALERTS.items()):
        if col.button(f"Load: {label}", width="stretch"):
            st.session_state["intake_raw_text"] = text

    donors: list[Donor] = st.session_state["donors"]
    donor_options = {f"{d.name} ({d.donor_id})": d.donor_id for d in donors}

    c1, c2, c3 = st.columns([2, 1, 1])
    selected_donor_label = c1.selectbox("Assign to Donor Location", list(donor_options.keys()))
    ambient_temp = c2.slider("Ambient Temp (C)", min_value=15.0, max_value=45.0, value=31.0, step=0.5)
    use_gemini = c3.toggle("Use Gemini API (if key set)", value=True)

    raw_text = st.text_area(
        "Raw Donor Surplus Message",
        key="intake_raw_text",
        height=100,
        placeholder="e.g., 65 kg veg pulao and dal left over from banquet at Sector 17, cooked at 1 PM, kept warm, needs pickup before 6 PM",
    )

    if st.button("✨ Analyze Surplus Alert", type="primary"):
        if not raw_text.strip():
            st.warning("Please enter or load a donor alert message first.")
        else:
            donor_id = donor_options[selected_donor_label]
            result = parse_surplus_alert(
                raw_text=raw_text,
                ambient_temp_c=ambient_temp,
                current_time=reference_time,
                donor_id=donor_id,
                use_gemini=use_gemini,
            )
            st.session_state["pending_intake"] = result

    pending = st.session_state.get("pending_intake")
    if pending is not None:
        batch: FoodBatch = pending.batch
        if pending.used_fallback:
            st.info(f"Parsed via **{pending.provider}**: {' | '.join(pending.warnings)}")
        else:
            st.success(f"Parsed via **{pending.provider}** (structured JSON output).")

        cat_icon = _CAT_EMOJI.get(batch.food_category, "🍲")
        diet_badge = "🌿 Veg" if batch.dietary_type == "veg" else "🍗 Non-Veg"
        stor_badge = {"hot_held": "🔥 Hot-Held", "refrigerated": "❄️ Refrigerated", "ambient": "🌡️ Ambient"}.get(
            batch.storage_condition, batch.storage_condition
        )
        st.caption(f"Detected Profile: {cat_icon} **{batch.food_name}** &bull; {diet_badge} &bull; {stor_badge} &bull; ⏱️ Urgency **{batch.spoilage_urgency_weight:.2f}/3.0**")

        with st.form("review_batch_form"):
            st.markdown("#### 🍲 Review & Edit Extracted Batch")
            f1, f2, f3 = st.columns(3)
            food_name = f1.text_input("Food Name", value=batch.food_name)
            categories: list[FoodCategory] = ["cooked_meal", "bakery", "packaged_dry", "dairy_produce", "beverages"]
            food_category = f2.selectbox(
                "Food Category",
                categories,
                index=categories.index(batch.food_category),
            )
            quantity_kg = f3.number_input("Quantity (kg)", min_value=1.0, max_value=2000.0, value=float(batch.quantity_kg), step=1.0)

            f4, f5, f6 = st.columns(3)
            dietary_opts: list[DietaryType] = ["veg", "non_veg"]
            dietary_type = f4.selectbox("Dietary Type", dietary_opts, index=dietary_opts.index(batch.dietary_type))
            storage_opts: list[StorageCondition] = ["hot_held", "ambient", "refrigerated"]
            storage_condition = f5.selectbox(
                "Storage Condition",
                storage_opts,
                index=storage_opts.index(batch.storage_condition),
            )
            urgency_weight = f6.slider(
                "Spoilage Urgency Weight",
                min_value=1.0,
                max_value=3.0,
                value=float(batch.spoilage_urgency_weight),
                step=0.05,
            )

            f7, f8 = st.columns(2)
            shelf_life_h = f7.number_input(
                "Safe Shelf Life (hours)",
                min_value=1.0,
                max_value=72.0,
                value=float(batch.safe_shelf_life_hours),
                step=0.5,
            )
            handling_advisory = f8.text_input("Volunteer Handling Advisory", value=batch.handling_advisory)

            submitted = st.form_submit_button("✅ Add Batch to Live Pool", type="primary")
            if submitted:
                new_expiry = batch.cooked_or_packed_at + timedelta(hours=shelf_life_h)
                updated_batch = batch.model_copy(
                    update={
                        "food_name": food_name.strip() or batch.food_name,
                        "food_category": food_category,
                        "quantity_kg": float(quantity_kg),
                        "dietary_type": dietary_type,
                        "storage_condition": storage_condition,
                        "safe_shelf_life_hours": float(shelf_life_h),
                        "expiry_time": new_expiry,
                        "spoilage_urgency_weight": float(urgency_weight),
                        "handling_advisory": handling_advisory.strip(),
                    }
                )
                st.session_state["batches"].append(updated_batch)
                st.session_state["pending_intake"] = None
                st.toast(f"Added {updated_batch.quantity_kg:.1f} kg {updated_batch.food_name}!", icon="🍛")
                st.rerun()
