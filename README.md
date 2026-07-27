# Video Knowledge Production

## Start locally

On Windows, use `./start-local.ps1`. It reads the YouTube key from the adjacent
`api keys.txt` file, passes it to Docker without printing it, and removes it from
the shell environment after startup.

Production-oriented backend for discovering YouTube videos/playlists, requiring user confirmation, asynchronously importing playlist videos, creating timestamped transcript segments, embedding them into PostgreSQL/pgvector, and exposing a private ChatGPT Action search API.

## Architecture

- FastAPI API
- PostgreSQL 16 + pgvector
- Redis
- Celery worker with retries and durable jobs
- JWT user authentication
- Separate API-key-protected ChatGPT Action routes
- OpenAI embeddings when configured; keyword fallback without OpenAI
- Prometheus metrics, JSON logs, health checks, request IDs and rate limiting
- Docker Compose and Nginx reverse proxy

## Start locally

Set `YOUTUBE_API_KEY` in your shell (and optionally `OPENAI_API_KEY`), then run
`docker compose up --build`. Safe local-development defaults are supplied for the other
required settings; production deployments must override them.

Create the first user:

```bash
curl -X POST http://localhost:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"you@example.com","password":"a-strong-password"}'
```

Use the returned bearer token to discover and confirm a playlist.

```bash
curl -X POST http://localhost:8000/api/v1/library/discover \
  -H 'Authorization: Bearer TOKEN' -H 'Content-Type: application/json' \
  -d '{"query":"Abdul Bari DSA playlist around 80 videos"}'
```

Confirm only after reviewing candidates (videos and playlists are both supported):

```bash
curl -X POST http://localhost:8000/api/v1/library/confirm \
  -H 'Authorization: Bearer TOKEN' -H 'Content-Type: application/json' \
  -d '{"kind":"playlist","youtube_id":"PLAYLIST_ID","expected_title":"Algorithms"}'
```

Poll `/api/v1/library/jobs/{job_id}` and search with `/api/v1/library/search`.

## ChatGPT Action

1. Deploy behind HTTPS.
2. Replace the server URL in `openapi-action.yaml`.
3. Add it to a private custom GPT Action.
4. Configure `X-API-Key` using `ACTION_API_KEY`.
5. Ensure the `X-User-Email` header identifies a registered account.
6. Paste `GPT_INSTRUCTIONS.md` into the GPT instructions.

The Action deliberately cannot start imports. A user must confirm and initiate large processing jobs in the authenticated app, reducing accidental cost and abuse.

## Important compliance note

The automatic transcript adapter uses `youtube-transcript-api`, which is not an official YouTube Data API transcript-download endpoint. Availability can change and use must comply with YouTube terms and applicable rights. For a commercial service, add an authorized-media upload flow and an official owner-authorized captions integration; do not promise extraction from every public video.

## Production hardening still expected before public launch

- Managed secret storage and TLS certificates
- Email verification/password reset or SSO
- Billing and per-user quotas
- Malware scanning for uploaded files
- Object storage for uploaded media
- Sentry/OpenTelemetry and centralized dashboards
- Backup/restore drills
- Legal review, privacy policy, acceptable-use policy and deletion/export workflows
- A migration generated with Alembic for the current models
