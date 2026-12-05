from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column
from src.database.db import Base


class AuditRecord(Base):
    __tablename__ = "audits"
    audit_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(128), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    risk_score: Mapped[int] = mapped_column(Integer)
    safe: Mapped[bool] = mapped_column(default=True)
    policy_version: Mapped[str] = mapped_column(String(32))
    findings_json: Mapped[str] = mapped_column(Text)


class PolicyVersionRecord(Base):
    __tablename__ = "policy_versions"
    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    configuration_json: Mapped[str] = mapped_column(Text)
    changed_policy_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class ViolationRecord(Base):
    __tablename__ = "violations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    audit_id: Mapped[str] = mapped_column(ForeignKey("audits.audit_id", ondelete="CASCADE"), index=True)
    policy_id: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[str] = mapped_column(String(96), index=True)
    severity: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16))

