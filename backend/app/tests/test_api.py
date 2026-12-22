"""API endpoint tests using FastAPI ASGI transport and isolated SQLite database."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from app.config import Settings, get_settings
from app.database.session import close_db, init_db, reset_db_state
from app.main import app
from app.services.runner import research_runner
from app.tests.conftest import MockLLMClient, MockSearchProvider


@pytest.fixture
async def api_client(tmp_path, monkeypatch):
    db_file = tmp_path / "test_api.db"
    test_settings = Settings(
        groq_api_key="gsk_test_key",
        groq_model="test-groq-model",
        tavily_api_key="tvly_test_key",
        database_url="",
        sqlite_fallback_url=f"sqlite+aiosqlite:///{db_file.as_posix()}",
    )

    # Clear cached settings & DB engine cleanly
    get_settings.cache_clear()
    await close_db()
    reset_db_state()
    app.dependency_overrides[get_settings] = lambda: test_settings
    monkeypatch.setattr("app.database.session.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.api.routes.get_settings", lambda: test_settings)
    await init_db()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, test_settings

    app.dependency_overrides.clear()
    await close_db()
    reset_db_state()
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_health_and_stats_endpoints(api_client):
    client, _ = api_client
    h = await client.get("/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"
    assert h.json()["database"] == "ok"

    s = await client.get("/api/stats")
    assert s.status_code == 200
    data = s.json()
    assert data["total_sessions"] == 0
    assert data["database_backend"] == "sqlite"
    assert data["llm_configured"] is True


@pytest.mark.asyncio
async def test_start_research_returns_503_when_keys_missing(api_client):
    client, _ = api_client
    unconfigured = Settings(groq_api_key="", groq_model="", tavily_api_key="")
    app.dependency_overrides[get_settings] = lambda: unconfigured
    resp = await client.post(
        "/api/research/start",
        json={"query": "Impact of AI on India's healthcare industry between 2020 and 2026"},
    )
    assert resp.status_code == 503
    assert "GROQ_API_KEY" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_end_to_end_api_lifecycle_with_mocked_runner(api_client, monkeypatch):
    client, test_settings = api_client
    created_tasks: list[asyncio.Task] = []

    original_start = research_runner.start_session

    def fake_start(session_id: str, **kwargs):
        task = original_start(
            session_id,
            settings=test_settings,
            llm_override=MockLLMClient(),
            search_override=MockSearchProvider(),
        )
        created_tasks.append(task)
        return task

    monkeypatch.setattr(research_runner, "start_session", fake_start)

    start = await client.post(
        "/api/research/start",
        json={
            "query": "Analyze the impact of AI on India's healthcare industry between 2020 and 2026",
            "depth": "quick",
            "scope": "India 2020-2026",
        },
    )
    assert start.status_code == 202
    rid = start.json()["research_id"]

    # Wait for background task to complete deterministically
    await asyncio.gather(*created_tasks)

    detail = await client.get(f"/api/research/{rid}")
    assert detail.status_code == 200
    assert detail.json()["status"] == "completed"
    assert detail.json()["has_report"] is True

    status_resp = await client.get(f"/api/research/{rid}/status")
    assert status_resp.status_code == 200
    assert status_resp.json()["progress_percent"] == 100

    progress = await client.get(f"/api/research/{rid}/progress")
    assert progress.status_code == 200
    assert len(progress.json()["events"]) >= 4

    sources = await client.get(f"/api/research/{rid}/sources")
    assert sources.status_code == 200
    assert len(sources.json()) == 2

    report = await client.get(f"/api/research/{rid}/report")
    assert report.status_code == 200
    assert len(report.json()["sections"]) >= 5

    md = await client.get(f"/api/research/{rid}/download/markdown")
    assert md.status_code == 200
    assert "text/markdown" in md.headers["content-type"]
    assert "https://abdm.gov.in/mission-overview" in md.text

    pdf = await client.get(f"/api/research/{rid}/download/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")

    listing = await client.get("/api/research?q=healthcare")
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    deleted = await client.delete(f"/api/research/{rid}")
    assert deleted.status_code == 200
    missing = await client.get(f"/api/research/{rid}")
    assert missing.status_code == 404
