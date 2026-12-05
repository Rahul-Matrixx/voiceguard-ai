from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from src.main import app


def test_concurrent_audits_are_separate():
    payload = {"conversation_id": "parallel", "messages": []}
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: client.post("/audit", json=payload), range(20)))
    assert all(r.status_code == 201 for r in responses)
    assert len({r.json()["audit_id"] for r in responses}) == 20
