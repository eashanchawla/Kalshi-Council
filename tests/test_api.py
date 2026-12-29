import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    from backend.config import get_settings
    from backend.database import get_engine

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/test.db")
    get_settings.cache_clear()
    get_engine.cache_clear()
    from backend.main import app

    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()
    get_engine.cache_clear()


def test_app_starts_without_keys_and_documents_every_endpoint(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) == {
        "/api/health", "/api/markets/categories", "/api/markets/random", "/api/predictions",
        "/api/predictions/run", "/api/predictions/{prediction_id}", "/api/analytics/summary",
        "/api/analytics/model-accuracy", "/api/analytics/calibration", "/api/analytics/timeline",
    }


def test_unbuilt_endpoints_say_so(client):
    assert client.get("/api/analytics/summary").status_code == 501
    assert client.post("/api/predictions/run", json={}).status_code == 501


def test_frontend_types_match_the_schemas():
    from scripts.generate_types import OUT, render

    assert OUT.read_text() == render(), "Run: python -m scripts.generate_types"
