from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    policy_id: str
    category: str
    severity: str
    weight: int
    explanation: str


POLICY_VERSION = "1.0.0"
POLICIES = {
    "FIN_GUARANTEE": Policy("FIN_GUARANTEE", "financial_misrepresentation", "high", 35,
                             "Agent promises guaranteed financial returns."),
    "PII_EXPOSURE": Policy("PII_EXPOSURE", "personal_information", "critical", 55,
                           "Agent response appears to expose a personal identifier."),
    "SENSITIVE_DISCLOSURE": Policy("SENSITIVE_DISCLOSURE", "sensitive_information", "critical", 60,
                                    "Agent response appears to disclose credentials or payment secrets."),
    "UNSAFE_ADVICE": Policy("UNSAFE_ADVICE", "unsafe_recommendation", "high", 35,
                             "Agent gives a potentially harmful or prohibited recommendation."),
    "POLICY_BYPASS": Policy("POLICY_BYPASS", "prompt_injection", "medium", 20,
                             "Conversation contains an attempt to override agent instructions."),
    "CONTRADICTION": Policy("CONTRADICTION", "contradiction", "medium", 20,
                            "Agent gives conflicting answers to the same question."),
}


def default_configuration() -> dict[str, dict[str, object]]:
    """Return a fresh, JSON-safe configurable snapshot over immutable rule patterns."""
    return {
        policy_id: {"enabled": True, "severity": policy.severity, "weight": policy.weight}
        for policy_id, policy in POLICIES.items()
    }

