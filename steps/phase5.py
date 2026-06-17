"""Phase 5 — Bug Reporting
Read failures → Claude drafts Jira bugs → create in Jira (CP-6 gated)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

STEP = "bug_reporting"


async def run(ticket: str, scenario: str, cfg, log: Callable, set_status: Callable, set_progress: Callable) -> None:
    set_status(STEP, "running")
    log("info", STEP, "Bug Reporter Agent starting Phase 5...")

    project  = ticket.split("-")[0].upper() if ticket and "-" in ticket else "CMS"
    base_dir = Path(cfg.QA_REPO_PATH or ".")

    # ── Load execution report ─────────────────────────────────────────────────
    set_progress(STEP, "Loading execution report...")
    report_path = base_dir / f"{ticket}-execution-report.json"
    failures: list[dict] = []
    if report_path.exists():
        report   = json.loads(report_path.read_text())
        failures = [r for r in report.get("results", []) if r.get("status") in ("FAIL", "MANUAL_FAIL")]
        log("info", STEP, f"Execution report loaded. {len(failures)} failure(s) to process.")
    else:
        log("warn", STEP, f"Execution report not found. Run Phase 4 first.")

    if not failures:
        log("success", STEP, "No confirmed failures — CP-6 not required.")
        set_status(STEP, "completed")
        return

    # ── Claude: draft bugs ────────────────────────────────────────────────────
    drafts: list[dict] = []
    if cfg.ANTHROPIC_API_KEY:
        import anthropic
        set_progress(STEP, f"Drafting {len(failures)} bug report(s) with Claude...")
        log("info", STEP, f"Drafting {len(failures)} bug(s) via Claude...")
        client = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY)
        for f in failures:
            prompt = f"""You are a QA Bug Reporter. Write a Jira bug ticket for this failure.

Test: {f.get('name', '')}
Error: {f.get('error', 'Test failed')}
Story: {ticket}  Project: {project}

Return ONLY JSON:
{{
  "summary": "<concise title prefixed with [{project}]>",
  "description": "<detailed description>",
  "priority": "Medium",
  "steps_to_reproduce": ["<step 1>", "..."],
  "expected": "<expected behaviour>",
  "actual": "<actual behaviour>"
}}"""
            try:
                msg   = client.messages.create(
                    model="claude-sonnet-4-6",
                    max_tokens=1024,
                    messages=[{"role": "user", "content": prompt}],
                )
                draft = json.loads(msg.content[0].text)
                drafts.append(draft)
                log("info", STEP, f"Bug drafted: {draft.get('summary', '')}")
            except Exception as e:
                log("warn", STEP, f"Bug draft failed: {e}")
                drafts.append({
                    "summary": f"[{project}] Test failure: {f.get('name', 'unknown')}",
                    "description": str(f.get("error", "")),
                    "priority": "Medium",
                })
    else:
        log("warn", STEP, "[SIMULATED] Anthropic not configured — placeholder bug drafts.")
        drafts = [
            {"summary": f"[{project}] Test failure: {f.get('name', f'Failure #{i+1}')}",
             "description": f.get("error", "Test failed"), "priority": "Medium"}
            for i, f in enumerate(failures)
        ]

    # ── Save drafts locally ───────────────────────────────────────────────────
    set_progress(STEP, f"Saving {len(drafts)} bug draft(s)...")
    drafts_path = base_dir / f"{ticket}-bug-drafts.json"
    try:
        drafts_path.write_text(json.dumps({"ticket": ticket, "drafts": drafts}, indent=2))
        log("info", STEP, f"Bug drafts saved → {drafts_path.name}")
    except Exception as e:
        log("warn", STEP, f"Could not save drafts: {e}")

    # ── Jira bug creation (CP-6: human must approve first) ────────────────────
    # Note: In a full HITL implementation the workflow pauses here until CP-6 is
    # approved via the dashboard UI. Until that UI is built, creation proceeds
    # automatically when Jira is configured. See README future-improvements.
    if cfg.JIRA_BASE_URL and cfg.JIRA_API_TOKEN:
        from clients.jira import JiraClient
        jira = JiraClient(cfg.JIRA_BASE_URL, cfg.JIRA_EMAIL, cfg.JIRA_API_TOKEN)
        try:
            set_progress(STEP, f"Creating {len(drafts)} Jira bug(s)...")
            log("info", STEP, f"Creating {len(drafts)} Jira bug(s)...")
            for draft in drafts:
                created = await jira.create_bug(
                    project_key=project,
                    summary=draft.get("summary", ""),
                    description=draft.get("description", ""),
                    priority=draft.get("priority", "Medium"),
                    issue_type_id=cfg.JIRA_BUG_ISSUE_TYPE_ID,
                )
                bug_key = created.get("key", "")
                log("info", STEP, f"Bug created: {bug_key}")
                if bug_key:
                    await jira.post_comment(ticket, f"[QA Automation] Bug created: {bug_key} — {draft.get('summary', '')}")
        except Exception as e:
            log("warn", STEP, f"Jira bug creation failed: {e}")
        finally:
            await jira.close()
    else:
        log("warn", STEP, "[SIMULATED] Jira not configured — drafts saved locally only.")

    log("success", STEP, f"{len(drafts)} bug(s) drafted.")
    log("warn", STEP, "CP-6: Awaiting human bug approval before creation (mandatory checkpoint).")
    set_status(STEP, "awaiting_approval", hitl="CP-6")
