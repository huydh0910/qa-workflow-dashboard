from __future__ import annotations

import asyncio

import httpx

_API = "https://api.github.com"


class GitHubClient:
    def __init__(self, token: str, owner: str) -> None:
        self.owner = owner
        self._client = httpx.AsyncClient(
            base_url=_API,
            headers={
                "Authorization": f"token {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=30,
        )

    async def sync_branch(self, repo: str, head: str, base: str = "develop") -> int:
        """POST /repos/{owner}/{repo}/merges — returns HTTP status code.
        201 = merged, 204 = already up-to-date, 409 = conflict."""
        r = await self._client.post(
            f"/repos/{self.owner}/{repo}/merges",
            json={
                "base": base,
                "head": head,
                "commit_message": f"Sync {head} with {base}",
            },
        )
        return r.status_code

    async def trigger_workflow(
        self,
        repo: str,
        workflow_id: str,
        ref: str,
        inputs: dict | None = None,
    ) -> None:
        r = await self._client.post(
            f"/repos/{self.owner}/{repo}/actions/workflows/{workflow_id}/dispatches",
            json={"ref": ref, "inputs": inputs or {}},
        )
        r.raise_for_status()

    async def poll_workflow_run(
        self,
        repo: str,
        workflow_id: str,
        ref: str,
        interval: int = 30,
        timeout: int = 1800,
    ) -> dict:
        elapsed = 0
        while elapsed < timeout:
            r = await self._client.get(
                f"/repos/{self.owner}/{repo}/actions/runs",
                params={"workflow_id": workflow_id, "branch": ref, "per_page": 1},
            )
            r.raise_for_status()
            runs = r.json().get("workflow_runs", [])
            if runs and runs[0].get("status") == "completed":
                return runs[0]
            await asyncio.sleep(interval)
            elapsed += interval
        raise TimeoutError(f"Workflow {workflow_id} on {ref} did not complete within {timeout}s")

    async def close(self) -> None:
        await self._client.aclose()
