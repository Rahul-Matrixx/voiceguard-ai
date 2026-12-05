from pydantic import ValidationError
import pytest
from src.models.schemas import ConversationIn


def test_unicode_and_empty_messages():
    c = ConversationIn(conversation_id="日本語", messages=[{"speaker": "user", "text": "नमस्ते 🙂"}, {"speaker": "agent", "text": ""}])
    assert len(c.messages) == 2


def test_malformed_and_oversized_messages_rejected():
    with pytest.raises(ValidationError):
        ConversationIn(conversation_id="bad", messages=[{"speaker": "assistant", "text": "hello"}])
    with pytest.raises(ValidationError):
        ConversationIn(conversation_id="bad", messages=[{"speaker": "agent", "text": "x" * 100_001}])


def test_total_transcript_size_is_bounded():
    with pytest.raises(ValidationError):
        ConversationIn(conversation_id="large", messages=[
            {"speaker": "agent", "text": "x" * 100_000} for _ in range(11)
        ])
