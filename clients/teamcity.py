from __future__ import annotations

import asyncio

import httpx


class TeamCityClient:
    def __init__(self, base_url: str, token: str) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
            },
            timeout=30,
        )

    async def trigger_build(self, build_type_id: str, branch: str = "refs/heads/develop") -> dict:
        xml = f'<build branchName="{branch}"><buildType id="{build_type_id}"/></build>'
        r = await self._client.post(
            "/app/rest/buildQueue",
            content=xml.encode(),
            headers={"Content-Type": "application/xml", "Accept": "application/json"},
        )
        r.raise_for_status()
        return r.json()

    async def get_build(self, build_id: str) -> dict:
        r = await self._client.get(f"/app/rest/builds/id:{build_id}")
        r.raise_for_status()
        return r.json()

    async def poll_build(
        self,
        build_id: str,
        interval: int = 30,
        timeout: int = 1800,
        log_fn=None,
    ) -> dict:
        elapsed = 0
        while elapsed < timeout:
            build = await self.get_build(build_id)
            state = build.get("state", "")
            status = build.get("status", "")
            if state == "finished":
                return build
            if log_fn:
                log_fn("info", "cicd_push", f"TeamCity build state: {state} | status: {status} ({elapsed}s elapsed)")
            await asyncio.sleep(interval)
            elapsed += interval
        raise TimeoutError(f"Build {build_id} did not finish within {timeout}s")

    async def close(self) -> None:
        await self._client.aclose()
