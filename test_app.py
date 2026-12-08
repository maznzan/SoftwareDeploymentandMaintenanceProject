import pytest

from app.main import create_app


@pytest.fixture()
def client():
    return create_app().test_client()


def test_health_returns_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.get_json()["status"] == "ok"


def test_create_read_list_delete_note(client):
    created = client.post("/notes", json={"title": "Exam", "content": "Deploy project"})
    assert created.status_code == 201
    note_id = created.get_json()["id"]

    assert client.get(f"/notes/{note_id}").get_json()["title"] == "Exam"
    assert len(client.get("/notes").get_json()) == 1

    assert client.delete(f"/notes/{note_id}").status_code == 204
    assert client.get(f"/notes/{note_id}").status_code == 404


def test_note_without_title_is_rejected(client):
    response = client.post("/notes", json={"content": "no title"})
    assert response.status_code == 400


def test_unknown_note_returns_404(client):
    assert client.get("/notes/9999").status_code == 404


def test_demo_error_returns_500_json(client):
    response = client.get("/demo/error")
    assert response.status_code == 500
    assert response.get_json()["error"] == "Internal Server Error"


def test_metrics_endpoint_exposes_request_counter(client):
    client.get("/health")
    body = client.get("/metrics").get_data(as_text=True)
    assert "http_requests_total" in body
    assert "http_request_duration_seconds_bucket" in body
