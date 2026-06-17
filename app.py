import time

import requests
import streamlit as st

API_URL = "http://localhost:8000"

STATUS_CONFIG = {
    "pending":            {"icon": "⬜", "color": "#888888", "label": "Pending"},
    "running":            {"icon": "🔵", "color": "#1E90FF", "label": "Running..."},
    "completed":          {"icon": "✅", "color": "#00C851", "label": "Completed"},
    "failed":             {"icon": "❌", "color": "#FF4444", "label": "Failed"},
    "skipped":            {"icon": "⏭️", "color": "#AAAAAA", "label": "Skipped"},
    "awaiting_approval":  {"icon": "🔶", "color": "#FF8C00", "label": "Awaiting Approval"},
}

LOG_COLORS = {
    "info":    "#CCCCCC",
    "success": "#00C851",
    "warn":    "#FFBB33",
    "warning": "#FFBB33",
    "error":   "#FF4444",
}

SCENARIO_LABELS = {
    "A": "Scenario A — New Feature Testing",
    "B": "Scenario B — Regression Testing",
    "C": "Scenario C — Bug Regression Guard",
    "D": "Scenario D — Exploratory Testing",
    "E": "Scenario E — CI/CD Pipeline",
    "F": "Scenario F — CMS→EM Integration",
}

HEALTH_LABELS = {
    "jira":      "Jira + Confluence",
    "zephyr":    "Zephyr Scale",
    "teamcity":  "TeamCity",
    "github":    "GitHub",
    "ec2":       "EC2 SSH",
    "anthropic": "Claude (Anthropic)",
    "qa_repo":   "QA Repo",
}


def api_get(path: str, params: dict = None) -> dict | None:
    try:
        r = requests.get(f"{API_URL}{path}", params=params, timeout=3)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def api_post(path: str, json: dict = None) -> dict | None:
    try:
        r = requests.post(f"{API_URL}{path}", json=json, timeout=3)
        return r.json()
    except Exception as e:
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="QA AI Workflow Dashboard",
    page_icon="🤖",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
    .step-row {
        display: flex;
        align-items: center;
        gap: 12px;
        padding: 10px 14px;
        border-radius: 8px;
        border-left: 4px solid #333;
        background: #1a1a1a;
        margin: 4px 0;
    }
    .step-pending            { border-left-color: #555; }
    .step-running            { border-left-color: #1E90FF; background: #0d1b2e; }
    .step-completed          { border-left-color: #00C851; }
    .step-failed             { border-left-color: #FF4444; background: #2e0d0d; }
    .step-skipped            { border-left-color: #555; opacity: 0.6; }
    .step-awaiting_approval  { border-left-color: #FF8C00; background: #1e1400; }

    .hitl-badge {
        background: #FF8C00; color: #fff;
        border-radius: 4px; padding: 1px 7px;
        font-size: 11px; font-weight: 600;
        margin-left: 6px; white-space: nowrap;
    }
    .agent-badge {
        background: #2a2a4a; color: #8888ff;
        border-radius: 4px; padding: 1px 7px;
        font-size: 11px; margin-left: 6px;
    }
    .health-dot { font-size: 13px; margin-right: 4px; }
    .duration-text { color: #777; font-size: 11px; margin-left: 4px; }

    .log-box {
        background: #0e0e0e; border: 1px solid #2a2a2a;
        border-radius: 8px; padding: 12px 16px;
        height: 380px; overflow-y: auto;
        font-family: "Consolas", "Courier New", monospace;
    }
    .log-line { font-size: 12px; line-height: 1.7; }
    .log-ts   { color: #444; margin-right: 6px; }
    .log-step { color: #666; margin-right: 6px; }

    .progress-bar-bg   { background: #2a2a2a; border-radius: 6px; height: 8px; margin: 6px 0 12px; }
    .progress-bar-fill { background: linear-gradient(90deg, #00C851, #1E90FF); border-radius: 6px; height: 8px; }

    div[data-testid="stButton"] > button { width: 100%; }
</style>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.header("Workflow Config")
    ticket_input   = st.text_input("Jira Ticket", placeholder="CMS-456")
    scenario_input = st.selectbox(
        "Scenario",
        options=list(SCENARIO_LABELS.keys()),
        format_func=lambda k: SCENARIO_LABELS[k],
    )
    if st.button("Set Ticket + Scenario", use_container_width=True):
        if ticket_input:
            result = api_post("/set-ticket", {"ticket": ticket_input, "scenario": scenario_input})
            if result and "error" not in result:
                st.success(f"Set: {ticket_input} / Scenario {scenario_input}")
            else:
                st.error("Could not reach API")
        else:
            st.warning("Enter a ticket key first")

    st.divider()

    # Integration health
    st.caption("**Integration Status**")
    health = api_get("/health") or {}
    if health:
        connected = sum(1 for v in health.values() if v)
        total     = len(health)
        st.caption(f"{connected}/{total} services connected")
        cols = st.columns(2)
        for i, (key, ok) in enumerate(health.items()):
            dot   = "🟢" if ok else "🔴"
            label = HEALTH_LABELS.get(key, key)
            cols[i % 2].markdown(f"{dot} {label}", unsafe_allow_html=False)
        if connected < total:
            st.caption("Add missing credentials to `.env` to enable real execution.")
    else:
        st.caption("API unreachable")

    st.divider()
    st.caption("**HITL Checkpoints**")
    st.markdown("CP-0 · CP-1 · CP-2 · CP-3 · CP-5 — per-phase gates\n\n**CP-6 · CP-7 · CP-8** — mandatory even in nightly automation")

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

status = api_get("/status")

if status is None:
    st.error("Cannot reach FastAPI at http://localhost:8000. Start the backend:")
    st.code("python api.py", language="bash")
    st.stop()

current_run       = status.get("current_run")
is_running        = current_run is not None
steps_data        = status.get("steps", {})
step_order        = status.get("step_order", [])
step_labels       = status.get("step_labels", {})
step_agents       = status.get("step_agents", {})
step_hitl         = status.get("step_hitl", {})
hitl_descriptions = status.get("hitl_descriptions", {})
jira_ticket       = status.get("jira_ticket") or "—"
scenario          = status.get("scenario", "A")

# Detect if workflow is paused at a HITL gate
awaiting_steps = [n for n, s in steps_data.items() if s["status"] == "awaiting_approval"]
is_awaiting    = len(awaiting_steps) > 0

st.title("🤖 QA AI Workflow Dashboard")

n_completed = sum(1 for s in steps_data.values() if s["status"] == "completed")
n_total     = len(step_order)
pct         = int((n_completed / n_total) * 100) if n_total else 0

col_info, col_btns = st.columns([3, 2])

with col_info:
    st.markdown(
        f"**Ticket:** `{jira_ticket}` &nbsp;|&nbsp; "
        f"**Scenario:** {SCENARIO_LABELS.get(scenario, scenario)} &nbsp;|&nbsp; "
        f"**Progress:** {n_completed}/{n_total} steps"
    )
    st.markdown(
        f'<div class="progress-bar-bg"><div class="progress-bar-fill" style="width:{pct}%"></div></div>',
        unsafe_allow_html=True,
    )
    if is_awaiting:
        cp = step_hitl.get(awaiting_steps[0], "HITL")
        st.warning(f"Paused at **{cp}** — review the checkpoint below and click Approve or Reject.", icon="🔶")
    elif is_running:
        st.info(f"Running: **{current_run}**", icon="⏳")

with col_btns:
    b1, b2 = st.columns(2)
    with b1:
        if st.button("▶ Run Full Workflow", type="primary", disabled=is_running, use_container_width=True):
            result = api_post("/run/full")
            if result and "error" in result:
                st.error(result["error"])
            else:
                st.rerun()
    with b2:
        if st.button("↺ Reset", disabled=is_running, use_container_width=True):
            result = api_post("/reset")
            if result and "error" in result:
                st.error(result["error"])
            else:
                st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# Workflow Steps
# ---------------------------------------------------------------------------

st.subheader("Workflow Steps")

for step_name in step_order:
    step         = steps_data.get(step_name, {})
    step_status  = step.get("status", "pending")
    cfg_ui       = STATUS_CONFIG.get(step_status, STATUS_CONFIG["pending"])
    label        = step_labels.get(step_name, step_name)
    agent        = step_agents.get(step_name, "")
    hitl_key     = step_hitl.get(step_name)
    duration     = step.get("duration")
    hitl_pending = step.get("hitl_pending")

    hitl_html    = f'<span class="hitl-badge">{hitl_pending}</span>' if hitl_pending else ""
    agent_html   = f'<span class="agent-badge">{agent}</span>' if agent else ""
    dur_html     = f'<span class="duration-text">{duration}s</span>' if duration else ""
    hitl_info    = (f' → <span style="color:#FF8C00;font-size:11px">{hitl_key} required</span>'
                    if hitl_key else "")
    current_task = step.get("current_task")
    task_html    = (
        f'<div style="color:#6699cc;font-size:11px;margin-top:4px;font-style:italic">↳ {current_task}</div>'
        if current_task and step_status == "running" else ""
    )

    col_icon, col_label, col_btn = st.columns([1, 7, 2])

    with col_icon:
        st.markdown(
            f'<div style="padding:10px 0;font-size:22px;text-align:center">{cfg_ui["icon"]}</div>',
            unsafe_allow_html=True,
        )
    with col_label:
        st.markdown(
            f'<div class="step-row step-{step_status}">'
            f'<div style="flex:1;min-width:0">'
            f'<div style="display:flex;align-items:center;gap:8px">'
            f'<span style="color:{cfg_ui["color"]};font-weight:600;font-size:14px">{label}</span>'
            f'{agent_html}{hitl_html}{dur_html}'
            f'<span style="color:{cfg_ui["color"]};font-size:12px;margin-left:auto">'
            f'{cfg_ui["label"]}{hitl_info}</span>'
            f'</div>'
            f'{task_html}'
            f'</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
    with col_btn:
        if st.button("▶ Trigger", key=f"btn_{step_name}", disabled=is_running, use_container_width=True):
            result = api_post(f"/run/{step_name}")
            if result and "error" in result:
                st.error(result["error"])
            else:
                st.rerun()

    # ── HITL approval panel ───────────────────────────────────────────────────
    if step_status == "awaiting_approval":
        cp_label    = hitl_pending or hitl_key or "HITL"
        description = hitl_descriptions.get(cp_label, "Review the completed step output before continuing.")

        _, col_panel = st.columns([1, 9])
        with col_panel:
            with st.container(border=True):
                st.markdown(f"#### 🔶 {cp_label} — Human Review Required")
                st.markdown(description)
                st.markdown("")

                col_approve, col_reject, _ = st.columns([2, 2, 5])
                with col_approve:
                    if st.button(
                        "✅ Approve — Continue",
                        key=f"approve_{step_name}",
                        type="primary",
                        use_container_width=True,
                    ):
                        result = api_post(f"/approve/{step_name}")
                        if result and "error" in result:
                            st.error(result["error"])
                        else:
                            st.rerun()
                with col_reject:
                    if st.button(
                        "❌ Reject — Halt",
                        key=f"reject_{step_name}",
                        use_container_width=True,
                    ):
                        result = api_post(f"/reject/{step_name}")
                        if result and "error" in result:
                            st.error(result["error"])
                        else:
                            st.rerun()

st.divider()

# ---------------------------------------------------------------------------
# Logs
# ---------------------------------------------------------------------------

st.subheader("Logs")

log_col, ctrl_col = st.columns([5, 1])

with ctrl_col:
    log_limit    = st.selectbox("Show last", [50, 100, 200], index=1, key="log_limit")
    auto_refresh = st.checkbox("Auto-refresh (3s)", value=is_running or is_awaiting, key="auto_refresh")
    st.button("Refresh now", key="manual_refresh")

logs_data = api_get("/logs", {"limit": log_limit}) or {"logs": [], "total": 0}
logs      = logs_data.get("logs", [])

with log_col:
    if not logs:
        st.caption("No logs yet — start the workflow to see live output.")
    else:
        html = ""
        for entry in reversed(logs):
            ts    = entry.get("timestamp", "")[:19].replace("T", " ")
            level = entry.get("level", "info")
            step  = entry.get("step", "")
            msg   = entry.get("message", "")
            color = LOG_COLORS.get(level, "#CCC")
            step_span = f'<span class="log-step">[{step}]</span>' if step else ""
            html += (
                f'<div class="log-line">'
                f'<span class="log-ts">{ts}</span>'
                f'{step_span}'
                f'<span style="color:{color}">{msg}</span>'
                f'</div>'
            )
        st.markdown(f'<div class="log-box">{html}</div>', unsafe_allow_html=True)

    st.caption(f"Total log entries: {logs_data.get('total', 0)}")

# ---------------------------------------------------------------------------
# Auto-refresh
# ---------------------------------------------------------------------------

if auto_refresh or is_running or is_awaiting:
    time.sleep(3)
    st.rerun()
