from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.core.config import get_settings
from app.core.metrics import YOUTUBE_REQUEST_SECONDS

BASE = "https://www.googleapis.com/youtube/v3"


@dataclass
class YouTubeClient:
    api_key: str

    @classmethod
    def from_settings(cls) -> "YouTubeClient":
        return cls(get_settings().youtube_api_key)

    def _require_key(self) -> None:
        if not self.api_key:
            raise RuntimeError("YOUTUBE_API_KEY is not configured")

    async def _get(self, endpoint: str, params: dict) -> dict:
        self._require_key()
        return await self._request(endpoint, params)

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(min=1, max=8),
        retry=retry_if_exception_type(httpx.TransportError),
        reraise=True,
    )
    async def _request(self, endpoint: str, params: dict) -> dict:
        params["key"] = self.api_key
        with YOUTUBE_REQUEST_SECONDS.labels(endpoint).time():
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(f"{BASE}/{endpoint}", params=params)
                response.raise_for_status()
                return response.json()

    @staticmethod
    def parse_url(value: str) -> tuple[str, str] | None:
        try:
            parsed = urlparse(value)
            qs = parse_qs(parsed.query)
            if "list" in qs:
                return "playlist", qs["list"][0]
            if "v" in qs:
                return "video", qs["v"][0]
            if parsed.netloc == "youtu.be" and parsed.path.strip("/"):
                return "video", parsed.path.strip("/")
        except ValueError:
            return None
        return None

    async def discover(self, query: str, max_results: int = 5) -> list[dict]:
        direct = self.parse_url(query)
        if direct:
            kind, youtube_id = direct
            return [await self.lookup(kind, youtube_id)]
        data = await self._get(
            "search",
            {"part": "snippet", "q": query, "type": "playlist,video", "maxResults": max_results},
        )
        candidates = []
        playlist_ids = []
        for item in data.get("items", []):
            kind = item["id"]["kind"].split("#")[-1]
            youtube_id = item["id"].get("playlistId") or item["id"].get("videoId")
            snippet = item["snippet"]
            candidate = {
                "kind": kind,
                "youtube_id": youtube_id,
                "title": snippet.get("title", ""),
                "channel_title": snippet.get("channelTitle", ""),
                "description": snippet.get("description", ""),
                "thumbnail_url": snippet.get("thumbnails", {}).get("high", {}).get("url", ""),
                "video_count": None,
            }
            candidates.append(candidate)
            if kind == "playlist":
                playlist_ids.append(youtube_id)
        if playlist_ids:
            details = await self._get(
                "playlists", {"part": "contentDetails", "id": ",".join(playlist_ids)}
            )
            counts = {
                x["id"]: x["contentDetails"].get("itemCount", 0) for x in details.get("items", [])
            }
            for candidate in candidates:
                if candidate["kind"] == "playlist":
                    candidate["video_count"] = counts.get(candidate["youtube_id"])
        return candidates

    async def lookup(self, kind: str, youtube_id: str) -> dict:
        endpoint = "playlists" if kind == "playlist" else "videos"
        part = "snippet,contentDetails"
        data = await self._get(endpoint, {"part": part, "id": youtube_id})
        if not data.get("items"):
            raise ValueError(f"YouTube {kind} not found")
        item = data["items"][0]
        snippet = item["snippet"]
        return {
            "kind": kind,
            "youtube_id": youtube_id,
            "title": snippet.get("title", ""),
            "channel_title": snippet.get("channelTitle", ""),
            "description": snippet.get("description", ""),
            "thumbnail_url": snippet.get("thumbnails", {}).get("high", {}).get("url", ""),
            "video_count": item.get("contentDetails", {}).get("itemCount")
            if kind == "playlist"
            else None,
        }

    async def playlist_items(self, playlist_id: str, max_items: int) -> list[dict]:
        items, token = [], None
        while len(items) < max_items:
            params = {"part": "snippet,contentDetails", "playlistId": playlist_id, "maxResults": 50}
            if token:
                params["pageToken"] = token
            data = await self._get("playlistItems", params)
            for item in data.get("items", []):
                snippet = item["snippet"]
                video_id = item["contentDetails"].get("videoId")
                if video_id:
                    items.append(
                        {
                            "youtube_video_id": video_id,
                            "title": snippet.get("title", ""),
                            "description": snippet.get("description", ""),
                            "position": snippet.get("position", len(items)),
                            "thumbnail_url": snippet.get("thumbnails", {})
                            .get("high", {})
                            .get("url", ""),
                        }
                    )
            token = data.get("nextPageToken")
            if not token:
                break
        return items[:max_items]
