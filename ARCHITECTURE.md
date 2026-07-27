# Video Knowledge MVP 1 architecture

## Runtime services

- `nginx`: local reverse proxy on port 80.
- `api`: FastAPI application and static browser UI on port 8000.
- `worker`: Celery transcript-processing worker.
- `redis`: Celery broker and API rate-limit state.
- `postgres`: PostgreSQL 16 with pgvector; durable application and transcript data.

## Request and processing flow

1. A user authenticates and describes a YouTube video or playlist.
2. FastAPI searches the official YouTube Data API and returns candidates.
3. The user explicitly confirms one candidate.
4. FastAPI stores the collection/videos and queues a Celery job in Redis.
5. The worker fetches captions, groups them into timestamped segments, creates embeddings,
   and saves them in PostgreSQL.
6. Completed videos are checkpointed. Unavailable captions are skipped. YouTube IP blocks
   stop processing and schedule a capped exponential retry from the saved position.
7. Authenticated users can search stored segments or download the complete timestamped text.
8. API-key-protected read/search routes support a ChatGPT Action.

## Database relationships

```text
users 1 ── * collections 1 ── * videos 1 ── * transcript_segments
                         └──── * processing_jobs
```

### users

`id`, unique `email`, `password_hash`, `is_active`, `created_at`

### collections

`id`, `owner_id`, `title`, `description`, `source_kind`, `source_id`,
`youtube_playlist_id`, `channel_title`, `video_count`, `status`, `created_at`

Unique source per user: (`owner_id`, `source_kind`, `source_id`).

### videos

`id`, `collection_id`, `youtube_video_id`, `title`, `description`, `position`,
`duration_seconds`, `thumbnail_url`, `transcript_status`, `transcript_language`,
`error_message`, `created_at`

Unique video per collection: (`collection_id`, `youtube_video_id`).

### transcript_segments

`id`, `video_id`, `sequence`, `start_seconds`, `end_seconds`, `text`,
`embedding vector(1536)`

Segments are ordered per video and searched with a pgvector HNSW cosine index.

### processing_jobs

`id`, `collection_id`, `celery_task_id`, `status`, `total`, `completed`, `failed`,
`skip_unavailable`, `current_position`, `retry_count`, `next_retry_at`,
`error_message`, `created_at`, `updated_at`

## Important locations

- API routes: `app/api/routes/`
- Database models: `app/models/`
- Database migrations: `alembic/versions/`
- YouTube/transcript/search services: `app/services/`
- Celery jobs and retry logic: `app/tasks/`
- Browser UI: `app/web/`
- ChatGPT Action schema: `openapi-action.yaml`
- Docker services: `docker-compose.yml`
- Tests: `tests/`
- Local secret-aware startup: `start-local.ps1`

Secrets are not committed. The local startup helper reads the adjacent `api keys.txt`
file and passes the YouTube key to Docker without printing it.
