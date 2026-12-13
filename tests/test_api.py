import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)   # use the in-memory store
    monkeypatch.setenv("APP_VERSION", "test")
    with TestClient(app) as c:
        yield c


def test_health_and_ready(client):
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200


def test_version(client):
    assert client.get("/version").json()["version"] == "test"


def test_create_and_fetch_order(client):
    created = client.post("/orders", json={"item": "keyboard", "quantity": 2})
    assert created.status_code == 201
    order_id = created.json()["id"]
    assert client.get(f"/orders/{order_id}").json() == {"id": order_id, "item": "keyboard", "quantity": 2}
    assert len(client.get("/orders").json()) == 1


def test_rejects_bad_input(client):
    assert client.post("/orders", json={"item": "", "quantity": 1}).status_code == 422
    assert client.post("/orders", json={"item": "x", "quantity": 0}).status_code == 422


def test_missing_order_is_404(client):
    assert client.get("/orders/999").status_code == 404


def test_metrics_use_route_templates(client):
    client.get("/orders/123")
    body = client.get("/metrics").text
    assert 'path="/orders/{order_id}"' in body
    assert 'path="/orders/123"' not in body


def test_fail_ready_keeps_pod_alive_but_out_of_rotation(client, monkeypatch):
    monkeypatch.setenv("FAIL_READY", "true")
    assert client.get("/healthz").status_code == 200   # still alive, so it is not restarted
    assert client.get("/readyz").status_code == 503    # never ready, so it gets no traffic
