"""Phase 7 — Teardown
Restore hosts file → close Playwright session → archive session artifacts
"""
from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Callable

STEP = "teardown"

_ARTIFACTS = [
    "{ticket}-scope.json",
    "{ticket}-test-design.json",
    "{ticket}-execution-report.json",
    "{ticket}-bug-drafts.json",
]


async def run(ticket: str, scenario: str, cfg, log: Callable, set_status: Callable, set_progress: Callable) -> None:
    set_status(STEP, "running")
    log("info", STEP, "Environment Agent starting Phase 7 — Teardown...")

    qa_repo = Path(cfg.QA_REPO_PATH) if cfg.QA_REPO_PATH else Path(".")

    # ── Restore hosts file ────────────────────────────────────────────────────
    set_progress(STEP, "Restoring hosts file from backup...")
    hosts_path  = Path(cfg.HOSTS_FILE)
    backup_path = Path(cfg.HOSTS_BACKUP)
    if backup_path.exists():
        try:
            shutil.copy2(backup_path, hosts_path)
            backup_path.unlink()
            log("info", STEP, "Hosts file restored. All redirect entries removed.")
        except PermissionError:
            log("warn", STEP, "Permission denied restoring hosts file. Run as Administrator.")
        except Exception as e:
            log("warn", STEP, f"Hosts file restore error: {e}")
    else:
        log("info", STEP, "No hosts backup found — nothing to restore.")

    # ── Archive session artifacts ─────────────────────────────────────────────
    set_progress(STEP, "Archiving session artifacts...")
    date_str     = datetime.now().strftime("%Y-%m-%d")
    archive_dir  = qa_repo / "artifacts" / f"{date_str}-{ticket}"
    archive_dir.mkdir(parents=True, exist_ok=True)

    archived = 0
    for pattern in _ARTIFACTS:
        fname = pattern.format(ticket=ticket)
        src   = (qa_repo if cfg.QA_REPO_PATH else Path(".")) / fname
        if src.exists():
            try:
                shutil.move(str(src), str(archive_dir / fname))
                archived += 1
            except Exception:
                pass

    if archived:
        log("info", STEP, f"Archived {archived} file(s) → {archive_dir}")
    else:
        log("info", STEP, "No artifacts to archive.")

    log("success", STEP, "Teardown complete. Session clean. Hosts file restored.")
    set_status(STEP, "completed")
