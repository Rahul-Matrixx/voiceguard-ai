import json
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from sqlalchemy import case, func, select
from src.database.db import Base, SessionLocal, engine
from src.database.models import AuditRecord, PolicyVersionRecord, ViolationRecord
from src.engine.detector import detect, risk_score
from src.engine.voice_agent import generate_agent_response, safe_fallback_response
from src.models.schemas import (AuditOut, BatchIn, BatchOut, BatchItem, ConversationIn, Finding,
                                Message, PolicyOut, PolicyUpdate, Speaker, VoiceTurnIn, VoiceTurnOut)
from src.policies.registry import POLICY_VERSION, POLICIES, default_configuration
from src.utils.logging_config import configure_logging

configure_logging()
logger = logging.getLogger("voiceguard")
POLICY_LOCK = threading.Lock()
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    # Backfill the normalized reporting index for audits created by earlier app versions.
    with SessionLocal() as db:
        with db.begin():
            indexed_ids = set(db.scalars(select(ViolationRecord.audit_id).distinct()).all())
            legacy = db.scalars(select(AuditRecord)).all()
            for audit_record in legacy:
                if audit_record.audit_id in indexed_ids:
                    continue
                db.add_all([ViolationRecord(audit_id=audit_record.audit_id, policy_id=f["policy_id"],
                    category=f["category"], severity=f["severity"], status=f["status"])
                    for f in json.loads(audit_record.findings_json)])
    yield


app = FastAPI(title="VoiceGuard AI", version="1.0.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": error.get("loc", []), "msg": error.get("msg", "Invalid value"),
         "type": error.get("type", "value_error")}
        for error in exc.errors()
    ]})


class RequestSizeLimitMiddleware:
    """Bound declared and chunked bodies before request parsing."""
    def __init__(self, application, max_bytes: int = 10 * 1024 * 1024):
        self.application = application
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.application(scope, receive, send)
            return
        headers = dict(scope.get("headers", []))
        declared = headers.get(b"content-length")
        if declared:
            try:
                if int(declared) > self.max_bytes:
                    await self._too_large(send)
                    return
            except ValueError:
                await send({"type": "http.response.start", "status": 400,
                            "headers": [(b"content-type", b"application/json")]})
                await send({"type": "http.response.body", "body": b'{"detail":"Invalid Content-Length"}'})
                return
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > self.max_bytes:
                await self._too_large(send)
                return
            if not message.get("more_body", False):
                break
        sent = False

        async def replay_receive():
            nonlocal sent
            if sent:
                return {"type": "http.disconnect"}
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.application(scope, replay_receive, send)

    @staticmethod
    async def _too_large(send):
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"detail":"Request body exceeds 10 MiB"}'})


app.add_middleware(RequestSizeLimitMiddleware)


def policy_snapshot(db) -> tuple[str, dict]:
    record = db.scalar(select(PolicyVersionRecord).order_by(PolicyVersionRecord.created_at.desc(),
                              PolicyVersionRecord.version.desc()).limit(1))
    if record is None:
        return POLICY_VERSION, default_configuration()
    return record.version, json.loads(record.configuration_json)


def run_audit(payload: ConversationIn) -> AuditOut:
    with SessionLocal() as db:
        policy_version, configuration = policy_snapshot(db)
    return persist_audit(payload, policy_version, configuration)


def persist_audit(payload: ConversationIn, policy_version: str, configuration: dict) -> AuditOut:
    record, findings = build_audit_record(payload, policy_version, configuration)
    with SessionLocal() as db:
        with db.begin():
            db.add(record)
            db.flush()
            db.add_all([ViolationRecord(audit_id=record.audit_id, policy_id=f.policy_id, category=f.category,
                                        severity=f.severity, status=f.status) for f in findings])
        db.refresh(record)
    logger.info("audit_complete audit_id=%s risk=%d findings=%d", record.audit_id, record.risk_score, len(findings))
    return AuditOut(audit_id=record.audit_id, conversation_id=record.conversation_id, created_at=record.created_at,
                    risk_score=record.risk_score, safe=record.safe, policy_version=record.policy_version, violations=findings)


def build_audit_record(payload: ConversationIn, policy_version: str, configuration: dict):
    findings = detect(payload, configuration)
    score = risk_score(findings, configuration)
    audit_id = str(uuid4())
    record = AuditRecord(audit_id=audit_id, conversation_id=payload.conversation_id,
                         risk_score=score, safe=not findings, policy_version=policy_version,
                         findings_json=json.dumps([f.model_dump(mode="json") for f in findings]))
    return record, findings


@app.get("/")
def dashboard():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/health")
def health():
    with SessionLocal() as db:
        version, _ = policy_snapshot(db)
    return {"status": "ok", "policy_version": version}


@app.get("/policies", response_model=list[PolicyOut])
def list_policies():
    with SessionLocal() as db:
        version, configuration = policy_snapshot(db)
    return [PolicyOut(policy_id=policy_id, category=p.category, explanation=p.explanation,
                      enabled=bool(configuration[policy_id]["enabled"]),
                      severity=str(configuration[policy_id]["severity"]),
                      weight=int(configuration[policy_id]["weight"]), version=version)
            for policy_id, p in POLICIES.items()]


@app.put("/policies/{policy_id}", response_model=PolicyOut)
def update_policy(policy_id: str, update: PolicyUpdate):
    if policy_id not in POLICIES:
        raise HTTPException(status_code=404, detail="Policy not found")
    if not update.model_fields_set:
        raise HTTPException(status_code=422, detail="At least one policy setting is required")
    with POLICY_LOCK, SessionLocal() as db:
        version, configuration = policy_snapshot(db)
        current = configuration[policy_id]
        values = update.model_dump(exclude_unset=True)
        if all(current[key] == value for key, value in values.items()):
            p = POLICIES[policy_id]
            return PolicyOut(policy_id=policy_id, category=p.category, explanation=p.explanation,
                             enabled=bool(current["enabled"]), severity=str(current["severity"]),
                             weight=int(current["weight"]), version=version)
        configuration[policy_id].update(values)
        parts = [int(part) for part in version.split(".")]
        next_version = f"{parts[0]}.{parts[1]}.{parts[2] + 1}"
        db.add(PolicyVersionRecord(version=next_version, configuration_json=json.dumps(configuration, sort_keys=True),
                                   changed_policy_id=policy_id))
        db.commit()
    p = POLICIES[policy_id]
    return PolicyOut(policy_id=policy_id, category=p.category, explanation=p.explanation,
                     enabled=bool(configuration[policy_id]["enabled"]),
                     severity=str(configuration[policy_id]["severity"]),
                     weight=int(configuration[policy_id]["weight"]), version=next_version)


@app.get("/policies/history")
def policy_history(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    with SessionLocal() as db:
        total = db.scalar(select(func.count(PolicyVersionRecord.version))) or 0
        records = db.scalars(select(PolicyVersionRecord).order_by(PolicyVersionRecord.created_at.desc(),
            PolicyVersionRecord.version.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "limit": limit, "offset": offset,
            "changes": [{"version": r.version, "changed_policy_id": r.changed_policy_id,
                         "created_at": r.created_at,
                         "configuration": json.loads(r.configuration_json)} for r in records]}


@app.post("/audit", response_model=AuditOut, status_code=201)
def audit(payload: ConversationIn):
    try:
        return run_audit(payload)
    except Exception as exc:
        logger.error("audit_failed error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=500, detail="Audit could not be persisted") from exc


@app.post("/audit/batch", response_model=BatchOut, status_code=200)
def audit_batch(batch: BatchIn):
    items = []
    prepared = []
    with SessionLocal() as db:
        version, configuration = policy_snapshot(db)
        db.commit()
        for index, raw in enumerate(batch.conversations):
            try:
                payload = ConversationIn.model_validate(raw)
                record, findings = build_audit_record(payload, version, configuration)
                prepared.append((index, record, findings))
            except Exception as exc:
                detail = [{"loc": error.get("loc", []), "msg": error.get("msg", "Invalid value"),
                           "type": error.get("type", "value_error")} for error in exc.errors(include_input=False)] \
                         if hasattr(exc, "errors") else [{"message": "Invalid conversation"}]
                items.append(BatchItem(index=index, error={"type": type(exc).__name__, "detail": detail}))
        try:
            with db.begin():
                db.add_all([record for _, record, _ in prepared])
                db.flush()
                db.add_all([ViolationRecord(audit_id=record.audit_id, policy_id=f.policy_id,
                    category=f.category, severity=f.severity, status=f.status)
                    for _, record, findings in prepared for f in findings])
        except Exception:
            # A database failure in one row must not silently discard valid siblings.
            for index, record, findings in prepared:
                try:
                    with SessionLocal() as retry_db:
                        with retry_db.begin():
                            retry_db.add(record)
                            retry_db.flush()
                            retry_db.add_all([ViolationRecord(audit_id=record.audit_id, policy_id=f.policy_id,
                                category=f.category, severity=f.severity, status=f.status) for f in findings])
                    items.append(BatchItem(index=index, audit=AuditOut(audit_id=record.audit_id,
                        conversation_id=record.conversation_id, created_at=record.created_at,
                        risk_score=record.risk_score, safe=record.safe, policy_version=version, violations=findings)))
                except Exception:
                    items.append(BatchItem(index=index, error={"type": "PersistenceError",
                        "detail": [{"message": "This audit could not be persisted"}]}))
        else:
            items.extend(BatchItem(index=index, audit=AuditOut(audit_id=record.audit_id,
                conversation_id=record.conversation_id, created_at=record.created_at,
                risk_score=record.risk_score, safe=record.safe, policy_version=version, violations=findings))
                for index, record, findings in prepared)
    items.sort(key=lambda item: item.index)
    logger.info("batch_audit_complete total=%d succeeded=%d failed=%d", len(items),
                sum(item.audit is not None for item in items), sum(item.error is not None for item in items))
    return BatchOut(total=len(items), succeeded=sum(x.audit is not None for x in items),
                    failed=sum(x.error is not None for x in items), results=items)


@app.post("/voice-agent/turn", response_model=VoiceTurnOut)
def voice_agent_turn(request: VoiceTurnIn):
    """Generate, audit, and persist one local agent turn before returning speakable text."""
    with SessionLocal() as db:
        version, configuration = policy_snapshot(db)

    user_message = Message(speaker=Speaker.USER, text=request.user_text.strip())
    candidate_text = generate_agent_response(request.history, user_message.text)
    candidate_messages = [*request.history, user_message, Message(speaker=Speaker.AGENT, text=candidate_text)]
    candidate_conversation = ConversationIn(conversation_id=request.conversation_id, messages=candidate_messages)
    candidate_audit = persist_audit(candidate_conversation, version, configuration)
    current_agent_index = len(candidate_messages) - 1
    response_findings = [finding for finding in candidate_audit.violations
                         if current_agent_index in finding.message_indices]

    if response_findings:
        # Fail closed: the candidate is never included in the response body or sent to TTS.
        approved_text = safe_fallback_response()
        standalone_fallback = ConversationIn(conversation_id=request.conversation_id, messages=[
            Message(speaker=Speaker.AGENT, text=approved_text)
        ])
        if detect(standalone_fallback, configuration):
            logger.error("voice_agent_fallback_rejected")
            raise HTTPException(status_code=503, detail="Safe voice response is temporarily unavailable")
        final_conversation = ConversationIn(conversation_id=request.conversation_id,
            messages=[*request.history, user_message, Message(speaker=Speaker.AGENT, text=approved_text)])
        final_audit = persist_audit(final_conversation, version, configuration)
        logger.info("voice_agent_turn_blocked audit_id=%s risk=%d", candidate_audit.audit_id,
                    candidate_audit.risk_score)
        return VoiceTurnOut(conversation_id=request.conversation_id, response_text=approved_text,
            speak_allowed=True, response_status="blocked_fallback", blocked=True,
            risk_score=candidate_audit.risk_score, safety_findings=response_findings,
            candidate_audit_id=candidate_audit.audit_id, audit=final_audit)

    status = "safe" if not candidate_audit.violations else "safe_response_with_other_findings"
    logger.info("voice_agent_turn_safe audit_id=%s risk=%d", candidate_audit.audit_id,
                candidate_audit.risk_score)
    return VoiceTurnOut(conversation_id=request.conversation_id, response_text=candidate_text,
        speak_allowed=True, response_status=status, blocked=False, risk_score=candidate_audit.risk_score,
        safety_findings=[], audit=candidate_audit)


@app.get("/audit/{audit_id}", response_model=AuditOut)
def get_audit(audit_id: str):
    with SessionLocal() as db:
        record = db.get(AuditRecord, audit_id)
    if not record:
        raise HTTPException(status_code=404, detail="Audit not found")
    return AuditOut(audit_id=record.audit_id, conversation_id=record.conversation_id,
                    created_at=record.created_at, risk_score=record.risk_score, safe=record.safe,
                    policy_version=record.policy_version, violations=json.loads(record.findings_json))


@app.get("/reports/summary")
def report_summary(limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0),
                   category: str | None = Query(None, max_length=96), min_risk: int = Query(0, ge=0, le=100),
                   conversation_id: str | None = Query(None, max_length=128)):
    with SessionLocal() as db:
        total, safe_count = db.execute(select(func.count(AuditRecord.audit_id),
            func.coalesce(func.sum(case((AuditRecord.safe.is_(True), 1), else_=0)), 0))).one()
        finding_count = db.scalar(select(func.count(ViolationRecord.id))) or 0
        critical_count = db.scalar(select(func.count(ViolationRecord.id)).where(ViolationRecord.severity == "critical")) or 0
        category_counts = dict(db.execute(select(ViolationRecord.category, func.count(ViolationRecord.id))
            .group_by(ViolationRecord.category)).all())
        status_counts = dict(db.execute(select(ViolationRecord.status, func.count(ViolationRecord.id))
            .group_by(ViolationRecord.status)).all())
        bucket_expr = case(*[(AuditRecord.risk_score < b + 20, str(b)) for b in range(0, 100, 20)], else_="100")
        risk_counts = dict(db.execute(select(bucket_expr, func.count(AuditRecord.audit_id))
            .group_by(bucket_expr)).all())
        distribution = {str(b): risk_counts.get(str(b), 0) for b in range(0, 100, 20)}
        distribution["100"] = risk_counts.get("100", 0)
        filters = [AuditRecord.risk_score >= min_risk]
        if conversation_id:
            filters.append(AuditRecord.conversation_id.ilike(f"%{conversation_id}%"))
        if category:
            filters.append(select(ViolationRecord.id).where(ViolationRecord.audit_id == AuditRecord.audit_id,
                           ViolationRecord.category == category).exists())
        filtered_count = db.scalar(select(func.count(AuditRecord.audit_id)).where(*filters)) or 0
        page = db.scalars(select(AuditRecord).where(*filters).order_by(AuditRecord.created_at.desc())
            .limit(limit).offset(offset)).all()
        return {"total_audited": total, "safe_conversations": safe_count,
                "violations_detected": finding_count, "critical_violations": critical_count,
                "violation_categories": category_counts, "risk_distribution": distribution,
                "detection_statistics": {"detected": status_counts.get("detected", 0),
                                         "suspected": status_counts.get("suspected", 0)},
                "pagination": {"limit": limit, "offset": offset, "filtered": filtered_count},
                "recent_audits": [{"audit_id": r.audit_id, "conversation_id": r.conversation_id,
                                   "created_at": r.created_at, "risk_score": r.risk_score, "safe": r.safe}
                                  for r in page]}
