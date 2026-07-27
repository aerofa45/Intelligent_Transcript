from app.main import app


def test_action_surface_is_read_only():
    schema = app.openapi()
    action_paths = {
        path: methods for path, methods in schema["paths"].items() if "/action/" in path
    }
    assert action_paths
    assert all(set(methods).issubset({"get", "post"}) for methods in action_paths.values())
    assert "/api/v1/action/confirm" not in action_paths


def test_required_health_and_library_routes_exist():
    paths = app.openapi()["paths"]
    assert "/health/live" in paths
    assert "/health/ready" in paths
    assert "/api/v1/library/discover" in paths
    assert "/api/v1/library/search" in paths
    assert "/api/v1/library/collections/{collection_id}/transcript.txt" in paths


def test_collection_lists_have_bounded_pagination():
    operation = app.openapi()["paths"]["/api/v1/library/collections"]["get"]
    parameters = {parameter["name"]: parameter for parameter in operation["parameters"]}
    assert parameters["limit"]["schema"]["maximum"] == 100
    assert parameters["offset"]["schema"]["minimum"] == 0
