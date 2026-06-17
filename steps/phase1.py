"""Phase 1 — Requirement Intake
Jira ticket → Confluence pages → Claude extracts ACs → scope.json
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

STEP = "requirement_intake"


async def run(ticket: str, scenario: str, cfg, log: Callable, set_status: Callable, set_progress: Callable) -> None:
    set_status(STEP, "running")
    log("info", STEP, "Requirement Analyst Agent starting Phase 1...")

    project      = ticket.split("-")[0].upper() if ticket and "-" in ticket else "CMS"
    ticket_data: dict = {}
    conf_texts: list[str] = []

    # ── Jira ticket ───────────────────────────────────────────────────────────
    if cfg.JIRA_BASE_URL and cfg.JIRA_API_TOKEN:
        from clients.jira import JiraClient
        from clients.confluence import ConfluenceClient
        jira = JiraClient(cfg.JIRA_BASE_URL, cfg.JIRA_EMAIL, cfg.JIRA_API_TOKEN)
        try:
            set_progress(STEP, f"Fetching Jira ticket {ticket}...")
            log("info", STEP, f"Fetching Jira ticket {ticket}...")
            ticket_data = await jira.get_ticket(ticket)
            log("info", STEP, f"Ticket: {ticket_data.get('fields', {}).get('summary', '')}")

            # ── Confluence pages ──────────────────────────────────────────────
            set_progress(STEP, "Fetching linked Confluence pages...")
            log("info", STEP, "Fetching linked Confluence pages...")
            remote_links = await jira.get_remote_links(ticket)
            conf_urls = [
                lnk["object"]["url"]
                for lnk in remote_links
                if "confluence" in lnk.get("object", {}).get("url", "")
            ]
            log("info", STEP, f"Found {len(conf_urls)} linked Confluence page(s).")
            if conf_urls:
                conf = ConfluenceClient(cfg.JIRA_BASE_URL, cfg.JIRA_EMAIL, cfg.JIRA_API_TOKEN)
                try:
                    for url in conf_urls[:3]:
                        try:
                            page_id = url.rstrip("/").split("/")[-1]
                            page    = await conf.get_page(page_id)
                            raw     = page.get("body", {}).get("storage", {}).get("value", "")
                            conf_texts.append(conf.extract_text(raw)[:2000])
                        except Exception:
                            pass
                finally:
                    await conf.close()
        except Exception as e:
            log("warn", STEP, f"Jira/Confluence error: {e}")
        finally:
            await jira.close()
    else:
        log("warn", STEP, f"[SIMULATED] Jira not configured — placeholder data for {ticket}.")
        ticket_data = {
            "fields": {
                "summary": f"Feature: {ticket}",
                "description": "Placeholder. Set JIRA_BASE_URL and JIRA_API_TOKEN in .env.",
            }
        }

    # ── Claude: extract ACs ───────────────────────────────────────────────────
    fields      = ticket_data.get("fields", {})
    summary     = fields.get("summary", ticket)
    description = str(fields.get("description", ""))
    context     = "\n\n".join(conf_texts)
    scope: dict = {}

    if cfg.ANTHROPIC_API_KEY:
        import anthropic
        set_progress(STEP, "Extracting acceptance criteria with Claude...")
        log("info", STEP, "Extracting acceptance criteria via Claude...")
        client = anthropic.Anthropic(api_key=cfg.ANTHROPIC_API_KEY)
        prompt = f"""You are a QA Requirements Analyst. Extract structured scope from this Jira ticket.

Ticket: {ticket}
Summary: {summary}
Description: {description}
Confluence context: {context}

Return ONLY a JSON object:
{{
  "acceptance_criteria": ["<testable statement>", ...],
  "edge_cases": ["..."],
  "affected_components": ["..."],
  "out_of_scope": ["..."],
  "risk_areas": ["..."]
}}"""
        try:
            msg   = client.messages.create(
                model="claude-sonnet-4-6",
                max_tokens=1024,
                messages=[{"role": "user", "content": prompt}],
            )
            scope = json.loads(msg.content[0].text)
            log("info", STEP, f"Extracted {len(scope.get('acceptance_criteria', []))} ACs, "
                              f"{len(scope.get('risk_areas', []))} risk areas.")
        except Exception as e:
            log("warn", STEP, f"Claude extraction failed: {e}")
    else:
        log("warn", STEP, "[SIMULATED] Anthropic not configured — placeholder scope.")
        scope = {
            "acceptance_criteria": [f"AC-{i+1} for {ticket}" for i in range(4)],
            "edge_cases": ["Empty state", "Network timeout"],
            "affected_components": [project],
            "out_of_scope": [],
            "risk_areas": ["Auth flow", "Data validation"],
        }

    # ── Save scope ────────────────────────────────────────────────────────────
    set_progress(STEP, f"Saving scope to {ticket}-scope.json...")
    scope_path = Path(cfg.QA_REPO_PATH or ".") / f"{ticket}-scope.json"
    try:
        scope_path.write_text(json.dumps(scope, indent=2))
        log("info", STEP, f"Scope saved → {scope_path}")
    except Exception as e:
        log("warn", STEP, f"Could not save scope: {e}")

    log("success", STEP, "Requirement analysis complete.")
    log("warn", STEP, "CP-1: Awaiting human scope confirmation — ACs, out-of-scope, risk areas.")
    set_status(STEP, "awaiting_approval", hitl="CP-1")
