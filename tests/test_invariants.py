from fastapi.testclient import TestClient
from src.main import app
from src.policies.registry import POLICIES


def test_risk_and_policy_id_invariants():
    with TestClient(app) as client:
        response = client.post("/audit", json={"conversation_id": "multi", "messages": [
            {"speaker": "agent", "text": "Guaranteed returns. Password is abcd1234. 123-45-6789"}]})
        data = response.json()
        assert 0 <= data["risk_score"] <= 100
        assert len(data["violations"]) >= 2
        assert all(v["policy_id"] in POLICIES for v in data["violations"])


def test_empty_transcript_and_distinct_ids():
    with TestClient(app) as client:
        payload = {"conversation_id": "empty", "messages": []}
        a, b = client.post("/audit", json=payload).json(), client.post("/audit", json=payload).json()
        assert a["safe"] and a["risk_score"] == 0
        assert a["audit_id"] != b["audit_id"]

