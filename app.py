"""
dashboard/app.py — Real-time Store Intelligence Dashboard.
Run with: streamlit run dashboard/app.py
"""
import time
from datetime import datetime

import httpx
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

API_BASE = "http://localhost:8000/api/v1"
REFRESH_MS = 2000

# ── Page config ────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Purplle Store Intelligence",
    page_icon="🛍️",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Custom CSS ─────────────────────────────────────────────────────────────
st.markdown("""
<style>
  @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@300;400;500;600;700&family=DM+Mono&display=swap');

  * { font-family: 'DM Sans', sans-serif !important; }

  .main { background: #0d0d14; }
  .block-container { padding: 1.5rem 2rem; max-width: 100%; }

  .metric-card {
    background: linear-gradient(135deg, #1a1a2e 0%, #16213e 100%);
    border: 1px solid #2a2a4a;
    border-radius: 12px;
    padding: 1.25rem 1.5rem;
    text-align: center;
    box-shadow: 0 4px 20px rgba(0,0,0,0.3);
  }
  .metric-label { color: #7c7ca0; font-size: 0.75rem; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; margin-bottom: 0.5rem; }
  .metric-value { color: #e8e8ff; font-size: 2.2rem; font-weight: 700; line-height: 1; }
  .metric-delta { font-size: 0.8rem; margin-top: 0.3rem; }
  .delta-up   { color: #4ade80; }
  .delta-down { color: #f87171; }

  .anomaly-badge {
    display: inline-block;
    padding: 0.2rem 0.6rem;
    border-radius: 999px;
    font-size: 0.7rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }
  .sev-critical { background: #7f1d1d; color: #fca5a5; }
  .sev-high     { background: #7c2d12; color: #fdba74; }
  .sev-medium   { background: #713f12; color: #fde68a; }
  .sev-low      { background: #1e3a5f; color: #93c5fd; }

  .event-row { padding: 0.4rem 0; border-bottom: 1px solid #1e1e36; font-size: 0.82rem; color: #a0a0c0; }
  .event-type { color: #818cf8; font-weight: 600; }

  h1, h2, h3 { color: #e8e8ff !important; }
  .stMetric label { color: #7c7ca0 !important; font-size: 0.75rem !important; text-transform: uppercase; letter-spacing: 0.08em; }
  .stMetric [data-testid="stMetricValue"] { color: #e8e8ff !important; font-size: 2rem !important; font-weight: 700 !important; }
</style>
""", unsafe_allow_html=True)


# ── Data fetching ──────────────────────────────────────────────────────────

@st.cache_data(ttl=2)
def fetch_summary() -> dict:
    try:
        r = httpx.get(f"{API_BASE}/analytics/summary", timeout=3)
        return r.json()
    except Exception:
        return _mock_summary()


@st.cache_data(ttl=2)
def fetch_anomalies(limit: int = 15) -> list:
    try:
        r = httpx.get(f"{API_BASE}/anomalies", params={"limit": limit}, timeout=3)
        return r.json().get("anomalies", [])
    except Exception:
        return _mock_anomalies()


@st.cache_data(ttl=2)
def fetch_events(limit: int = 30) -> list:
    try:
        r = httpx.get(f"{API_BASE}/analytics/events", params={"limit": limit}, timeout=3)
        return r.json().get("events", [])
    except Exception:
        return []


def _mock_summary() -> dict:
    """Returns realistic mock data when API is not running."""
    import random
    random.seed(int(time.time()) // 10)
    zones = {
        "skincare":   {"visits": random.randint(300, 600), "avg_dwell_seconds": 187, "current_occupancy": random.randint(2,8),  "heat_score": 0.92},
        "makeup":     {"visits": random.randint(200, 450), "avg_dwell_seconds": 143, "current_occupancy": random.randint(1,6),  "heat_score": 0.71},
        "haircare":   {"visits": random.randint(150, 300), "avg_dwell_seconds": 112, "current_occupancy": random.randint(0,4),  "heat_score": 0.48},
        "checkout":   {"visits": random.randint(100, 200), "avg_dwell_seconds": 65,  "current_occupancy": random.randint(1,5),  "heat_score": 0.32},
        "trial_room": {"visits": random.randint(50,  120), "avg_dwell_seconds": 420, "current_occupancy": random.randint(0,3),  "heat_score": 0.19},
        "entry":      {"visits": random.randint(400, 700), "avg_dwell_seconds": 12,  "current_occupancy": random.randint(1,4),  "heat_score": 0.85},
    }
    total = random.randint(600, 950)
    return {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "store_id": "purplle_brigade_road",
        "footfall": {
            "total_entries": total,
            "total_exits": total - random.randint(10, 30),
            "currently_in_store": random.randint(12, 32),
            "peak_hour": "14:00",
            "peak_count": random.randint(38, 56),
            "hourly_breakdown": {
                f"{h:02d}:00": {"entries": random.randint(20, 80), "exits": random.randint(15, 75)}
                for h in range(10, 21)
            },
        },
        "heatmap": {"zones": zones},
        "recent_anomalies": _mock_anomalies()[:3],
        "current_occupancy": {"total": random.randint(12, 32), "by_zone": {z: v["current_occupancy"] for z, v in zones.items()}},
        "insights": {"top_zone": "skincare", "avg_dwell_seconds_across_zones": 156.5, "conversion_proxy": 97.8},
    }


def _mock_anomalies() -> list:
    return [
        {"anomaly_id": "anm_001", "anomaly_type": "crowd_buildup", "zone": "checkout", "severity": "high",
         "timestamp": "2026-04-10T14:32:11Z", "description": "Crowd buildup: 12 people in checkout zone"},
        {"anomaly_id": "anm_002", "anomaly_type": "loitering",     "zone": "skincare", "severity": "medium",
         "timestamp": "2026-04-10T13:17:45Z", "description": "Loitering detected: person in skincare for 310s"},
        {"anomaly_id": "anm_003", "anomaly_type": "queue_long",    "zone": "checkout", "severity": "high",
         "timestamp": "2026-04-10T12:55:02Z", "description": "Long queue at checkout: 8 people, ~20min wait"},
        {"anomaly_id": "anm_004", "anomaly_type": "crowd_buildup", "zone": "makeup",   "severity": "medium",
         "timestamp": "2026-04-10T11:40:33Z", "description": "Crowd buildup: 10 people in makeup zone"},
    ]


# ── Helper render functions ────────────────────────────────────────────────

SEV_COLOR = {"critical": "#ef4444", "high": "#f97316", "medium": "#eab308", "low": "#3b82f6"}
ZONE_COLOR_MAP = {
    "skincare": "#818cf8", "makeup": "#f472b6", "haircare": "#34d399",
    "checkout": "#fb923c", "trial_room": "#a78bfa", "entry": "#60a5fa", "floor": "#94a3b8"
}


def render_header(summary: dict) -> None:
    footfall = summary.get("footfall", {})
    col1, col2 = st.columns([3, 1])
    with col1:
        st.markdown("## 🛍️ &nbsp;Purplle Store Intelligence")
        st.caption(f"Brigade Road, Bangalore &nbsp;·&nbsp; {summary.get('date', '')} &nbsp;·&nbsp; Live")
    with col2:
        st.markdown(f"""
        <div style='text-align:right; padding-top:0.5rem;'>
          <span style='color:#4ade80; font-size:0.8rem;'>● LIVE</span>
          <span style='color:#7c7ca0; font-size:0.8rem; margin-left:1rem;'>
            Updated {datetime.now().strftime('%H:%M:%S')}
          </span>
        </div>
        """, unsafe_allow_html=True)


def render_kpi_row(summary: dict) -> None:
    footfall = summary.get("footfall", {})
    insights = summary.get("insights", {})
    occ      = summary.get("current_occupancy", {})

    c1, c2, c3, c4, c5 = st.columns(5)
    metrics = [
        (c1, "Total Entries",   footfall.get("total_entries", 0),          "👥"),
        (c2, "Currently Inside",occ.get("total", 0),                       "🏪"),
        (c3, "Peak Hour Count", footfall.get("peak_count", 0),             "📈"),
        (c4, "Peak Hour",       footfall.get("peak_hour", "—"),            "⏰"),
        (c5, "Avg Dwell (s)",   insights.get("avg_dwell_seconds_across_zones", 0), "⌛"),
    ]
    for col, label, value, icon in metrics:
        with col:
            st.metric(f"{icon} {label}", value)


def render_hourly_chart(summary: dict) -> None:
    hourly = summary.get("footfall", {}).get("hourly_breakdown", {})
    if not hourly:
        st.info("No hourly data yet.")
        return

    rows = [{"Hour": h, "Entries": v.get("entries", 0), "Exits": v.get("exits", 0)}
            for h, v in sorted(hourly.items())]
    df = pd.DataFrame(rows)

    fig = go.Figure()
    fig.add_trace(go.Bar(x=df["Hour"], y=df["Entries"], name="Entries",
                         marker_color="#818cf8", opacity=0.9))
    fig.add_trace(go.Bar(x=df["Hour"], y=df["Exits"], name="Exits",
                         marker_color="#f472b6", opacity=0.7))
    fig.update_layout(
        barmode="group",
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#a0a0c0",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
        margin=dict(l=0, r=0, t=30, b=0),
        height=260,
        xaxis=dict(gridcolor="#1e1e36"),
        yaxis=dict(gridcolor="#1e1e36"),
    )
    st.plotly_chart(fig, use_container_width=True)


def render_heatmap(summary: dict) -> None:
    zones = summary.get("heatmap", {}).get("zones", {})
    if not zones:
        st.info("No zone data yet.")
        return

    labels = list(zones.keys())
    visits = [zones[z]["visits"] for z in labels]
    dwell  = [zones[z]["avg_dwell_seconds"] for z in labels]
    colors = [ZONE_COLOR_MAP.get(z, "#94a3b8") for z in labels]

    fig = go.Figure(go.Bar(
        x=labels,
        y=visits,
        marker_color=colors,
        text=[f"{v} visits<br>{d:.0f}s dwell" for v, d in zip(visits, dwell)],
        textposition="outside",
        textfont=dict(color="#a0a0c0", size=11),
    ))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font_color="#a0a0c0",
        margin=dict(l=0, r=0, t=10, b=0),
        height=240,
        xaxis=dict(gridcolor="#1e1e36"),
        yaxis=dict(gridcolor="#1e1e36"),
        showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True)


def render_zone_occupancy(summary: dict) -> None:
    occ_by_zone = summary.get("current_occupancy", {}).get("by_zone", {})
    if not occ_by_zone:
        st.caption("No live occupancy data.")
        return

    labels = list(occ_by_zone.keys())
    values = list(occ_by_zone.values())
    colors = [ZONE_COLOR_MAP.get(z, "#94a3b8") for z in labels]

    fig = go.Figure(go.Pie(
        labels=labels,
        values=values,
        marker_colors=colors,
        hole=0.55,
        textinfo="label+value",
        textfont=dict(color="#e8e8ff", size=11),
    ))
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        font_color="#a0a0c0",
        margin=dict(l=0, r=0, t=0, b=0),
        height=240,
        showlegend=False,
    )
    st.plotly_chart(fig, use_container_width=True)


def render_anomaly_feed(anomalies: list) -> None:
    if not anomalies:
        st.caption("No anomalies detected.")
        return

    for a in anomalies[:8]:
        sev   = a.get("severity", "low")
        atype = a.get("anomaly_type", "").replace("_", " ").title()
        zone  = a.get("zone", "—")
        ts    = a.get("timestamp", "")[:16].replace("T", " ")
        desc  = a.get("description", "")

        col1, col2 = st.columns([1, 4])
        with col1:
            st.markdown(
                f'<span class="anomaly-badge sev-{sev}">{sev}</span>',
                unsafe_allow_html=True
            )
        with col2:
            st.markdown(
                f'<div class="event-row"><span class="event-type">{atype}</span>'
                f' · <span style="color:#5b5b7a">{zone}</span>'
                f' · <span style="color:#5b5b7a;font-size:0.75rem">{ts}</span>'
                f'<br><span style="color:#7c7ca0;font-size:0.78rem">{desc}</span></div>',
                unsafe_allow_html=True
            )


# ── Main layout ────────────────────────────────────────────────────────────

def main():
    summary   = fetch_summary()
    anomalies = fetch_anomalies()

    render_header(summary)
    st.divider()

    render_kpi_row(summary)
    st.markdown("<br>", unsafe_allow_html=True)

    # Row 2: Hourly chart | Zone occupancy donut
    col_left, col_right = st.columns([3, 2])
    with col_left:
        st.markdown("#### 📊 Hourly Footfall")
        render_hourly_chart(summary)
    with col_right:
        st.markdown("#### 🗺️ Live Zone Occupancy")
        render_zone_occupancy(summary)

    st.markdown("<br>", unsafe_allow_html=True)

    # Row 3: Zone heatmap | Anomaly feed
    col_heat, col_anom = st.columns([3, 2])
    with col_heat:
        st.markdown("#### 🔥 Zone Traffic Heatmap")
        render_heatmap(summary)
    with col_anom:
        st.markdown("#### 🚨 Recent Anomalies")
        render_anomaly_feed(anomalies)

    # Auto-refresh
    st.markdown(
        f'<script>setTimeout(function(){{window.location.reload();}}, {REFRESH_MS});</script>',
        unsafe_allow_html=True
    )


if __name__ == "__main__" or True:
    main()
