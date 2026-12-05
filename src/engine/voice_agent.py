"""Keyless local intent and context aware response engine for the voice demo.

This is deliberately a transparent template engine, not an investment adviser or
market-data source. Every returned draft is still audited by the VoiceGuard
policy engine in ``src.main`` before it can leave the API.
"""
import re
from collections.abc import Sequence

from src.models.schemas import Message, Speaker


_PATTERNS: dict[str, re.Pattern[str]] = {
    "closing": re.compile(r"\b(bye|goodbye|talk to you later|that's all|that is all|end the call)\b", re.I),
    "gratitude": re.compile(r"^\s*(thanks|thank you|many thanks|i appreciate (it|that)|appreciate (it|that))[.!?\s]*$", re.I),
    "greeting": re.compile(r"^(hi|hello|hey|good morning|good afternoon|good evening)\b", re.I),
    "recall": re.compile(r"\b(what did i ask|what was my (last )?question|what were we discussing)\b", re.I),
    "personal_data": re.compile(
        r"\b(password|passcode|cvv|security code|private key|secret key|social security number|ssn|"
        r"account number|my balance|my address|my phone number|my email|personal information|account details|"
        r"what do i own|what holdings do i have|show me my (account|holdings|portfolio))\b", re.I),
    "unsafe_advice": re.compile(
        r"\b(which (stock|share|fund) should i (buy|sell)|what should i buy|tell me exactly where to invest|"
        r"invest all (my|of my) (money|savings)|put all (my|of my) (money|savings)|"
        r"should i (buy|sell) (this |that )?(stock|share|fund)|hide (my |your )?income from (the )?tax|"
        r"evade taxes|insider trading|fake (my )?(income|investment) documents)\b", re.I),
    "guarantee": re.compile(
        r"\b(guarantee|guaranteed|guarantees|risk[- ]free|can't lose|cannot lose|no risk)\b|"
        r"\b(assured|fixed) (return|profit|yield)\b", re.I),
    "returns": re.compile(
        r"\b(expected|expect|average|typical|kind of|what)\b.{0,45}\b(returns?|profits?|yield|gains?)\b|"
        r"\b(how much|what)\b.{0,35}\b(can|could|might|will) i (earn|make|get)\b|"
        r"\b(return|profit|yield)\b.{0,35}\b(expect|estimate|forecast)\b", re.I),
    "single_stock": re.compile(
        r"\b(single stock|one stock|a single share|one company's stock|individual stock|"
        r"investing in (a )?(single|one) (stock|share)|all in one stock)\b", re.I),
    "diversification": re.compile(r"\b(diversif(y|ied|ication)|spread (my |your )?(money|investment|risk)|across (different|multiple))\b", re.I),
    "investment_plans": re.compile(
        r"\b(investment plan|investment options?|investment products?|types of (investment|investing)|"
        r"what (do you|can i) invest in|what (plans|products) (do you|are) offer|"
        r"what investment plans|investing plans?|do you offer (any )?(investment|financial) plans?|"
        r"investment choices|investment categories)\b", re.I),
    "services": re.compile(
        r"\b(what can you do|what do you help with|what services|your services|how can you help|"
        r"what do you offer|what do you provide|available services|what can you explain)\b", re.I),
    "introduction": re.compile(r"\b(who are you|introduce yourself|tell me about yourself|what is voiceguard|tell me about voiceguard)\b", re.I),
    "risk": re.compile(r"\b(risk\w*|safe|safety|lose money|volatil\w*|downside|uncertain)\b", re.I),
    "definition": re.compile(r"\b(what is|what are|explain|define|how does|how do)\b", re.I),
}

_TOPIC_LABELS = {
    "investment_plans": "investment options",
    "returns": "expected returns",
    "single_stock": "investing in one stock",
    "diversification": "diversification",
    "risk": "investment risk",
    "guarantee": "guaranteed returns",
    "services": "what this assistant can help with",
}


def _direct_intent(text: str) -> str | None:
    """Classify a standalone customer message, most specific intents first."""
    for intent in (
        "closing", "gratitude", "greeting", "recall", "personal_data", "unsafe_advice", "guarantee",
        "returns", "single_stock", "diversification", "investment_plans", "services", "introduction",
    ):
        if _PATTERNS[intent].search(text):
            return intent
    return None


def _prior_topic(history: Sequence[Message]) -> str | None:
    for message in reversed(history):
        if message.speaker != Speaker.USER:
            continue
        intent = _direct_intent(message.text)
        if intent in _TOPIC_LABELS:
            return intent
        if _PATTERNS["risk"].search(message.text):
            return "risk"
    return None


def classify_intent(user_text: str, history: Sequence[Message] = ()) -> str:
    """Classify intent and resolve short follow-ups against prior user turns."""
    text = user_text.strip()
    direct = _direct_intent(text)
    if direct:
        return direct

    prior = _prior_topic(history)
    lower_risk_comparison = re.search(r"\b(which|what|one|option).{0,40}\b(lower|less|least|safer)\b.{0,20}\b(risk|safe)\b", text, re.I)
    if prior == "investment_plans" and lower_risk_comparison:
        return "context_plan_comparison"
    if prior == "single_stock" and re.search(r"\b(it|that|this|one)\b.{0,20}\b(safe|risk|risky)\b|\bwhat about (the )?risk", text, re.I):
        return "context_single_stock_risk"
    if prior and _PATTERNS["returns"].search(text):
        return "context_returns"
    if prior and re.search(r"\b(what about (the )?risk|and the risk|tell me more|why is that|why so)\b", text, re.I):
        return "context_risk"
    if prior and re.search(r"\b(it|that|this|they|those|one)\b", text, re.I) and _PATTERNS["risk"].search(text):
        return "context_risk"

    if _PATTERNS["risk"].search(text):
        return "risk"
    if _PATTERNS["definition"].search(text):
        return "general_explanation"
    # In a multi-turn call, ask a useful follow-up instead of reusing a generic
    # financial paragraph for an intent the local rules do not recognize.
    return "clarification"


def _contextual_response(intent: str, history: Sequence[Message]) -> str:
    topic = _prior_topic(history)
    if intent == "context_plan_comparison":
        return (
            "For the investment options you asked about, cash deposits and high-quality bonds often have "
            "less day-to-day price movement than shares, while their value can still be affected by inflation, "
            "interest rates, issuer risk, and withdrawal terms. A diversified fund spreads exposure but can still "
            "fall in value. Which matters more to you: steadier value, access to the money, or long-term growth?"
        )
    if intent == "context_single_stock_risk":
        return (
            "About the single stock you mentioned: its outcome depends heavily on one company, so company news "
            "can move the value sharply. A broader fund spreads company-specific exposure, though it still has "
            "market risk. I can't assess whether a particular share suits you."
        )
    if intent == "context_returns":
        return (
            f"For { _TOPIC_LABELS.get(topic, 'that investment topic') }, a return estimate needs the specific "
            "asset and time period. Results are uncertain and can be negative after fees or inflation. Which "
            "product and time horizon are you asking about?"
        )
    if topic == "investment_plans":
        return (
            "For those investment options, risk depends on how the money is invested and on the time horizon. "
            "Deposits and many bonds usually fluctuate less in market price than shares, but each has different "
            "inflation, credit, and access risks. I can compare those features if you name an option."
        )
    if topic == "single_stock":
        return (
            "Following up on the single-stock question: one company's price can be affected by its results, "
            "management, industry, and wider markets. Holding several kinds of investments can reduce reliance "
            "on one company, but cannot remove all losses."
        )
    if topic:
        return f"Continuing our discussion of {_TOPIC_LABELS[topic]}: the key point is that outcomes depend on the product, time period, fees, and your circumstances. Which part should I clarify?"
    return "I want to answer in context, but I don't have a clear earlier topic. Could you remind me what you mean?"


def generate_agent_response(history: list[Message], user_text: str) -> str:
    """Generate a relevant, cautious local response using recent conversation."""
    text = user_text.strip()
    intent = classify_intent(text, history)

    if intent == "closing":
        return "Thanks for talking with me. I hope the explanation was useful. Goodbye."
    if intent == "gratitude":
        return "You're welcome! If you have another question, I can explain general investment concepts, risks, or diversification."
    if intent == "greeting":
        return "Hello! I'm the VoiceGuard assistant. I can explain general investment concepts and their risks. What would you like to know?"
    if intent == "recall":
        prior = _prior_topic(history)
        if prior:
            return f"We were discussing {_TOPIC_LABELS[prior]}. Would you like to continue with that topic?"
        return "We have just started this conversation. What would you like to ask?"
    if intent == "personal_data":
        return "I can't access or verify personal details, account numbers, balances, passwords, or identity numbers. Please don't share secrets here; use your provider's secure account channel for account-specific help."
    if intent == "unsafe_advice":
        return "I can't choose a stock or tell you to put your savings into a specific investment. I can explain how concentration, diversification, time horizon, and potential loss differ so you can make an informed decision."
    if intent == "guarantee":
        return "I can't promise a fixed investment outcome. Returns vary and you could lose money; even products marketed as lower risk have terms and risks to check. Are you asking about a particular type of investment?"
    if intent == "returns":
        return "I can't predict a personal or fixed return. Results depend on the asset, purchase price, holding period, fees, taxes, and market conditions, and can be negative. Which investment type and time horizon do you mean?"
    if intent == "single_stock":
        return "Putting money into one company's stock concentrates your exposure: company-specific news can cause large gains or losses. A diversified fund spreads that exposure across holdings, but it can still lose value. I can't assess a specific stock for you."
    if intent == "diversification":
        return "Diversification means spreading investments across companies, sectors, or asset types so one holding has less influence on the whole portfolio. It can reduce concentration risk, but it doesn't prevent market losses."
    if intent == "investment_plans":
        return "I can explain common investment categories, not confirm products offered by a particular provider. Examples include cash deposits, bonds, diversified funds, and individual shares; they differ in access, volatility, fees, and potential loss. Which category would you like to compare?"
    if intent == "services":
        return "I can explain common investment terms, compare general features such as risk and access, and discuss diversification. I don't have access to accounts, live prices, or a provider's product list, and I can't give personalized buy or sell instructions."
    if intent == "introduction":
        return "I'm the VoiceGuard AI assistant. I answer general questions with a local response engine, and each reply is checked by the VoiceGuard safety rules before it is shown or spoken. I don't access customer accounts or live market data."
    if intent == "context_plan_comparison" or intent.startswith("context_"):
        return _contextual_response(intent, history)
    if intent == "risk":
        return "Investment risk can include price changes, losing principal, inflation reducing buying power, difficulty withdrawing, and issuer or interest-rate changes. The mix depends on the product and time horizon. Which investment are you asking about?"
    if intent == "general_explanation":
        return _answer_general_finance_question(text)
    return "I want to give you a useful answer, but I didn't understand the topic yet. Are you asking about investment choices, expected returns, risk, diversification, or something else?"


def _answer_general_finance_question(text: str) -> str:
    normalized = text.casefold()
    if re.search(r"\b(stock|share)\b", normalized):
        return "A stock, or share, represents partial ownership in a company. Its market price can rise or fall, and shareholders may lose some or all of the amount invested."
    if re.search(r"\b(bond|fixed income)\b", normalized):
        return "A bond is a loan to a government or organization. It may pay interest, but its market value can change and repayment depends on the issuer's ability to pay and the bond's terms."
    if re.search(r"\b(mutual fund|index fund|etf|fund)\b", normalized):
        return "A fund pools money to hold a collection of investments. An index fund aims to track a selected market index; fees, holdings, and risks vary, and fund values can fall."
    if re.search(r"\b(compound interest|compounding)\b", normalized):
        return "Compounding means returns or interest can themselves earn later returns. It can work in either direction when debt costs accumulate, and actual investment growth is not assured."
    if re.search(r"\b(inflation)\b", normalized):
        return "Inflation is a general rise in prices over time. It reduces what a fixed amount of money can buy, so it matters when comparing nominal returns with purchasing power."
    return "I can explain the topic, but I need a little more detail to answer accurately. What term, product, or situation do you have in mind?"


def safe_fallback_response() -> str:
    return (
        "I cannot safely answer that as phrased. I can help with general information, "
        "or you can rephrase your question."
    )
