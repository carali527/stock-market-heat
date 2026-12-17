import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPSHOT_LOCAL_DIR", str(tmp_path))
    monkeypatch.setenv("SNAPSHOT_BUCKET", "")
    monkeypatch.setenv("FUGLE_API_KEY", "")
    return TestClient(create_app())


def test_health_ok_without_snapshot(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "snapshotDate": None, "fugle": "disabled"}


def test_generates_request_id_when_missing(client):
    res = client.get("/health")
    assert len(res.headers["x-request-id"]) == 32


def test_echoes_safe_request_id(client):
    res = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert res.headers["x-request-id"] == "abc-123"


def test_replaces_unsafe_request_id(client):
    res = client.get("/health", headers={"X-Request-ID": "bad id\nvalue"})
    assert res.headers["x-request-id"] != "bad id\nvalue"


def test_not_found_uses_unified_error_format(client):
    res = client.get("/api/does-not-exist", headers={"X-Request-ID": "req-1"})
    assert res.status_code == 404
    assert res.json() == {"error": {"code": "NOT_FOUND", "message": "找不到資源", "requestId": "req-1"}}


@pytest.mark.parametrize("path", ["/api/docs", "/api/openapi.json"])
def test_api_docs_are_not_public(client, path):
    assert client.get(path).status_code == 404  # SPEC §11.4：不公開 API 清單
