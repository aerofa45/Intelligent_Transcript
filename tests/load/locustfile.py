import os

from locust import HttpUser, between, task


class TranscriptSearchUser(HttpUser):
    wait_time = between(1, 3)

    def on_start(self):
        token = os.environ.get("LOAD_TEST_TOKEN")
        if not token:
            raise RuntimeError("Set LOAD_TEST_TOKEN to a local test user's JWT")
        self.headers = {"Authorization": f"Bearer {token}"}

    @task(5)
    def search(self):
        self.client.post(
            "/api/v1/library/search",
            headers=self.headers,
            json={"query": "algorithm complexity", "limit": 8},
            name="POST /library/search",
        )

    @task(1)
    def collections(self):
        self.client.get(
            "/api/v1/library/collections",
            headers=self.headers,
            name="GET /library/collections",
        )

