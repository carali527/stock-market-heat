import io
import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.core.logging_json import JsonFormatter
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPSHOT_LOCAL_DIR", str(tmp_path))
    monkeypatch.setenv("SNAPSHOT_BUCKET", "")
    monkeypatch.setenv("FUGLE_API_KEY", "")
    return TestClient(create_app())


def test_formatter_writes_one_json_line_with_extra_fields():
    record = logging.LogRecord("daily", logging.WARNING, __file__, 1, "來源 %s 失敗", ("twse_day",), None)
    record.fields = {"stage": "daily", "source": "twse_day"}
    line = JsonFormatter().format(record)
    data = json.loads(line)
    assert "\n" not in line
    assert data["message"] == "來源 twse_day 失敗"
    assert data["level"] == "WARNING"
    assert data["logger"] == "daily"
    assert data["stage"] == "daily"
    assert "requestId" not in data


def test_formatter_includes_exception_text():
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = logging.LogRecord("x", logging.ERROR, __file__, 1, "失敗", (), sys.exc_info())
    data = json.loads(JsonFormatter().format(record))
    assert "ValueError: boom" in data["exc"]


def test_access_log_records_each_http_request(client, caplog):
    with caplog.at_level(logging.INFO, logger="access"):
        res = client.get("/health", headers={"X-Request-ID": "req-9"})
    assert res.status_code == 200
    records = [r for r in caplog.records if r.name == "access"]
    assert len(records) == 1
    fields = records[0].fields
    assert fields["stage"] == "http"
    assert fields["method"] == "GET"
    assert fields["path"] == "/health"
    assert fields["status"] == 200
    assert fields["latencyMs"] >= 0


def test_access_log_line_is_json_with_request_id(client):
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("access")
    logger.addHandler(handler)
    try:
        client.get("/health", headers={"X-Request-ID": "req-10"})
    finally:
        logger.removeHandler(handler)
    lines = stream.getvalue().splitlines()
    assert len(lines) == 1
    data = json.loads(lines[0])
    assert data["requestId"] == "req-10"
    assert data["stage"] == "http"
    assert data["status"] == 200
