from app.services.youtube import YouTubeClient


def test_parse_playlist_url():
    assert YouTubeClient.parse_url("https://www.youtube.com/playlist?list=PL123") == (
        "playlist",
        "PL123",
    )


def test_parse_video_url():
    assert YouTubeClient.parse_url("https://youtu.be/abc123") == ("video", "abc123")


def test_parse_watch_url_with_playlist_prefers_playlist():
    value = "https://www.youtube.com/watch?v=abc123&list=PL123"
    assert YouTubeClient.parse_url(value) == ("playlist", "PL123")


def test_parse_plain_description_returns_none():
    assert YouTubeClient.parse_url("a course about graph algorithms") is None
