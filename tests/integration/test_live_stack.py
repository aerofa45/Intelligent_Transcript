import os

import httpx
import pytest

BASE_URL = os.environ.get("LIVE_BASE_URL")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not BASE_URL, reason="Set LIVE_BASE_URL to test the running stack"),
]


def test_live_readiness_and_metrics():
    ready = httpx.get(f"{BASE_URL}/health/ready", timeout=10)
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready"}

    metrics = httpx.get(f"{BASE_URL}/metrics", timeout=10)
    assert metrics.status_code == 200
    assert "http_requests_total" in metrics.text
    assert "cache_operations_total" in metrics.text


def test_live_openapi_exposes_bounded_pagination():
    schema = httpx.get(f"{BASE_URL}/openapi.json", timeout=10).json()
    parameters = schema["paths"]["/api/v1/library/collections"]["get"]["parameters"]
    names = {parameter["name"] for parameter in parameters}
    assert {"limit", "offset"}.issubset(names)
