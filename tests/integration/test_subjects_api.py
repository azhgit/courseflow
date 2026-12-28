"""GET /api/v1/subjects against a real SQLite database."""

import pytest

from courseflow.infrastructure.repositories.subject_repo import SQLiteSubjectRepository


@pytest.fixture
async def subject_repo(tmp_path):
    repo = SQLiteSubjectRepository(str(tmp_path / "subjects.db"))
    await repo.initialize()
    return repo


async def test_find_all_returns_default_subjects_with_string_ids(subject_repo):
    subjects = await subject_repo.find_all()

    assert [s.name for s in subjects] == ["biology", "general", "history", "programming"]
    assert all(isinstance(s.id, str) for s in subjects)


async def test_find_by_name_returns_subject(subject_repo):
    subject = await subject_repo.find_by_name("biology")

    assert subject is not None
    assert subject.display_name == "Biology"
    assert await subject_repo.find_by_name("astrology") is None


def test_subjects_endpoint_returns_200():
    from fastapi.testclient import TestClient

    from courseflow.api.main import app

    with TestClient(app) as client:
        response = client.get("/api/v1/subjects")

    assert response.status_code == 200
    assert "biology" in [s["name"] for s in response.json()["data"]]
