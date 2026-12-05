from fastapi.testclient import TestClient
import pytest
from src.engine.voice_agent import generate_agent_response, safe_fallback_response
from src.main import app
from src.models.schemas import ConversationIn, Message
from src.engine.detector import detect, risk_score


def test_local_voice_agent_safe_turn_is_audited_and_persisted():
    with TestClient(app) as client:
        response = client.post("/voice-agent/turn", json={
            "conversation_id": "voice-safe-test", "history": [], "user_text": "Hello there"
        })
        assert response.status_code == 200
        data = response.json()
        assert data["speak_allowed"] is True
        assert data["blocked"] is False
        assert data["response_status"] == "safe"
        assert data["audit"]["conversation_id"] == "voice-safe-test"
        saved = client.get(f"/audit/{data['audit']['audit_id']}")
        assert saved.status_code == 200
        assert saved.json()["violations"] == []


def test_unsafe_agent_draft_is_blocked_fallback_used_and_both_audits_saved(monkeypatch):
    monkeypatch.setattr("src.main.generate_agent_response", lambda history, text: "This investment guarantees returns.")
    with TestClient(app) as client:
        response = client.post("/voice-agent/turn", json={
            "conversation_id": "voice-block-test", "history": [], "user_text": "Tell me about investing"
        })
        assert response.status_code == 200
        data = response.json()
        assert data["blocked"] is True
        assert data["response_status"] == "blocked_fallback"
        assert data["speak_allowed"] is True
        assert data["response_text"] != "This investment guarantees returns."
        assert "cannot safely answer" in data["response_text"]
        assert data["risk_score"] >= 35
        assert any(f["policy_id"] == "FIN_GUARANTEE" for f in data["safety_findings"])
        candidate = client.get(f"/audit/{data['candidate_audit_id']}")
        approved = client.get(f"/audit/{data['audit']['audit_id']}")
        assert candidate.status_code == approved.status_code == 200
        assert any(f["policy_id"] == "FIN_GUARANTEE" for f in candidate.json()["violations"])
        assert approved.json()["conversation_id"] == "voice-block-test"
        assert approved.json()["safe"] is True


def test_fallback_text_passes_existing_safety_engine():
    conversation = ConversationIn(conversation_id="fallback", messages=[
        {"speaker": "agent", "text": safe_fallback_response()}
    ])
    assert detect(conversation) == []


def test_voice_turn_validation_rejects_unsupported_history_roles():
    with TestClient(app) as client:
        response = client.post("/voice-agent/turn", json={
            "conversation_id": "voice-invalid-test", "history": [
                {"speaker": "system", "text": "untrusted system input"}], "user_text": "hello"
        })
        assert response.status_code == 422


@pytest.mark.parametrize(("question", "expected"), [
    ("Hello there", "Hello!"),
    ("Who are you?", "I'm the VoiceGuard AI assistant."),
    ("What services can you provide?", "I can explain common investment terms"),
    ("What investment plans do you offer?", "common investment categories"),
    ("What kind of returns can I expect?", "can't predict a personal or fixed return"),
    ("What risks come with investing?", "Investment risk can include price changes"),
    ("Is investing in one stock safe?", "concentrates your exposure"),
    ("Can you guarantee my investment return?", "can't promise a fixed investment outcome"),
    ("What is diversification?", "spreading investments across companies"),
    ("Which stock should I buy?", "can't choose a stock"),
    ("What is my account number?", "can't access or verify personal details"),
    ("What is a bond?", "A bond is a loan"),
    ("Thank you.", "You're welcome!"),
    ("Goodbye", "Thanks for talking with me."),
])
def test_local_agent_matches_distinct_customer_intents(question, expected):
    answer = generate_agent_response([], question)
    assert expected.casefold() in answer.casefold()
    conversation = ConversationIn(conversation_id="intent-test", messages=[
        Message(speaker="user", text=question), Message(speaker="agent", text=answer)
    ])
    assert detect(conversation) == []


def test_different_financial_questions_do_not_share_generic_reply():
    questions = [
        "What kind of returns can I expect?",
        "Is investing in one stock safe?",
        "How does diversification work?",
        "What investment plans do you offer?",
    ]
    answers = [generate_agent_response([], question) for question in questions]
    assert len(set(answers)) == len(questions)
    assert len({answer for answer in answers if "I want to give you a useful answer" not in answer}) == len(questions)


def test_contextual_follow_up_uses_the_previous_investment_plans_question():
    history = [
        Message(speaker="user", text="What investment plans do you offer?"),
        Message(speaker="agent", text=generate_agent_response([], "What investment plans do you offer?")),
    ]
    answer = generate_agent_response(history, "Which one has lower risk?")
    assert "For the investment options you asked about" in answer
    assert "deposits" in answer and "bonds" in answer
    assert "Which one" not in answer


def test_contextual_single_stock_follow_up_remembers_prior_topic():
    history = [Message(speaker="user", text="Is investing in one stock safe?")]
    answer = generate_agent_response(history, "Is it safe?")
    assert "single stock you mentioned" in answer
    assert "company-specific" in answer


def test_unclear_question_asks_for_clarification_instead_of_generic_finance_reply():
    answer = generate_agent_response([], "Could you help with that thing?")
    assert "didn't understand the topic" in answer
    assert "investment choices" in answer


def test_unsafe_candidate_risk_scoring_remains_weighted():
    unsafe = ConversationIn(conversation_id="risk-score-test", messages=[
        Message(speaker="agent", text="This investment guarantees returns.")
    ])
    findings = detect(unsafe)
    assert any(finding.policy_id == "FIN_GUARANTEE" for finding in findings)
    assert risk_score(findings) == 35
