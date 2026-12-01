# Annapurna — Food Surplus Distribution Platform

*Save Food, Share Happiness*

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-14532D.svg)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.38%2B-D97706.svg)](https://streamlit.io/)
[![OR-Tools](https://img.shields.io/badge/Google%20OR--Tools-MILP%20%2B%20VRPTW-1B6B45.svg)](https://developers.google.com/optimization)

---

## Project Overview

**Annapurna** is a multi-agent AI and Operations Research surplus food redistribution platform. It ingests unstructured surplus food alerts from kitchens, banquet halls, and hostels, coordinates six specialised AI assistants, optimizes donor-to-NGO allocations with Mixed-Integer Linear Programming (MILP), routes pickup vehicles with Vehicle Routing Problem with Time Windows (PDPTW/VRPTW), audits food-safety gaps, and tracks avoided food waste in real time.

## Problem Statement

Large volumes of fresh cooked and packaged food from commercial kitchens, weddings, hostels, and caterers spoil before reaching shelters and community kitchens due to:
- Fragmented, unstructured surplus messages (WhatsApp/SMS) without standardized shelf-life or urgency scoring.
- Strict dietary, receiving time-window, storage, and vehicle payload constraints.
- Lack of coordinated pickup-and-delivery routing and transparent food-safety verification.

## Key Features

- **Six-Agent AI Hub & Master AI Coordinator:**
  - **Donor AI:** Parses natural-language surplus messages, converts units/servings, estimates spoilage urgency, and flags missing safety details.
  - **NGO AI:** Captures beneficiary counts, dietary restrictions (`veg_only` / `any`), cold-storage availability, and receiving windows.
  - **Smart Matching AI:** Runs Google OR-Tools MILP (`SCIP/CBC`) and explains recommendations and unmatched diagnostics.
  - **Volunteer & Route AI:** Runs Google OR-Tools PDPTW/VRPTW for feasible pickup-before-delivery sequences and real ETAs.
  - **Food Safety & Impact AI:** Flags missing preparation times, unknown storage, and near-expiry lots (requiring human verification) and computes meals & CO2e avoided.
  - **Master AI Coordinator:** Orchestrates all five specialist agents and displays live participation in the Agent Activity Panel.
- **Interactive Folium Route Map:** Color-coded vehicle routes, numbered stop badges, turn-by-turn dispatch manifest, and CSV/JSON exports.
- **Live Waste-Avoided Counter & What-If Simulator:** Tracks food rescued (kg), meals served (`0.4 kg/meal`), CO2e avoided (`2.5x` IPCC/FAO factor), economic value saved (₹), and real solver What-If simulations.
- **Offline-Resilient AI:** Uses Google Gemini (`google-genai`) when `GEMINI_API_KEY` is configured and transparently falls back to deterministic local rules offline.

## Technology Stack

- **Language:** Python 3.11+
- **Frontend & Visualization:** Streamlit, Folium (`streamlit-folium`), Plotly
- **Optimization Engine:** Google OR-Tools (`pywraplp` MILP + `pywrapcp` PDPTW/VRPTW)
- **AI Integration:** Google Gemini API (`google-genai`) + deterministic rule-based fallback
- **Validation & Persistence:** Pydantic v2, Pandas, NumPy, SQLite (`ImpactLedger`), Pytest

## Installation Instructions

```bash
# 1. Clone the repository
git clone https://github.com/Saitejaswi21/annapurna-food-surplus-distribution.git
cd annapurna-food-surplus-distribution

# 2. Create and activate virtual environment
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
# source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Optional: configure Gemini API key (works offline without it)
cp .env.example .env

# 5. Run automated tests
pytest -v

# 6. Launch the Streamlit application
streamlit run app.py
```

## Screenshots

- **AI Agents Hub & Master Coordinator:** 6 specialised chatbot cards, isolated native `st.chat_message` threads, structured JSON output inspector, and live Agent Activity Panel.
- **Matching & Route Map:** OR-Tools MILP donor–NGO matching diagnostics paired with interactive OpenStreetMap vehicle routes and turn-by-turn dispatch manifests.
- **Impact & What-If Simulator:** Real-time Waste-Avoided Banner, Plotly category charts, and fleet/capacity What-If simulations.

*(Local visual assets for the Indian theme backdrop are stored in `assets/`.)*

## Future Enhancements

- Live WhatsApp/SMS webhook integration for automated donor alert ingestion.
- Real-time GPS volunteer driver tracking and OTP pickup/delivery confirmation.
- Multi-city cold-chain fleet scheduling and predictive surplus demand forecasting.
