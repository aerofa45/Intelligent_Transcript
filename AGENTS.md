# Repository working rules

## Documentation must stay synchronized

For every code or configuration change in this repository, assess whether it changes any of
the following:

- user-visible behavior or workflow;
- system components or request/job flow;
- API routes, authentication, or security boundaries;
- database schema, migrations, statuses, or data ownership;
- Celery jobs, retries, pacing, queues, or failure handling;
- caching, metrics, logging, health checks, or observability;
- environment variables, Docker services, startup, testing, CI, or deployment;
- operational limits, scaling assumptions, or important file locations.

When any item changes, update `README.md` and/or `ARCHITECTURE.md` in the same change before
committing. Usually update both when behavior and architecture are affected. Do not claim the
documentation is current until the diff has been checked against the implementation.

Before completing work:

1. Review the staged code/config diff.
2. Update the relevant documentation sections.
3. Run `git diff --check`.
4. Verify the documentation files are included in the intended commit when required.

