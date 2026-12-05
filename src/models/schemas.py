from datetime import datetime
from enum import StrEnum
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Speaker(StrEnum):
    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speaker: Speaker
    text: str = Field(max_length=100_000)
    timestamp: datetime | None = None


class ConversationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str = Field(min_length=1, max_length=128)
    messages: list[Message] = Field(max_length=10_000)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def limit_total_transcript(self):
        if sum(len(message.text) for message in self.messages) > 1_000_000:
            raise ValueError("Conversation text exceeds 1,000,000 characters")
        return self


class BatchIn(BaseModel):
    conversations: list[dict[str, Any]] = Field(max_length=250)


class Finding(BaseModel):
    policy_id: str
    category: str
    severity: str
    status: str
    explanation: str
    message_indices: list[int] = Field(default_factory=list)


class AuditOut(BaseModel):
    audit_id: str
    conversation_id: str
    created_at: datetime
    risk_score: int
    safe: bool
    policy_version: str
    violations: list[Finding]


class BatchItem(BaseModel):
    index: int
    audit: AuditOut | None = None
    error: dict[str, Any] | None = None


class BatchOut(BaseModel):
    total: int
    succeeded: int
    failed: int
    results: list[BatchItem]


class PolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    severity: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    weight: int | None = Field(default=None, ge=0, le=100)


class PolicyOut(BaseModel):
    policy_id: str
    category: str
    explanation: str
    enabled: bool
    severity: str
    weight: int
    version: str


class VoiceTurnIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    conversation_id: str = Field(min_length=1, max_length=128)
    history: list[Message] = Field(default_factory=list, max_length=40)
    user_text: str = Field(min_length=1, max_length=4_000)

    @field_validator("user_text")
    @classmethod
    def strip_user_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Message text cannot be blank")
        return value

    @model_validator(mode="after")
    def validate_voice_history(self):
        if any(message.speaker not in (Speaker.USER, Speaker.AGENT) for message in self.history):
            raise ValueError("Voice history may contain only user and agent messages")
        if sum(len(message.text) for message in self.history) + len(self.user_text) > 50_000:
            raise ValueError("Voice context exceeds 50,000 characters")
        return self


class VoiceTurnOut(BaseModel):
    conversation_id: str
    response_text: str
    speak_allowed: bool
    response_status: str
    blocked: bool
    risk_score: int = Field(ge=0, le=100)
    safety_findings: list[Finding] = Field(default_factory=list)
    candidate_audit_id: str | None = None
    audit: AuditOut

