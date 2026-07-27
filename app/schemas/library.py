from pydantic import BaseModel, Field


class DiscoveryRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)
    max_results: int = Field(default=5, ge=1, le=10)


class Candidate(BaseModel):
    kind: str
    youtube_id: str
    title: str
    channel_title: str
    description: str = ""
    thumbnail_url: str = ""
    video_count: int | None = None


class ConfirmPlaylistRequest(BaseModel):
    youtube_playlist_id: str
    expected_title: str | None = None


class ConfirmImportRequest(BaseModel):
    kind: str = Field(pattern="^(video|playlist)$")
    youtube_id: str = Field(min_length=3, max_length=128)
    expected_title: str = Field(min_length=1, max_length=500)
    skip_unavailable: bool = True


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    collection_id: str | None = None
    limit: int = Field(default=8, ge=1, le=20)


class SearchHit(BaseModel):
    collection_id: str
    collection_title: str
    video_id: str
    video_title: str
    youtube_video_id: str
    start_seconds: float
    end_seconds: float
    text: str
    score: float
    watch_url: str
