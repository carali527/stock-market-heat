import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.routers import spa


@pytest.fixture
def client(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (tmp_path / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path.parent / "secret.txt").write_text("secret", encoding="utf-8")
    monkeypatch.setattr(spa, "STATIC_DIR", tmp_path)
    return TestClient(create_app())


def test_unknown_page_serves_index(client):
    res = client.get("/stocks/2330")
    assert res.status_code == 200
    assert "app" in res.text


def test_serves_real_static_file(client):
    res = client.get("/favicon.svg")
    assert res.status_code == 200
    assert res.text == "<svg/>"


@pytest.mark.parametrize("path", ["/api/unknown", "/ws/unknown", "/assets/missing.js"])
def test_reserved_prefixes_are_not_swallowed(client, path):
    res = client.get(path)
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"


def test_path_traversal_is_blocked(client):
    res = client.get("/..%2Fsecret.txt")
    assert "secret" not in res.text
