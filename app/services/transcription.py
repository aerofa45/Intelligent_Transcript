from dataclasses import dataclass

from youtube_transcript_api import YouTubeTranscriptApi

from app.core.config import get_settings


@dataclass
class TranscriptChunk:
    start: float
    end: float
    text: str


def _group(raw: list[dict], target_chars: int = 900) -> list[TranscriptChunk]:
    chunks, texts = [], []
    start = end = 0.0
    for item in raw:
        if not texts:
            start = float(item["start"])
        texts.append(item["text"].strip())
        end = float(item["start"] + item.get("duration", 0))
        if sum(map(len, texts)) >= target_chars:
            chunks.append(TranscriptChunk(start, end, " ".join(texts)))
            texts = []
    if texts:
        chunks.append(TranscriptChunk(start, end, " ".join(texts)))
    return chunks


def fetch_transcript(video_id: str) -> tuple[str, list[TranscriptChunk]]:
    if not get_settings().enable_unofficial_transcripts:
        raise RuntimeError("Automatic transcript extraction is disabled")
    api = YouTubeTranscriptApi()
    transcript_list = api.list(video_id)
    try:
        transcript = transcript_list.find_transcript(["en", "en-US", "en-GB"])
    except Exception:
        transcript = next(iter(transcript_list))
    language = transcript.language_code
    fetched = transcript.fetch()
    raw = [{"start": x.start, "duration": x.duration, "text": x.text} for x in fetched]
    return language, _group(raw)
