"""Indian-themed styling, Annapurna SVG logo, CSS animations, feast backdrop, and Waste-Avoided Banner."""

from __future__ import annotations

import base64
from pathlib import Path

import streamlit as st

from src.analytics.impact import CumulativeImpactSummary
from src.models.schemas import ImpactMetrics

_ASSETS_DIR = Path(__file__).resolve().parents[2] / "assets"
_FEAST_FILES = ("feast_thali.jpg", "feast_banquet.jpg", "feast_sweets.jpg")

ANNAPURNA_LOGO_SVG = """
<svg width="46" height="46" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg" class="annapurna-logo-svg">
  <circle cx="32" cy="32" r="30" fill="url(#goldRing)" stroke="#FEF3C7" stroke-width="2"/>
  <circle cx="32" cy="32" r="24" fill="#6E1E0F" stroke="#FDE68A" stroke-width="1.2" stroke-dasharray="3 2"/>
  <!-- Steam wisps -->
  <path d="M25 22C25 19 27 18 26 15" stroke="#FDE68A" stroke-width="2" stroke-linecap="round"/>
  <path d="M32 20C32 17 34 16 33 12" stroke="#FEF3C7" stroke-width="2.2" stroke-linecap="round"/>
  <path d="M39 22C39 19 41 18 40 15" stroke="#FDE68A" stroke-width="2" stroke-linecap="round"/>
  <!-- Rice / Feast mound -->
  <path d="M18 33C20 26 26 23 32 23C38 23 44 26 46 33H18Z" fill="#FEF3C7"/>
  <!-- Brass bowl -->
  <path d="M15 33H49C49 42 42 48 32 48C22 48 15 42 15 33Z" fill="url(#brassBowl)" stroke="#FEF3C7" stroke-width="1.5"/>
  <!-- Lotus / Heart spark -->
  <path d="M32 37C32 37 28 39.5 28 42C28 43.7 29.8 45 32 45C34.2 45 36 43.7 36 42C36 39.5 32 37 32 37Z" fill="#B91C1C"/>
  <defs>
    <linearGradient id="goldRing" x1="4" y1="4" x2="60" y2="60" gradientUnits="userSpaceOnUse">
      <stop stop-color="#F59E0B"/>
      <stop offset="1" stop-color="#9A3412"/>
    </linearGradient>
    <linearGradient id="brassBowl" x1="15" y1="33" x2="49" y2="48" gradientUnits="userSpaceOnUse">
      <stop stop-color="#FBBF24"/>
      <stop offset="1" stop-color="#D97706"/>
    </linearGradient>
  </defs>
</svg>
""".strip()


@st.cache_data(show_spinner=False)
def _load_feast_data_uris() -> list[str]:
    uris: list[str] = []
    for fname in _FEAST_FILES:
        fpath = _ASSETS_DIR / fname
        if fpath.exists():
            b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
            uris.append(f"data:image/jpeg;base64,{b64}")
    return uris


def render_sidebar_brand() -> None:
    """Render the Annapurna logo emblem and tagline card in the sidebar."""
    st.markdown(
        f"""
        <div class="sidebar-brand-card">
            <div class="sidebar-brand-row">
                {ANNAPURNA_LOGO_SVG}
                <div>
                    <div class="sidebar-brand-title">Annapurna</div>
                    <div class="sidebar-brand-tagline">Save Food, Share Happiness</div>
                </div>
            </div>
            <div class="emoji-parade" aria-hidden="true">
                <span>🍛</span><span>🥘</span><span>🫓</span><span>🥗</span><span>🍮</span><span>🚚</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def inject_custom_css() -> None:
    feast_uris = _load_feast_data_uris()
    bg_panels_html = "".join(
        f'<div class="annapurna-bg-panel" style="background-image: url(\'{uri}\');"></div>'
        for uri in feast_uris
    )

    if bg_panels_html:
        st.markdown(
            f"""
            <div class="annapurna-bg-gallery" aria-hidden="true">
                {bg_panels_html}
                <div class="annapurna-bg-scrim"></div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown(
        """
        <style>
        @keyframes fadeSlideUp {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }
        @keyframes floatGentle {
            0%, 100% { transform: translateY(0px); }
            50% { transform: translateY(-4px); }
        }
        @keyframes shimmerGlow {
            0%, 100% { box-shadow: 0 6px 18px rgba(124, 45, 18, 0.24); }
            50% { box-shadow: 0 8px 26px rgba(217, 119, 6, 0.38); }
        }
        @keyframes pulseLive {
            0%, 100% { opacity: 1; transform: scale(1); }
            50% { opacity: 0.45; transform: scale(1.3); }
        }
        .stApp {
            background-color: #FFF7EB;
        }
        [data-testid="stHeader"] {
            background: rgba(255, 247, 235, 0.72);
            backdrop-filter: blur(6px);
        }
        .annapurna-bg-gallery {
            position: fixed;
            inset: 0;
            z-index: 0;
            display: grid;
            grid-template-columns: repeat(3, 1fr);
            pointer-events: none;
            overflow: hidden;
        }
        .annapurna-bg-panel {
            background-size: cover;
            background-position: center;
            opacity: 0.30;
            filter: saturate(1.15) contrast(1.03);
            transition: transform 0.8s ease;
        }
        .annapurna-bg-scrim {
            position: absolute;
            inset: 0;
            background: radial-gradient(
                circle at 50% 35%,
                rgba(255, 249, 240, 0.70) 0%,
                rgba(253, 240, 218, 0.80) 100%
            );
        }
        .main {
            position: relative;
            z-index: 1;
        }
        .main .block-container {
            padding-top: 1.25rem;
            padding-bottom: 2rem;
            padding-left: 1.75rem;
            padding-right: 1.75rem;
            margin-top: 0.75rem;
            margin-bottom: 1.5rem;
            max-width: 1360px;
            background: rgba(255, 250, 242, 0.90);
            backdrop-filter: blur(6px);
            border-radius: 18px;
            border: 1px solid rgba(217, 119, 6, 0.22);
            box-shadow: 0 10px 32px rgba(124, 45, 18, 0.10);
            animation: fadeSlideUp 0.45s ease-out;
        }
        [data-testid="stSidebar"] {
            background: linear-gradient(180deg, #FDF0DA 0%, #F8DFBA 100%);
            border-right: 2px solid rgba(217, 119, 6, 0.28);
            z-index: 2;
        }
        .sidebar-brand-card {
            background: linear-gradient(135deg, #7C2D12 0%, #B45309 100%);
            border: 1px solid rgba(253, 230, 138, 0.5);
            border-radius: 14px;
            padding: 0.85rem 0.9rem 0.6rem 0.9rem;
            margin-bottom: 0.9rem;
            color: #FFFDF7;
            box-shadow: 0 4px 14px rgba(124, 45, 18, 0.22);
        }
        .sidebar-brand-row {
            display: flex;
            align-items: center;
            gap: 0.7rem;
        }
        .sidebar-brand-title {
            font-size: 1.35rem;
            font-weight: 800;
            letter-spacing: 0.01em;
            line-height: 1.1;
            color: #FFFFFF;
        }
        .sidebar-brand-tagline {
            font-size: 0.78rem;
            font-style: italic;
            color: #FDE68A;
            margin-top: 0.15rem;
        }
        .emoji-parade {
            display: flex;
            justify-content: space-between;
            padding-top: 0.55rem;
            margin-top: 0.55rem;
            border-top: 1px solid rgba(253, 230, 138, 0.25);
            font-size: 1.05rem;
        }
        .emoji-parade span {
            display: inline-block;
            animation: floatGentle 3s ease-in-out infinite;
        }
        .emoji-parade span:nth-child(2) { animation-delay: 0.3s; }
        .emoji-parade span:nth-child(3) { animation-delay: 0.6s; }
        .emoji-parade span:nth-child(4) { animation-delay: 0.9s; }
        .emoji-parade span:nth-child(5) { animation-delay: 1.2s; }
        .emoji-parade span:nth-child(6) { animation-delay: 1.5s; }
        .annapurna-logo-svg {
            animation: floatGentle 3.6s ease-in-out infinite;
            flex-shrink: 0;
        }
        .waste-banner {
            background: linear-gradient(135deg, #6E1E0F 0%, #B45309 52%, #D97706 100%);
            border: 1.5px solid rgba(253, 230, 138, 0.55);
            border-radius: 14px;
            padding: 1.05rem 1.4rem;
            color: #FFFDF7;
            margin-bottom: 1rem;
            animation: fadeSlideUp 0.5s ease-out, shimmerGlow 5s ease-in-out infinite;
        }
        .waste-banner-header {
            display: flex;
            justify-content: space-between;
            align-items: center;
            flex-wrap: wrap;
            gap: 0.6rem;
            margin-bottom: 0.75rem;
            font-size: 0.92rem;
            color: #FEF3C7;
        }
        .banner-brand-wrap {
            display: flex;
            align-items: center;
            gap: 0.75rem;
        }
        .live-pill {
            display: inline-flex;
            align-items: center;
            gap: 0.38rem;
            background: rgba(27, 107, 69, 0.85);
            border: 1px solid rgba(167, 243, 208, 0.55);
            color: #ECFDF5;
            border-radius: 999px;
            padding: 0.16rem 0.65rem;
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.03em;
        }
        .live-dot {
            width: 7px;
            height: 7px;
            border-radius: 50%;
            background: #6EE7B7;
            animation: pulseLive 1.6s ease-in-out infinite;
        }
        .kpi-grid {
            display: grid;
            grid-template-columns: repeat(5, minmax(120px, 1fr));
            gap: 0.75rem;
        }
        .kpi-card {
            background: rgba(255, 248, 235, 0.14);
            border: 1px solid rgba(253, 230, 138, 0.32);
            border-radius: 12px;
            padding: 0.7rem 0.85rem;
            transition: transform 0.22s ease, background 0.22s ease, box-shadow 0.22s ease;
            animation: fadeSlideUp 0.55s ease-out backwards;
        }
        .kpi-card:nth-child(1) { animation-delay: 0.05s; }
        .kpi-card:nth-child(2) { animation-delay: 0.10s; }
        .kpi-card:nth-child(3) { animation-delay: 0.15s; }
        .kpi-card:nth-child(4) { animation-delay: 0.20s; }
        .kpi-card:nth-child(5) { animation-delay: 0.25s; }
        .kpi-card:hover {
            transform: translateY(-4px) scale(1.015);
            background: rgba(255, 248, 235, 0.24);
            box-shadow: 0 8px 18px rgba(67, 20, 7, 0.28);
        }
        .kpi-label {
            font-size: 0.75rem;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #FDE68A;
        }
        .kpi-value {
            font-size: 1.45rem;
            font-weight: 700;
            color: #FFFFFF;
            line-height: 1.25;
        }
        .kpi-sub {
            font-size: 0.75rem;
            color: #FEF3C7;
        }
        .stTabs [data-baseweb="tab-list"] {
            gap: 0.45rem;
        }
        .stTabs [data-baseweb="tab"] {
            background-color: rgba(251, 238, 219, 0.88);
            border-radius: 10px 10px 0 0;
            border: 1px solid rgba(217, 119, 6, 0.25);
            color: #7C2D12;
            font-weight: 600;
            padding: 0.5rem 1rem;
            transition: all 0.2s ease;
        }
        .stTabs [data-baseweb="tab"]:hover {
            background-color: rgba(253, 230, 138, 0.65);
            transform: translateY(-1px);
        }
        .stTabs [aria-selected="true"] {
            background: linear-gradient(180deg, #D97706 0%, #B45309 100%) !important;
            color: #FFFFFF !important;
            border-color: #B45309 !important;
            box-shadow: 0 3px 10px rgba(180, 83, 9, 0.25);
        }
        .stButton > button {
            border-radius: 10px;
            transition: transform 0.18s ease, box-shadow 0.18s ease;
        }
        .stButton > button:hover {
            transform: translateY(-2px);
            box-shadow: 0 4px 12px rgba(180, 83, 9, 0.22);
        }
        [data-testid="stMetric"] {
            background: rgba(253, 243, 227, 0.75);
            border: 1px solid rgba(217, 119, 6, 0.22);
            border-radius: 12px;
            padding: 0.7rem 0.9rem;
            transition: transform 0.2s ease;
        }
        [data-testid="stMetric"]:hover {
            transform: translateY(-2px);
        }
        @media (max-width: 900px) {
            .kpi-grid {
                grid-template-columns: repeat(2, 1fr);
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_waste_avoided_banner(
    current: ImpactMetrics | None,
    cumulative: CumulativeImpactSummary,
    city_name: str,
) -> None:
    """Render the persistent live Waste-Avoided Counter across all tabs."""
    rescued_kg = current.food_rescued_kg if current else 0.0
    rescue_rate = current.rescue_rate_pct if current else 0.0
    meals = current.estimated_meals_served if current else 0
    co2e = current.co2e_avoided_kg if current else 0.0
    value_inr = current.economic_value_saved_inr if current else 0.0
    active_rescues = current.active_rescues if current else 0

    st.markdown(
        f"""
        <div class="waste-banner">
            <div class="waste-banner-header">
                <div class="banner-brand-wrap">
                    {ANNAPURNA_LOGO_SVG}
                    <div>
                        <strong style="font-size:1.38rem; color:#FFFFFF;">Annapurna</strong>
                        <span style="margin-left:0.4rem; color:#FDE68A;">&mdash; <em>Save Food, Share Happiness</em></span>
                        <div style="font-size:0.8rem; color:#FEF3C7;">📍 {city_name} &bull; 🍛 Surplus Rescue &amp; Route Engine</div>
                    </div>
                </div>
                <div style="display:flex; align-items:center; gap:0.75rem; flex-wrap:wrap;">
                    <span class="live-pill"><span class="live-dot"></span> LIVE OR-TOOLS ENGINE</span>
                    <span>🏆 Cumulative: <strong>{cumulative.cumulative_food_rescued_kg:,.1f} kg</strong> ({cumulative.total_runs} runs)</span>
                </div>
            </div>
            <div class="kpi-grid">
                <div class="kpi-card">
                    <div class="kpi-label">🍛 Food Rescued (Run)</div>
                    <div class="kpi-value">{rescued_kg:,.1f} kg</div>
                    <div class="kpi-sub">Rescue Rate: {rescue_rate:.1f}%</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">🍽️ Meals Served</div>
                    <div class="kpi-value">{meals:,}</div>
                    <div class="kpi-sub">0.4 kg / meal standard</div>
                </div>
                <div class="kpi-card" title="IPCC / FAO food-waste factor: 2.5 kg CO2e per kg rescued">
                    <div class="kpi-label">🌿 CO2e Avoided</div>
                    <div class="kpi-value">{co2e:,.1f} kg</div>
                    <div class="kpi-sub">2.5x IPCC/FAO factor</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">🪙 Value Saved</div>
                    <div class="kpi-value">&#8377;{value_inr:,.0f}</div>
                    <div class="kpi-sub">Category-weighted INR</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">🚚 Active Rescues</div>
                    <div class="kpi-value">{active_rescues}</div>
                    <div class="kpi-sub">Total Meals: {cumulative.cumulative_meals_served:,}</div>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )
