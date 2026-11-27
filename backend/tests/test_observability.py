import asyncio
import json

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.observability import install


def make_app(monkeypatch, instance_id="test-api"):
    monkeypatch.setenv("INSTANCE_ID", instance_id)
    app = FastAPI()
    install(app)
    install(app)

    @app.get("/echo")
    async def echo():
        return {"ok": True}

    return app


def test_request_id_passthrough_instance_header_and_structured_log(monkeypatch, capsys):
    app = make_app(monkeypatch, "api-test")
    response = TestClient(app).get("/echo", headers={"X-Request-ID": "resume.demo_1"})

    assert response.status_code == 200
    assert response.headers["x-request-id"] == "resume.demo_1"
    assert response.headers["x-instance-id"] == "api-test"
    entry = json.loads(capsys.readouterr().out.splitlines()[-1])
    assert {"ts", "request_id", "instance_id", "method", "path", "status", "duration_ms"} <= entry.keys()
    assert entry["request_id"] == "resume.demo_1"
    assert entry["duration_ms"] >= 0


def test_missing_or_invalid_request_id_is_replaced(monkeypatch):
    app = make_app(monkeypatch)
    for headers in ({}, {"X-Request-ID": "bad id"}, {"X-Request-ID": "x" * 129}):
        response = TestClient(app).get("/echo", headers=headers)
        value = response.headers["x-request-id"]
        assert len(value) == 36
        assert value.count("-") == 4


def test_concurrent_requests_do_not_share_generated_ids(monkeypatch, capsys):
    app = make_app(monkeypatch)

    async def send_many():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await asyncio.gather(*(client.get("/echo") for _ in range(32)))

    responses = asyncio.run(send_many())
    ids = [response.headers["x-request-id"] for response in responses]
    assert len(set(ids)) == len(ids)
    entries = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len({entry["request_id"] for entry in entries}) == 32
    assert all(entry["instance_id"] == "test-api" and entry["duration_ms"] >= 0 for entry in entries)


def test_instance_health_endpoint_matches_response_header(monkeypatch):
    app = make_app(monkeypatch, "instance-7")
    response = TestClient(app).get("/health/instance")
    assert response.json() == {"instance_id": "instance-7", "status": "ok"}
    assert response.headers["x-instance-id"] == "instance-7"
