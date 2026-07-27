# Scaling Video Knowledge

This document describes how the MVP should evolve toward approximately 100,000 users,
500 workers, and 10 million stored transcript segments. These are design targets, not claims
about the capacity of the current single-machine Docker Compose setup.

## Current constraints

- One PostgreSQL primary handles transactional writes and vector search.
- One Redis instance serves the Celery broker, result backend, rate limits, and caches.
- Workers share one queue and one transcript-provider/IP path.
- Transcript segments and vectors occupy the primary database.
- Authentication and Action credentials have limited tenant-management features.

## Scale by responsibility

### API tier

Run multiple stateless FastAPI replicas behind a load balancer. JWT validation is local, so
requests do not require sticky sessions. Apply per-user and per-API-key limits in Redis. Add
pagination and hard result caps to every list route.

### Queue and workers

Separate queues by workload: metadata, transcript retrieval, embedding, and maintenance.
Route each to independently sized worker pools. Use idempotency keys based on collection and
video IDs, preserve late acknowledgements, cap concurrency per provider, and use dead-letter
handling for exhausted jobs. Autoscaling should use queue age as well as queue length.

500 workers must not produce 500 simultaneous YouTube requests. A distributed provider-level
token bucket should enforce safe global and tenant-specific concurrency.

### PostgreSQL

- Use connection pooling and enforce per-service pool limits.
- Add read replicas for collection/status reads that tolerate replication lag.
- Keep job transitions and transcript writes on the primary.
- Partition `transcript_segments` by hash of owner or collection once table/index maintenance
  and vacuum pressure justify it.
- Measure HNSW recall, memory, build time, and query latency before changing index parameters.
- Consider a separate vector/search service only when measured PostgreSQL limits warrant it.
- Enforce tenant ownership in every query and add row-level security as defense in depth.

### Redis

Separate Celery broker/result data from disposable API caches before high scale. Configure
memory policies so cache eviction cannot remove queue state. At larger scale, use managed or
clustered Redis with replication, persistence appropriate to each role, and queue-depth alerts.

### Storage lifecycle

Ten million 1,536-dimensional float vectors require substantial storage and memory. Define
retention, deletion, export, and re-embedding workflows. Store generated exports in object
storage rather than local disks. Keep source metadata and processing provenance for audits.

### Caching

- Discovery cache: normalized query and result count, short TTL.
- Search cache: owner ID, normalized query, collection, and limit, very short TTL.
- Never share tenant-scoped results across owners.
- Track hit/miss/error rates and invalidate or version caches when low staleness is required.
- Do not cache authentication failures or mutable job progress for long periods.

### Reliability and operations

Define service-level objectives for API availability, search latency, queue age, and job success.
Alert on error rate, retry growth, oldest queued job, database saturation, Redis memory, cache
failure, and transcript-provider blocks. Perform backup restoration and failed-worker drills.

## Suggested capacity test sequence

1. Establish single-user search and collection-list baselines.
2. Run 10, 50, then 100 concurrent read users with the Locust profile.
3. Measure p50/p95/p99 latency, error rate, database connections, CPU, and cache hit rate.
4. Test queue throughput separately with a fake transcript provider; do not load-test YouTube.
5. Test worker crashes between transcript commit and acknowledgement to prove idempotency.
6. Populate a representative vector dataset before benchmarking search indexes.
7. Increase one bottleneck at a time and record the saturation point.

## Decisions requiring evidence

Kafka, Kubernetes, database sharding, and a dedicated vector database are not automatic upgrades.
Adopt them only when queue semantics, deployment count, write throughput, or measured search
performance show that the simpler components cannot meet the defined objectives.

