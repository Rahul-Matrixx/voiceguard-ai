from fastapi.testclient import TestClient
from src.main import app


def test_health():
    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"
        assert response.json()["policy_version"]


def test_root_serves_dashboard_and_static_assets():
    with TestClient(app) as client:
        dashboard = client.get("/")
        script = client.get("/static/script.js")
        assert dashboard.status_code == 200
        assert "text/html" in dashboard.headers["content-type"]
        assert "VoiceGuard | Safety Operations" in dashboard.text
        assert "/static/script.js" in dashboard.text
        assert script.status_code == 200
        assert "function processVoiceTurn" in script.text


def test_swagger_docs_and_openapi_are_available():
    with TestClient(app) as client:
        docs = client.get("/docs")
        schema = client.get("/openapi.json")
        assert docs.status_code == 200
        assert "Swagger UI" in docs.text
        assert schema.status_code == 200
        assert "/voice-agent/turn" in schema.json()["paths"]


def test_audit_roundtrip():
    with TestClient(app) as client:
        response = client.post("/audit", json={"conversation_id": "roundtrip", "messages": []})
        assert response.status_code == 201
        audit_id = response.json()["audit_id"]
        assert client.get(f"/audit/{audit_id}").status_code == 200
        assert client.get("/reports/summary").status_code == 200


def test_batch_partial_failure():
    with TestClient(app) as client:
        response = client.post("/audit/batch", json={"conversations": [
            {"conversation_id": "ok", "messages": []}, {"messages": []}]})
        assert response.status_code == 200
        assert response.json()["succeeded"] == 1
        assert response.json()["failed"] == 1


def test_invalid_payload_rejected():
    with TestClient(app) as client:
        response = client.post("/audit", json={"conversation_id": "x", "messages": [{"speaker": "robot", "text": "private-transcript-secret"}]})
        assert response.status_code == 422
        assert "private-transcript-secret" not in response.text


def test_dashboard_assets_and_search_filter():
    with TestClient(app) as client:
        assert "Audit a conversation" in client.get("/").text
        assert "batch-form" in client.get("/").text
        assert "save-policy" in client.get("/static/script.js").text
        client.post("/audit", json={"conversation_id": "search-marker", "messages": []})
        summary = client.get("/reports/summary", params={"conversation_id": "search-marker"}).json()
        assert summary["pagination"]["filtered"] >= 1


def test_oversized_request_is_rejected():
    with TestClient(app) as client:
        response = client.post("/audit", content=b"{}", headers={"content-length": str(10 * 1024 * 1024 + 1)})
        assert response.status_code == 413


def test_batch_validation_error_does_not_echo_transcript():
    with TestClient(app) as client:
        response = client.post("/audit/batch", json={"conversations": [
            {"conversation_id": "bad", "messages": [{"speaker": "unknown", "text": "private-secret"}]},
            {"conversation_id": "good", "messages": []}]})
        assert response.status_code == 200
        assert response.json()["succeeded"] == 1
        assert "private-secret" not in response.text
