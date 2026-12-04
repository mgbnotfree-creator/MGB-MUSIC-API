import httpx


class MGBMusicAPI:
    """Drop-in async client SDK kisi bhi Telegram Music Bot ya Reseller portal ke liye."""

    def __init__(self, base_url: str, api_key: str, timeout: float = 12.0):
        self.base_url = base_url.rstrip("/")
        self.headers = {"X-API-Key": api_key}
        self._client = httpx.AsyncClient(timeout=timeout, headers=self.headers)

    async def me(self) -> dict:
        r = await self._client.get(f"{self.base_url}/api/v1/me")
        r.raise_for_status()
        return r.json()

    async def search(self, query: str, limit: int = 5, music_only: bool = True) -> list[dict]:
        r = await self._client.get(
            f"{self.base_url}/api/v1/search",
            params={"query": query, "limit": limit, "music_only": music_only},
        )
        r.raise_for_status()
        return r.json()["results"]

    async def get_track(self, video_id: str) -> dict:
        r = await self._client.get(f"{self.base_url}/api/v1/track/{video_id}")
        r.raise_for_status()
        return r.json()["track"]

    async def get_stream(self, video_id: str, media_type: str = "audio") -> dict:
        r = await self._client.get(
            f"{self.base_url}/api/v1/stream/{video_id}",
            params={"media_type": media_type},
        )
        r.raise_for_status()
        return r.json()

    async def issue_client_key(
        self,
        client_name: str,
        daily_limit: int = 500,
        valid_days: int = 30,
    ) -> dict:
        """Apni Master/Reseller key se naye client ke liye separate API key banata hai."""
        r = await self._client.post(
            f"{self.base_url}/api/v1/keys/create",
            json={
                "client_name": client_name,
                "daily_limit": daily_limit,
                "valid_days": valid_days,
            },
        )
        r.raise_for_status()
        return r.json()["key_details"]

    async def list_client_keys(self) -> list[dict]:
        r = await self._client.get(f"{self.base_url}/api/v1/keys/list")
        r.raise_for_status()
        return r.json()["keys"]

    async def revoke_client_key(self, target_key: str) -> dict:
        r = await self._client.delete(f"{self.base_url}/api/v1/keys/revoke/{target_key}")
        r.raise_for_status()
        return r.json()

    async def close(self):
        await self._client.aclose()
