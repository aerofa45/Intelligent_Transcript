from app.services.transcription import _group


def test_group_preserves_timestamp_boundaries_and_text():
    chunks = _group(
        [
            {"start": 1.5, "duration": 2.0, "text": "First"},
            {"start": 3.5, "duration": 1.5, "text": "second"},
        ],
        target_chars=100,
    )
    assert len(chunks) == 1
    assert chunks[0].start == 1.5
    assert chunks[0].end == 5.0
    assert chunks[0].text == "First second"
