import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import BackgroundTasks, FastAPI, HTTPException
from pydantic import BaseModel

from config import Config
import steps

app = FastAPI(title="QA Workflow Dashboard API")
cfg = Config()

STATE_FILE = Path("workflow_state.json")

STEP_ORDER = [
    "environment_setup",
    "requirement_intake",
    "test_design",
    "test_implementation",
    "local_execution",
    "bug_reporting",
    "cicd_push",
    "teardown",
]

STEP_LABELS = {
    "environment_setup":   "Phase 0 — Environment Setup",
    "requirement_intake":  "Phase 1 — Requirement Intake",
    "test_design":         "Phase 2 — Test Design",
    "test_implementation": "Phase 3 — Test Implementation",
    "local_execution":     "Phase 4 — Local Execution",
    "bug_reporting":       "Phase 5 — Bug Reporting",
    "cicd_push":           "Phase 6 — CI/CD Push",
    "teardown":            "Phase 7 — Teardown",
}

STEP_AGENTS = {
    "environment_setup":   "Environment Agent",
    "requirement_intake":  "Requirement Analyst",
    "test_design":         "Test Design Agent",
    "test_implementation": "Test Implementation Agent",
    "local_execution":     "Execution Agent + Script Healer",
    "bug_reporting":       "Bug Reporter Agent",
    "cicd_push":           "CI/CD Agent",
    "teardown":            "Environment Agent",
}

STEP_HITL = {
    "environment_setup":   "CP-0",
    "requirement_intake":  "CP-1",
    "test_design":         "CP-2",
    "test_implementation": "CP-3",
    "local_execution":     "CP-5",
    "bug_reporting":       "CP-6",
    "cicd_push":           "CP-7 + CP-8",
    "teardown":            None,
}


def default_state() -> dict:
    return {
        "steps": {
            step: {
                "status":       "pending",
                "start_time":   None,
                "end_time":     None,
                "duration":     None,
                "hitl_pending": None,
            }
            for step in STEP_ORDER
        },
        "logs":             [],
        "current_run":      None,
        "workflow_started": None,
        "jira_ticket":      None,
        "scenario":         "A",
    }


state: dict = default_state()


def save_state() -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2))


def load_state() -> None:
    global state
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text())
        except Exception:
            state = default_state()


load_state()


def add_log(level: str, step: str, message: str) -> None:
    entry = {
        "timestamp": datetime.now().isoformat(),
        "level":     level,
        "step":      step,
        "message":   message,
    }
    state["logs"].append(entry)
    if len(state["logs"]) > 500:
        state["logs"] = state["logs"][-500:]
    save_state()


def set_step_status(step: str, status: str, hitl: Optional[str] = None) -> None:
    s = state["steps"][step]
    s["status"] = status
    if status == "running":
        s["start_time"]   = datetime.now().isoformat()
        s["end_time"]     = None
        s["duration"]     = None
        s["hitl_pending"] = None
    elif status in ("completed", "failed", "skipped"):
        s["end_time"] = datetime.now().isoformat()
        if s["start_time"]:
            start = datetime.fromisoformat(s["start_time"])
            end   = datetime.fromisoformat(s["end_time"])
            s["duration"] = round((end - start).total_seconds(), 1)
        s["hitl_pending"] = hitl
    save_state()


# ---------------------------------------------------------------------------
# Step runners — delegate to real step modules
# ---------------------------------------------------------------------------

def _step_kwargs() -> dict:
    return dict(
        ticket=state.get("jira_ticket", ""),
        scenario=state.get("scenario", "A"),
        cfg=cfg,
        log=add_log,
        set_status=set_step_status,
    )


STEP_RUNNERS = {
    "environment_setup":   lambda: steps.phase0(**_step_kwargs()),
    "requirement_intake":  lambda: steps.phase1(**_step_kwargs()),
    "test_design":         lambda: steps.phase2(**_step_kwargs()),
    "test_implementation": lambda: steps.phase3(**_step_kwargs()),
    "local_execution":     lambda: steps.phase4(**_step_kwargs()),
    "bug_reporting":       lambda: steps.phase5(**_step_kwargs()),
    "cicd_push":           lambda: steps.phase6(**_step_kwargs()),
    "teardown":            lambda: steps.phase7(**_step_kwargs()),
}


async def _run_full_workflow() -> None:
    state["current_run"]      = "full"
    state["workflow_started"] = datetime.now().isoformat()
    save_state()
    add_log("info", "orchestrator", f"Full workflow started — Scenario {state.get('scenario', 'A')}: {state.get('jira_ticket', '(no ticket)')}")
    try:
        for step in STEP_ORDER:
            current = state["steps"][step]["status"]
            if current in ("completed", "skipped"):
                add_log("info", "orchestrator", f"Skipping {step} (already {current})")
                continue
            try:
                await STEP_RUNNERS[step]()
            except Exception as exc:
                set_step_status(step, "failed")
                add_log("error", step, f"Step failed: {exc}")
                add_log("error", "orchestrator", f"Workflow halted at {step}.")
                return
    finally:
        state["current_run"] = None
        save_state()
    add_log("success", "orchestrator", "Full workflow completed successfully!")


async def _run_single_step(step_name: str) -> None:
    state["current_run"] = step_name
    save_state()
    try:
        set_step_status(step_name, "pending")
        await STEP_RUNNERS[step_name]()
    except Exception as exc:
        set_step_status(step_name, "failed")
        add_log("error", step_name, f"Step failed: {exc}")
    finally:
        state["current_run"] = None
        save_state()


# ---------------------------------------------------------------------------
# API endpoints
# ---------------------------------------------------------------------------

@app.get("/status")
async def get_status():
    return {
        "steps":            state["steps"],
        "current_run":      state["current_run"],
        "workflow_started": state["workflow_started"],
        "jira_ticket":      state["jira_ticket"],
        "scenario":         state["scenario"],
        "step_labels":      STEP_LABELS,
        "step_agents":      STEP_AGENTS,
        "step_hitl":        STEP_HITL,
        "step_order":       STEP_ORDER,
    }


@app.get("/logs")
async def get_logs(limit: int = 100):
    logs = state["logs"]
    return {
        "logs":  logs[-limit:] if limit < len(logs) else logs,
        "total": len(logs),
    }


@app.get("/health")
async def get_health():
    return cfg.health()


@app.post("/run/full")
async def trigger_full_workflow(background_tasks: BackgroundTasks):
    if state["current_run"]:
        raise HTTPException(409, f"Already running: {state['current_run']}")
    background_tasks.add_task(_run_full_workflow)
    return {"status": "started"}


@app.post("/run/{step_name}")
async def trigger_step(step_name: str, background_tasks: BackgroundTasks):
    if step_name not in STEP_RUNNERS:
        raise HTTPException(404, f"Unknown step: {step_name}")
    if state["current_run"]:
        raise HTTPException(409, f"Already running: {state['current_run']}")
    background_tasks.add_task(_run_single_step, step_name)
    return {"status": "started", "step": step_name}


class TicketPayload(BaseModel):
    ticket: str
    scenario: str = "A"


@app.post("/set-ticket")
async def set_ticket(body: TicketPayload):
    state["jira_ticket"] = body.ticket
    state["scenario"]    = body.scenario
    save_state()
    return {"status": "ok"}


@app.post("/reset")
async def reset_workflow():
    global state
    if state["current_run"]:
        raise HTTPException(409, "Cannot reset while workflow is running")
    state = default_state()
    save_state()
    return {"status": "reset"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
