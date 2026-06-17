"""Phase 0 — Environment Setup
GitHub branch sync → container build → EC2 deploy → hosts file → Playwright title verify
"""
from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Callable

STEP = "environment_setup"
_REPO_MAP = {
    "CMS": ("cms-repo", "build-container.yml", "live.yourapp.com"),
    "EM":  ("em-repo",  "build-em.yml",         "enquiry.yourapp.com"),
    "CRM": ("crm-repo", None,                   None),
}


async def run(ticket: str, scenario: str, cfg, log: Callable, set_status: Callable, set_progress: Callable) -> None:
    set_status(STEP, "running")
    log("info", STEP, "Environment Agent starting Phase 0...")

    project  = ticket.split("-")[0].upper() if ticket and "-" in ticket else "CMS"
    repo, workflow_id, hosts_entry = _REPO_MAP.get(project, _REPO_MAP["CMS"])
    branch   = f"feature/{ticket}" if ticket else "develop"
    ec2_ip   = cfg.EC2_EM_IP if project == "EM" else cfg.EC2_IP

    # ── GitHub branch sync + Actions build ───────────────────────────────────
    if cfg.GITHUB_TOKEN and cfg.GITHUB_OWNER:
        from clients.github import GitHubClient
        gh = GitHubClient(cfg.GITHUB_TOKEN, cfg.GITHUB_OWNER)
        try:
            set_progress(STEP, f"Syncing {branch} with develop...")
            log("info", STEP, f"Syncing {branch} with develop via GitHub Merges API...")
            code = await gh.sync_branch(repo, branch)
            if code == 409:
                log("error", STEP, "Branch conflict (HTTP 409). CP-0A: Notifying developer team.")
                if cfg.JIRA_BASE_URL and cfg.JIRA_API_TOKEN:
                    from clients.jira import JiraClient
                    jira = JiraClient(cfg.JIRA_BASE_URL, cfg.JIRA_EMAIL, cfg.JIRA_API_TOKEN)
                    await jira.post_comment(
                        ticket,
                        f"[QA Automation] Branch conflict on {branch}. Please resolve conflicts with develop.",
                    )
                    await jira.close()
                set_status(STEP, "failed", hitl="CP-0A")
                return
            log("info", STEP, f"Branch sync: HTTP {code} ({'up-to-date' if code == 204 else 'merged'}).")

            if workflow_id:
                set_progress(STEP, f"Triggering GitHub Actions build ({workflow_id})...")
                log("info", STEP, f"Triggering GitHub Actions: {workflow_id}...")
                await gh.trigger_workflow(repo, workflow_id, branch)
                set_progress(STEP, "Polling GitHub Actions run (every 30s)...")
                log("info", STEP, "Polling run status every 30s (timeout 30min)...")
                run_result = await gh.poll_workflow_run(repo, workflow_id, branch, interval=30, timeout=1800)
                log("info", STEP, f"Workflow run: {run_result.get('conclusion', 'unknown')}.")
        except TimeoutError:
            log("error", STEP, "GitHub Actions run timed out.")
            set_status(STEP, "failed")
            return
        except Exception as e:
            log("warn", STEP, f"GitHub error: {e}. Continuing.")
        finally:
            await gh.close()
    else:
        log("warn", STEP, "[SIMULATED] GitHub not configured — skipping branch sync and build trigger.")
        await asyncio.sleep(1)

    # ── EC2 SSH deploy ────────────────────────────────────────────────────────
    if ec2_ip and cfg.EC2_SSH_KEY_PATH:
        try:
            import paramiko
            set_progress(STEP, f"Deploying to EC2 via SSH ({ec2_ip})...")
            log("info", STEP, f"SSH-connecting to EC2 ({ec2_ip})...")
            key    = paramiko.RSAKey.from_private_key_file(cfg.EC2_SSH_KEY_PATH)
            client = paramiko.SSHClient()
            client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            client.connect(ec2_ip, username=cfg.EC2_USER, pkey=key, timeout=30)
            cmd = "docker pull latest && docker-compose up -d"
            log("info", STEP, f"Running: {cmd}")
            _, stdout, stderr = client.exec_command(cmd)
            exit_code = stdout.channel.recv_exit_status()
            client.close()
            if exit_code != 0:
                log("error", STEP, f"EC2 deploy failed (exit {exit_code}): {stderr.read().decode()}")
                set_status(STEP, "failed")
                return
            log("info", STEP, "EC2 deploy complete.")
        except Exception as e:
            log("warn", STEP, f"EC2 SSH error: {e}. Continuing.")
    else:
        log("warn", STEP, "[SIMULATED] EC2 not configured — skipping SSH deploy.")
        await asyncio.sleep(1)

    # ── Health check ──────────────────────────────────────────────────────────
    if hosts_entry:
        check_url = f"https://{hosts_entry}"
        set_progress(STEP, f"Health-checking {hosts_entry} (every 15s, timeout 5min)...")
        log("info", STEP, f"Health-checking {check_url} (every 15s, timeout 5min)...")
        try:
            import httpx as _httpx
            deadline = asyncio.get_event_loop().time() + 300
            async with _httpx.AsyncClient(verify=False, timeout=10) as hc:
                while asyncio.get_event_loop().time() < deadline:
                    try:
                        r = await hc.get(check_url)
                        if r.status_code == 200:
                            log("info", STEP, f"HTTP 200 — {check_url} is live.")
                            break
                    except Exception:
                        pass
                    await asyncio.sleep(15)
                else:
                    log("warn", STEP, "Health check timed out. Continuing.")
        except Exception as e:
            log("warn", STEP, f"Health check error: {e}")

    # ── Hosts file backup + redirect ──────────────────────────────────────────
    hosts_path  = Path(cfg.HOSTS_FILE)
    backup_path = Path(cfg.HOSTS_BACKUP)
    if hosts_entry and ec2_ip:
        set_progress(STEP, "Updating hosts file with redirect entry...")
        try:
            if hosts_path.exists():
                shutil.copy2(hosts_path, backup_path)
                log("info", STEP, f"Hosts file backed up → {backup_path}")
                with open(hosts_path, "a") as f:
                    f.write(f"\n{ec2_ip}  {hosts_entry}\n")
                log("info", STEP, f"Added redirect: {ec2_ip}  {hosts_entry}")
            else:
                log("warn", STEP, f"Hosts file not found at {hosts_path}.")
        except PermissionError:
            log("warn", STEP, "Permission denied writing hosts file. Run terminal as Administrator.")
        except Exception as e:
            log("warn", STEP, f"Hosts file error: {e}")

    # ── Playwright title verification ─────────────────────────────────────────
    if hosts_entry:
        check_url = f"https://{hosts_entry}"
        set_progress(STEP, f"Verifying environment title via Playwright...")
        try:
            from playwright.async_api import async_playwright
            log("info", STEP, f"Playwright: navigating to {check_url} for title verification...")
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                page    = await browser.new_page()
                await page.goto(check_url, timeout=30000)
                title = await page.title()
                await browser.close()
            if title.startswith("QA environment - "):
                log("success", STEP, f'Title confirmed: "{title}".')
            else:
                log("error", STEP, f'Title mismatch: "{title}". Restoring hosts file.')
                try:
                    if backup_path.exists():
                        shutil.copy2(backup_path, hosts_path)
                except Exception:
                    pass
                set_status(STEP, "failed")
                return
        except ImportError:
            log("warn", STEP, "[SIMULATED] Playwright not installed. Run: playwright install chromium")
        except Exception as e:
            log("warn", STEP, f"Playwright title check error: {e}")
    else:
        log("warn", STEP, "[SIMULATED] No hosts entry for this project — skipping title verify.")

    log("warn", STEP, "CP-0: Awaiting human confirmation — page title, container hash, EC2 URL.")
    set_status(STEP, "awaiting_approval", hitl="CP-0")
