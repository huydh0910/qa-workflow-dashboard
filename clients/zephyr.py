from __future__ import annotations

from typing import Any

import httpx

_BASE = "https://api.zephyrscale.smartbear.com/v2"


class ZephyrClient:
    def __init__(self, token: str) -> None:
        self._client = httpx.AsyncClient(
            base_url=_BASE,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            timeout=30,
        )

    async def create_test_case(
        self,
        project_key: str,
        name: str,
        objective: str = "",
        folder: str = "/Automated/Cypress",
    ) -> dict:
        r = await self._client.post(
            "/testcases",
            json={
                "projectKey": project_key,
                "name": name,
                "objective": objective,
                "folder": {"path": folder},
                "status": "Approved",
            },
        )
        r.raise_for_status()
        return r.json()

    async def create_test_plan(self, project_key: str, name: str) -> dict:
        r = await self._client.post(
            "/testplans",
            json={"projectKey": project_key, "name": name},
        )
        r.raise_for_status()
        return r.json()

    async def create_test_cycle(
        self,
        project_key: str,
        name: str,
        plan_key: str | None = None,
    ) -> dict:
        payload: dict[str, Any] = {"projectKey": project_key, "name": name}
        if plan_key:
            payload["testPlanKey"] = plan_key
        r = await self._client.post("/testcycles", json=payload)
        r.raise_for_status()
        return r.json()

    async def create_execution(
        self,
        project_key: str,
        test_case_key: str,
        cycle_key: str,
        status: str = "NOT_EXECUTED",
    ) -> dict:
        r = await self._client.post(
            "/testexecutions",
            json={
                "projectKey": project_key,
                "testCaseKey": test_case_key,
                "testCycleKey": cycle_key,
                "statusName": status,
            },
        )
        r.raise_for_status()
        return r.json()

    async def update_execution(
        self,
        execution_id: str,
        status: str,
        comment: str = "",
    ) -> dict:
        r = await self._client.patch(
            f"/testexecutions/{execution_id}",
            json={"statusName": status, "comment": comment},
        )
        r.raise_for_status()
        return r.json()

    async def close(self) -> None:
        await self._client.aclose()
