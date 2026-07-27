from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter(
    "http_requests_total", "HTTP requests", ["method", "path", "status"]
)
CACHE_OPERATIONS = Counter(
    "cache_operations_total", "Cache operations", ["namespace", "result"]
)
YOUTUBE_REQUEST_SECONDS = Histogram(
    "youtube_request_duration_seconds", "YouTube API request duration", ["endpoint"]
)
TRANSCRIPT_OUTCOMES = Counter(
    "transcript_processing_outcomes_total", "Transcript processing outcomes", ["outcome"]
)

