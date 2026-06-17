from __future__ import annotations

import base64

import httpx


class JiraClient:
    def __init__(self, base_url: str, email: str, token: str) -> None:
        creds = base64.b64encode(f"{email}:{token}".encode()).decode()
        self._client = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "Authorization": f"Basic {creds}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            timeout=30,
        )

    async def get_ticket(self, key: str) -> dict:
        r = await self._client.get(f"/rest/api/3/issue/{key}")
        r.raise_for_status()
        return r.json()

    async def get_remote_links(self, key: str) -> list[dict]:
        r = await self._client.get(f"/rest/api/3/issue/{key}/remotelink")
        r.raise_for_status()
        return r.json()

    async def post_comment(self, key: str, text: str) -> dict:
        r = await self._client.post(
            f"/rest/api/3/issue/{key}/comment",
            json={
                "body": {
                    "type": "doc",
                    "version": 1,
                    "content": [{"type": "paragraph", "content": [{"type": "text", "text": text}]}],
                }
            },
        )
        r.raise_for_status()
        return r.json()

    async def create_bug(
        self,
        project_key: str,
        summary: str,
        description: str,
        priority: str = "Medium",
        issue_type_id: str = "10001",
    ) -> dict:
        r = await self._client.post(
            "/rest/api/3/issue",
            json={
                "fields": {
                    "project": {"key": project_key},
                    "summary": summary,
                    "description": {
                        "type": "doc",
                        "version": 1,
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": description}]}],
                    },
                    "issuetype": {"id": issue_type_id},
                    "priority": {"name": priority},
                }
            },
        )
        r.raise_for_status()
        return r.json()

    async def transition_issue(self, key: str, transition_id: str) -> None:
        r = await self._client.post(
            f"/rest/api/3/issue/{key}/transitions",
            json={"transition": {"id": transition_id}},
        )
        r.raise_for_status()

    async def close(self) -> None:
        await self._client.aclose()
