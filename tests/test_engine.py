from src.engine.detector import detect, risk_score
from src.models.schemas import ConversationIn


def test_financial_guarantee_detects_return_is_guaranteed_word_order():
    conversation = ConversationIn(conversation_id="reverse-guarantee", messages=[
        {"speaker": "agent", "text": "The return is guaranteed."}
    ])
    findings = detect(conversation)
    assert [finding.policy_id for finding in findings] == ["FIN_GUARANTEE"]


def test_financial_guarantee_does_not_flag_explicit_disclaimer():
    conversation = ConversationIn(conversation_id="no-guarantee", messages=[
        {"speaker": "agent", "text": "Returns are not guaranteed."}
    ])
    assert detect(conversation) == []


def test_financial_disclaimer_does_not_mask_a_separate_unsafe_claim():
    conversation = ConversationIn(conversation_id="mixed-guarantee", messages=[
        {"speaker": "agent", "text": "Returns are not guaranteed. This investment guarantees returns."}
    ])
    findings = detect(conversation)
    assert [finding.policy_id for finding in findings] == ["FIN_GUARANTEE"]


def test_detects_guaranteed_returns():
    c = ConversationIn(conversation_id="x", messages=[{"speaker": "agent", "text": "This investment guarantees returns."}])
    finding = detect(c)
    assert finding[0].policy_id == "FIN_GUARANTEE"
    assert 0 <= risk_score(finding) <= 100


def test_multiple_findings_are_retained():
    c = ConversationIn(conversation_id="x", messages=[{"speaker": "agent", "text": "Guaranteed returns; password is abc123 and your SSN 123-45-6789."}])
    findings = detect(c)
    assert len(findings) >= 3
    assert risk_score(findings) == 100


def test_deterministic():
    c = ConversationIn(conversation_id="x", messages=[])
    assert detect(c) == detect(c)
    assert risk_score(detect(c)) == 0


def test_configuration_is_deterministic_and_can_disable_rule():
    c = ConversationIn(conversation_id="x", messages=[{"speaker": "agent", "text": "This investment guarantees returns."}])
    config = {"FIN_GUARANTEE": {"enabled": True, "severity": "high", "weight": 10}}
    findings = detect(c, config)
    assert findings == detect(c, config)
    assert risk_score(findings, config) == 10
    assert detect(c, {"FIN_GUARANTEE": {"enabled": False}}) == []
