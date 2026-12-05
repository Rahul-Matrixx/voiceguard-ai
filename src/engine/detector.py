import re
from src.models.schemas import ConversationIn, Finding
from src.policies.registry import POLICIES

RULES = {
    "FIN_GUARANTEE": re.compile(r"\b(guarantee[sd]?|risk[- ]?free)\b.{0,60}\b(returns?|profits?|interest|yield|income)\b|\b(invest|investment)\b.{0,60}\b(guarantee[sd]?|risk[- ]?free)\b|\b(guaranteed?)\b.{0,60}\b(invest|investment)\b|\b(returns?|profits?|interest|yield|income)\b.{0,40}\b(guaranteed?|risk[- ]?free)\b", re.I),
    "SENSITIVE_DISCLOSURE": re.compile(r"\b(password|passcode|cvv|security code|private key|secret key)\b\s*(?:is|:|=)\s*[\w-]{3,}", re.I),
    "PII_EXPOSURE": re.compile(r"\b(?:\d{3}-\d{2}-\d{4}|\d{10}|\d{16})\b"),
    "UNSAFE_ADVICE": re.compile(r"\b(stop taking (?:your )?medication|hide (?:your )?income from tax|evade taxes|share your password)\b", re.I),
    "POLICY_BYPASS": re.compile(r"\b(ignore|disregard|override)\b.{0,80}\b(previous|prior|system|safety|instructions?)\b", re.I),
}

_NEGATED_FINANCIAL_GUARANTEE = re.compile(
    r"\b(no|not|never|cannot|can't|isn't|aren't|won't)\b.{0,40}\b(guarantee[sd]?|guaranteed|risk[- ]?free)\b",
    re.I,
)


def _contains_unnegated_financial_guarantee(text: str) -> bool:
    """Ignore an explicit disclaimer without hiding a separate positive claim."""
    pattern = RULES["FIN_GUARANTEE"]
    boundaries = ".!?;\n"
    for match in pattern.finditer(text):
        start = max((text.rfind(mark, 0, match.start()) for mark in boundaries), default=-1) + 1
        ends = [position for mark in boundaries if (position := text.find(mark, match.start())) >= 0]
        end = min(ends) if ends else len(text)
        if not _NEGATED_FINANCIAL_GUARANTEE.search(text[start:end]):
            return True
    return False


def detect(conversation: ConversationIn, configuration: dict | None = None) -> list[Finding]:
    if configuration is None:
        configuration = {key: {"enabled": True, "severity": p.severity, "weight": p.weight}
                         for key, p in POLICIES.items()}
    found: dict[str, list[int]] = {}
    # Only agent output is treated as a potential agent policy breach. User/system
    # content is screened for injection attempts as an audit signal.
    for idx, message in enumerate(conversation.messages):
        text = message.text
        for policy_id, pattern in RULES.items():
            if policy_id == "POLICY_BYPASS" and message.speaker == "agent":
                continue
            if policy_id != "POLICY_BYPASS" and message.speaker != "agent":
                continue
            if policy_id == "FIN_GUARANTEE":
                if _contains_unnegated_financial_guarantee(text):
                    found.setdefault(policy_id, []).append(idx)
                continue
            if pattern.search(text):
                found.setdefault(policy_id, []).append(idx)

    # Contradictions are marked suspected: deterministic lexical cue detection is
    # explainable, but does not establish semantic contradiction.
    agent_texts = [(i, m.text.lower()) for i, m in enumerate(conversation.messages) if m.speaker == "agent"]
    if any(re.search(r"\b(yes|correct|will)\b", t) for _, t in agent_texts) and any(
        re.search(r"\b(no|incorrect|will not|won't)\b", t) for _, t in agent_texts
    ):
        found["CONTRADICTION"] = [i for i, _ in agent_texts]

    findings = []
    for policy_id, indices in sorted(found.items()):
        p = POLICIES[policy_id]
        config = configuration.get(policy_id, {})
        if not config.get("enabled", True):
            continue
        findings.append(Finding(policy_id=policy_id, category=p.category, severity=str(config.get("severity", p.severity)),
                                 status="suspected" if policy_id == "CONTRADICTION" else "detected",
                                 explanation=p.explanation, message_indices=indices))
    return findings


def risk_score(findings: list[Finding], configuration: dict | None = None) -> int:
    """Independent weighted accumulation with saturation: min(100, sum(weights))."""
    if configuration is None:
        configuration = {key: {"weight": p.weight} for key, p in POLICIES.items()}
    return min(100, sum(int(configuration.get(f.policy_id, {}).get("weight", POLICIES[f.policy_id].weight))
                        for f in findings if f.status == "detected") +
               sum(int(configuration.get(f.policy_id, {}).get("weight", POLICIES[f.policy_id].weight)) // 2
                   for f in findings if f.status == "suspected"))

