from src.policies.registry import POLICIES, POLICY_VERSION
from fastapi.testclient import TestClient
from src.main import app


def test_policy_registry_is_versioned_and_complete():
    assert POLICY_VERSION
    assert len(POLICIES) >= 5
    assert all(p.policy_id == key and p.weight > 0 for key, p in POLICIES.items())


def test_policy_updates_are_versioned_and_affect_audits():
    with TestClient(app) as client:
        before = {p["policy_id"]: p for p in client.get("/policies").json()}
        original = before["FIN_GUARANTEE"]
        new_severity = "high" if original["severity"] == "critical" else "critical"
        new_weight = 71 if original["weight"] == 72 else 72
        changed = client.put("/policies/FIN_GUARANTEE", json={
            "enabled": True, "severity": new_severity, "weight": new_weight
        })
        assert changed.status_code == 200
        assert changed.json()["version"] != original["version"]
        result = client.post("/audit", json={"conversation_id": "policy-version-check", "messages":[
            {"speaker":"agent","text":"This investment guarantees returns."}]}).json()
        finding = next(v for v in result["violations"] if v["policy_id"] == "FIN_GUARANTEE")
        assert result["policy_version"] == changed.json()["version"]
        assert finding["severity"] == new_severity
        assert result["risk_score"] >= new_weight
        history = client.get("/policies/history").json()
        assert any(item["version"] == changed.json()["version"] for item in history["changes"])
        restored = client.put("/policies/FIN_GUARANTEE", json={
            "enabled": original["enabled"], "severity": original["severity"], "weight": original["weight"]
        })
        assert restored.status_code == 200


def test_unknown_policy_update_is_rejected():
    with TestClient(app) as client:
        assert client.put("/policies/not-real", json={"enabled": False}).status_code == 404
