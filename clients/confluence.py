from __future__ import annotations

import base64
import re

import httpx


class ConfluenceClient:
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

    async def get_page(self, page_id: str) -> dict:
        r = await self._client.get(
            f"/wiki/api/v2/pages/{page_id}",
            params={"body-format": "storage"},
        )
        r.raise_for_status()
        return r.json()

    async def get_page_children(self, page_id: str) -> list[dict]:
        r = await self._client.get(f"/wiki/api/v2/pages/{page_id}/children")
        r.raise_for_status()
        return r.json().get("results", [])

    @staticmethod
    def extract_text(storage_body: str) -> str:
        text = re.sub(r"<[^>]+>", " ", storage_body)
        return " ".join(text.split())

    async def close(self) -> None:
        await self._client.aclose()
