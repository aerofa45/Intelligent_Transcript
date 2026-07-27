# Video Knowledge architecture

## Runtime services

- `nginx`: local reverse proxy on port 80.
- `api`: FastAPI application and static browser UI on port 8000.
- `worker`: Celery transcript-processing worker.
- `redis`: disposable API rate limits, discovery/search caches, and transcript circuit state.
- `redis-queue`: isolated Celery broker/result storage for durable job traffic.
- `postgres`: PostgreSQL 16 with pgvector; durable application and transcript data.
- `prometheus` (optional profile): scrapes application metrics on port 9090.
- `grafana` (optional profile): serves a provisioned local dashboard on port 3000.

## Request and processing flow

1. A user authenticates and describes a YouTube video or playlist.
2. FastAPI checks Redis, then searches the official YouTube Data API on a cache miss.
3. The UI shows candidate metadata. Nothing imports until the user explicitly confirms.
4. FastAPI validates the current title, stores the collection/videos, and queues a Celery job.
5. The worker fetches one transcript at a time, groups captions into ordered timestamped
   segments, creates embeddings, and commits each completed video to PostgreSQL.
6. Completed videos are checkpointed and never downloaded again. Unavailable transcripts are
   skipped. An IP block stops immediately and schedules a capped exponential retry from the
   saved position.
7. Authenticated users search stored segments through a short-lived owner-scoped cache, follow
   exact YouTube timestamps, or download the complete currently stored transcript as text.
8. API-key-protected Action routes provide discovery and safe read/search access but cannot
   start imports or modify the library.

```text
Browser UI
   |
   v
Nginx --> FastAPI API --> YouTube Data API
              |  \
              |   +--> Redis --> Celery worker --> caption provider
              |                      |
              +--> PostgreSQL <------+--> pgvector search
              |
              +--> Prometheus --> Grafana (optional local profile)
```

## Database schema

```text
users 1 -- * collections 1 -- * videos 1 -- * transcript_segments
                         +---- * processing_jobs
```

### `users`

`id`, unique `email`, `password_hash`, `is_active`, `created_at`

### `collections`

`id`, `owner_id`, `title`, `description`, `source_kind`, `source_id`,
`youtube_playlist_id`, `channel_title`, `video_count`, `status`, `created_at`

Unique source per user: (`owner_id`, `source_kind`, `source_id`).

### `videos`

`id`, `collection_id`, `youtube_video_id`, `title`, `description`, `position`,
`duration_seconds`, `thumbnail_url`, `transcript_status`, `transcript_language`,
`error_message`, `created_at`

Unique video per collection: (`collection_id`, `youtube_video_id`).

### `transcript_segments`

`id`, `video_id`, `sequence`, `start_seconds`, `end_seconds`, `text`,
`embedding vector(1536)`

Segments are ordered per video, constrained to valid timestamp ranges, and searched with a
pgvector HNSW cosine index. The rows collectively contain the full available transcript;
search responses intentionally return only the most relevant segment.

### `processing_jobs`

`id`, `collection_id`, `celery_task_id`, `status`, `total`, `completed`, `failed`,
`skip_unavailable`, `current_position`, `retry_count`, `next_retry_at`,
`error_message`, `created_at`, `updated_at`

## Database access and pagination

- SQLAlchemy pool size, overflow, and acquisition timeout are configurable.
- Collections are indexed by `(owner_id, created_at)` and returned with bounded pagination.
- Videos are indexed by `(collection_id, position)` and returned with bounded pagination.
- Job history is indexed by `(collection_id, created_at)`.

## Caching design

- Discovery keys contain normalized query text and result count; default TTL: 300 seconds.
- Search keys contain owner ID, normalized query, collection ID, and limit; default TTL: 60
  seconds, preventing cross-tenant cache results.
- Redis errors degrade to uncached operation instead of failing the request.
- Prometheus records hits, misses, writes, invalid entries, and errors.

## Transcript traffic safety

- A Redis Lua reservation makes request spacing global and atomic across jobs and workers.
- The local worker runs with concurrency 1; the Redis gate remains effective if more workers are
  introduced later.
- Transcript requests are separated by a random 30–60 seconds.
- Each job takes a random 5–10 minute break after every 5 transcript requests.
- The first `RequestBlocked`, `IpBlocked`, or HTTP 429 response opens a shared six-hour circuit.
- Jobs encountering an open circuit make no YouTube request; they record their position and
  retry after the remaining cooldown.
- Retry intervals start at six hours and exponentially increase to a 24-hour cap.

## Queue isolation

- Celery broker/result data uses `redis-queue`, separate from evictable caches and rate limits.
- Transcript jobs route explicitly to the `transcripts` queue.
- The local worker consumes only that queue with concurrency 1 for provider safety.
- Future metadata, embedding, and maintenance queues can scale without raising transcript
  concurrency.

## Observability design

- Structured JSON logs carry request IDs and route context.
- `/metrics` exports HTTP counts, cache operations, YouTube latency histograms, and transcript
  outcomes.
- `/health/live` verifies the process; `/health/ready` verifies both Redis roles and PostgreSQL.
- `observability/` provisions Prometheus and the **Video Knowledge Overview** Grafana dashboard.

## Verification and scaling design

- `.github/workflows/ci.yml` runs Ruff, pytest, and a Docker image build without deployment.
- Tests cover transcript grouping, embeddings, URL parsing, retry behavior, pacing, caching, and
  the API contract/read-only Action boundary.
- Optional integration tests call the real Docker health, metrics, and OpenAPI endpoints.
- `tests/load/locustfile.py` load-tests stored reads only; it deliberately does not load-test
  YouTube.
- `scripts/benchmark_embeddings.py` benchmarks the local embedding fallback.
- `SCALING.md` covers API replicas, separated queues, provider concurrency, PostgreSQL/read
  replicas/partitioning, Redis role separation, vector storage, tenant isolation, and capacity
  testing for larger deployments.

## Important locations

- API routes: `app/api/routes/`
- Database models and sessions: `app/models/`, `app/db/`
- Database migrations: `alembic/versions/`
- YouTube, transcript, cache, embedding, and search services: `app/services/`
- Celery jobs and retry logic: `app/tasks/`
- Browser UI: `app/web/`
- ChatGPT Action contract: `openapi-action.yaml`, `GPT_INSTRUCTIONS.md`
- Docker services: `docker-compose.yml`
- Metrics and dashboards: `observability/`
- Tests and load profile: `tests/`
- Scaling plan: `SCALING.md`
- Local startup: `start-local.ps1`

Secrets are not committed. The startup helper reads the adjacent `api keys.txt`, passes the
YouTube key to Docker without printing it, and removes it from the shell environment afterward.
