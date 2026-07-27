# Video Knowledge — MVP 1

Video Knowledge turns a described or linked YouTube video or playlist into a private,
searchable transcript library. A user reviews YouTube matches, explicitly confirms the
correct source, follows background-processing progress, searches timestamped passages,
and downloads complete stored transcripts as text files.

The repository keeps recoverable Git milestones: `mvp-1` for the original working backend and
`mvp-2` for the redesigned frontend. Later engineering work remains separate from those tags.

## User process

1. Register or sign in to the local browser application.
2. Describe a video or playlist, or paste its YouTube URL.
3. The API searches YouTube and displays likely video and playlist candidates.
4. Review the title, channel, thumbnail, type, and playlist size.
5. Explicitly click **Confirm and import**. Nothing imports before confirmation.
6. FastAPI records the source and sends a processing job to Celery through Redis.
7. The worker retrieves captions one video at a time and stores ordered timestamped segments.
8. The Library displays progress, completed work, skipped videos, retry waits, and failures.
9. Search the stored transcript library. Each result links to the exact YouTube timestamp.
10. Click **Download full transcript** to export all currently stored segments as a `.txt` file.

## System design

```text
Browser UI
   │ HTTPS/JWT
   ▼
Nginx ──► FastAPI API ──► Official YouTube Data API (discovery and metadata)
              │
              ├──► PostgreSQL + pgvector (durable application/transcript data)
              │
              └──► Redis queue ──► Celery worker ──► YouTube caption retrieval
                                          │
                                          └──► embeddings + transcript segments

ChatGPT Action ── X-API-Key ──► read-only Action routes ──► PostgreSQL/YouTube search
```

### Browser UI

Location: `app/web/`

- Plain HTML, CSS, and JavaScript served by FastAPI.
- Stores the JWT access token in browser local storage.
- Supports discovery, explicit confirmation, job polling, semantic search, library status,
  and authenticated full-transcript downloads.
- It does not contain API secrets and cannot directly access PostgreSQL or Redis.

### Nginx

Location: `nginx/default.conf`

- Provides the local reverse-proxy boundary.
- For production, this layer should terminate HTTPS or sit behind a managed TLS load balancer.

### FastAPI application

Locations: `app/main.py`, `app/api/`, and `app/schemas/`

- Validates request bodies and authentication.
- Applies request IDs, JSON logging, rate limiting, CORS, health checks, and metrics.
- Calls the official YouTube Data API for discovery and metadata.
- Requires an exact title confirmation before creating an import.
- Writes collections, videos, and jobs to PostgreSQL before queueing background work.
- Exposes separate JWT-protected application routes and API-key-protected Action routes.

Main route groups:

| Route | Authentication | Purpose |
| --- | --- | --- |
| `/api/v1/auth/*` | Registration/login | User account and JWT issuance |
| `/api/v1/library/discover` | JWT | Search YouTube for candidates |
| `/api/v1/library/confirm` | JWT | Confirm and queue an import |
| `/api/v1/library/jobs/{id}` | JWT | Read processing progress/failures |
| `/api/v1/library/search` | JWT | Search stored transcript segments |
| `/api/v1/library/collections` | JWT | List the user’s imported sources |
| `/api/v1/library/collections/{id}/transcript.txt` | JWT | Download complete stored text |
| `/api/v1/action/*` | `X-API-Key` | Safe discovery/read/search for ChatGPT |
| `/health/live`, `/health/ready` | None | Container health checks |
| `/metrics` | Internal | Prometheus metrics |

Collection and video list routes accept bounded `limit` and `offset` parameters. Defaults
preserve the browser workflow while preventing unbounded tenant queries.

### PostgreSQL and pgvector

Locations: `app/models/`, `app/db/`, and `alembic/versions/`

PostgreSQL is the durable source of truth. Docker stores it in the named `postgres_data`
volume; Git does not contain the database contents.

The async connection pool has configurable size, overflow, and acquisition timeout. Composite
indexes support paginated owner collections, ordered collection videos, and job history.

```text
users 1 ── * collections 1 ── * videos 1 ── * transcript_segments
                         └──── * processing_jobs
```

#### `users`

| Field | Meaning |
| --- | --- |
| `id` | UUID-style primary key |
| `email` | Unique login identity |
| `password_hash` | One-way password hash; plaintext is not stored |
| `is_active` | Account access switch |
| `created_at` | Creation timestamp |

#### `collections`

One confirmed video or playlist owned by a user.

| Field group | Meaning |
| --- | --- |
| `owner_id` | Tenant/user boundary |
| `source_kind`, `source_id` | `video` or `playlist` and its YouTube ID |
| `title`, `description`, `channel_title` | Confirmed YouTube metadata |
| `video_count` | Number of videos discovered for processing |
| `status` | Overall import state |

The combination `(owner_id, source_kind, source_id)` is unique.

#### `videos`

One video inside a collection.

Important fields are `youtube_video_id`, `position`, `title`, `transcript_status`,
`transcript_language`, and `error_message`. Completed, skipped, failed, and waiting videos
are therefore independently traceable.

#### `transcript_segments`

| Field | Meaning |
| --- | --- |
| `video_id` | Parent video |
| `sequence` | Stable segment order within the video |
| `start_seconds`, `end_seconds` | Timestamp boundaries |
| `text` | Complete text for this segment |
| `embedding` | 1,536-dimensional search vector |

Segments have time-order constraints and a pgvector HNSW cosine index. The database stores
the full available transcript as ordered segments; search results display only the best
matching segments. The download endpoint reconstructs the complete stored text in order.

#### `processing_jobs`

Tracks `total`, `completed`, `failed`, `current_position`, `retry_count`, `next_retry_at`,
`skip_unavailable`, Celery task identity, timestamps, status, and the latest error.

Schema changes are versioned by Alembic:

- `0001_initial`: users, collections, videos, jobs, transcript segments, and pgvector index.
- `0002_skip_unavailable`: per-job unavailable-caption behavior.
- `0003_resumable_jobs`: checkpoint position and scheduled retry state.
- `0004_scaling_indexes`: composite indexes for paginated tenant, video, and job reads.

### Redis and Celery

Locations: `app/tasks/celery_app.py` and `app/tasks/process.py`

- `redis-queue` carries Celery broker/result data. The separate `redis` service stores disposable
  caches, API rate limits, and transcript circuit state, so cache eviction cannot remove jobs.
- Celery acknowledges work late, tracks task state, limits task duration, and processes with
  low prefetch so one worker does not reserve too many playlists.
- Each completed transcript is committed before moving to the next video.
- Completed videos are skipped on resume and are never downloaded again.
- Genuinely unavailable captions are marked `skipped` when that option is enabled.
- An IP block stops the playlist immediately, records the video position, and schedules a
  capped exponential retry.
- A Redis-backed global gate prevents separate jobs or worker processes from making transcript
  requests concurrently. Requests are spaced by 30–60 seconds, and every 5 requests receive a
  5–10 minute break.
- The first YouTube IP-block response opens a shared six-hour circuit breaker. All jobs stop
  transcript traffic during that cooldown and resume from their saved positions afterward.
- Retries begin after six hours and increase exponentially up to 24 hours. These conservative
  values are configurable through environment variables.
- A playlist already queued, running, or retrying cannot be queued again.
- Transcript tasks route to a dedicated `transcripts` queue so future metadata, embedding, or
  maintenance queues can scale independently.

Typical state flow:

```text
queued ──► running ──► completed
                  ├──► completed_with_errors
                  ├──► retrying ──► running
                  └──► failed
```

### Transcript adapter

Location: `app/services/transcription.py`

- Retrieves an available English transcript first, then falls back to another available
  language.
- Converts caption entries into ordered chunks of approximately 900 characters while
  preserving start and end timestamps.
- Uses `youtube-transcript-api`, which is not an official Google transcript-download API.
  Availability can change, and IP blocking remains possible.

### Embeddings and semantic search

Locations: `app/services/embeddings.py` and `app/services/search.py`

- When `OPENAI_API_KEY` is configured, the application uses the configured OpenAI embedding
  model.
- Without that key, it creates deterministic local lexical vectors, allowing a zero-cost MVP.
- Search is always restricted to the authenticated owner’s collections.
- pgvector cosine distance selects the best segments and the API creates timestamped YouTube
  watch links.

### ChatGPT Action boundary

Locations: `app/api/routes/action.py`, `openapi-action.yaml`, and `GPT_INSTRUCTIONS.md`

- Uses a separate `X-API-Key`, not a browser JWT.
- Resolves one configured application user through `ACTION_USER_EMAIL`.
- Can discover, list collections, and search transcripts.
- Cannot confirm imports, start jobs, change data, or delete data.
- Production use requires HTTPS and per-tenant credentials/isolation improvements.

## Local operation

Prerequisites: Docker Desktop and PowerShell.

From this directory, run:

```powershell
.\start-local.ps1
```

The helper reads the YouTube API key from the adjacent `api keys.txt`, injects it into Docker
without printing it, and removes it from the shell environment after startup. Secrets are
excluded from Git.

Open [http://localhost:8000](http://localhost:8000). Useful checks:

```powershell
docker compose ps
curl.exe http://localhost:8000/health/ready
```

Stop services without deleting data:

```powershell
docker compose stop
```

Do not run `docker compose down -v` unless the PostgreSQL and Redis volumes should be deleted.

## Configuration

See `.env.example` for every setting. Important groups include:

- Security: `SECRET_KEY`, `ACTION_API_KEY`, `ACTION_USER_EMAIL`, `ALLOWED_ORIGINS`.
- Infrastructure: `DATABASE_URL`, `REDIS_URL`, `PUBLIC_BASE_URL`.
- Scaling: `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, and database pool settings.
- Providers: `YOUTUBE_API_KEY`, optional `OPENAI_API_KEY`.
- Processing: retry limits, request delay range, batch size, and batch-break range.
- Limits: playlist size, upload size, token lifetime, and API rate limit.

## Tests

Tests live in `tests/` and cover URL parsing, transcript chunking, local embeddings, block versus
unavailable classification, exponential retry timing, and pacing/batch breaks.

CI runs lint, tests, and a Docker image build on pushes and pull requests. Local API-contract
tests verify the required routes and the read-only Action boundary. Redis cache tests verify
stable tenant-scoped keys and JSON round trips.

Run smoke tests against the real local Docker services with:

```powershell
$env:LIVE_BASE_URL="http://localhost:8000"
pytest -m integration -q
```

For local load testing, install `.[load]`, set `LOAD_TEST_TOKEN` to a test user's JWT, and run:

```powershell
locust -f tests/load/locustfile.py --host http://localhost:8000
```

This profile exercises only stored transcript search and collection reads. Do not load-test
YouTube discovery or transcript retrieval.

Run the zero-cost local embedding micro-benchmark with:

```powershell
python -m scripts.benchmark_embeddings --iterations 1000
```

## Local observability

The API exports Prometheus metrics for HTTP requests, cache operations, YouTube latency, and
transcript outcomes. Start the optional local stack with:

```powershell
docker compose --profile observability up -d
```

- Prometheus: `http://localhost:9090`
- Grafana: `http://localhost:3000`
- Provisioned dashboard: **Video Knowledge Overview**

The default Grafana password is for local development only; override it before shared use.

## Git recovery

The local repository behaves like GitHub history even though it has not been pushed anywhere.

```powershell
git log --oneline --decorate
git status
git diff mvp-1
```

The immutable `mvp-1` tag identifies the original working MVP checkpoint. Ask before restoring
it because rollback commands can discard later uncommitted changes.

## Documentation maintenance rule

`AGENTS.md` requires future code and configuration changes to be checked against this README and
`ARCHITECTURE.md`. Any affected workflow, component, route, schema, job behavior, configuration,
operations, test process, or scaling guidance must be documented in the same change.

## Data and generated exports

- Source code is in this repository.
- PostgreSQL data is in Docker’s `postgres_data` volume.
- Cache/rate-limit Redis data is in `redis_data`; Celery broker/result data is in
  `redis_queue_data`.
- Downloaded `.txt` transcript exports are user artifacts and are ignored by Git.
- The adjacent `api keys.txt` is outside the repository and is never committed.

## Production limitations

Before a public deployment, add managed secrets, HTTPS, backups and restore drills, tenant-level
Action credentials, stronger database tenant isolation, pagination, centralized monitoring,
CI deployment gates, load tests, account recovery/verification, deletion/export workflows,
and legal review. For high-volume transcript retrieval, consider an approved provider or an
optional rotating residential proxy only after explicit cost approval.

For a compact architecture-only reference, see [ARCHITECTURE.md](ARCHITECTURE.md).
For the measured scale-out path and tradeoffs, see [SCALING.md](SCALING.md).
