import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import JSON, DateTime, String, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from starlette.middleware.trustedhost import TrustedHostMiddleware

from speech import MODEL_ID, SpeechUnavailable, synthesize_tamil
from workflow import CATEGORIES, QUESTIONS, STATUSES, SUPPORTED_LOCALITIES, WELCOME, conversation, normalize

ROOT = Path(__file__).resolve().parent.parent
logger = logging.getLogger("nammavoice")


class Base(DeclarativeBase):
    pass


class CitizenSession(Base):
    __tablename__ = "citizen_sessions"
    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    state: Mapped[dict[str, Any]] = mapped_column(JSON)
    history: Mapped[list[dict[str, str]]] = mapped_column(JSON)


class Complaint(Base):
    __tablename__ = "complaints"
    reference: Mapped[str] = mapped_column(String(40), primary_key=True)
    owner: Mapped[str] = mapped_column(String(64), index=True)
    draft: Mapped[dict[str, Any]] = mapped_column(JSON)
    street_key: Mapped[str] = mapped_column(String(250), index=True)
    department: Mapped[str] = mapped_column(String(250))
    status: Mapped[str] = mapped_column(String(30), default="registered")
    access_hash: Mapped[str] = mapped_column(String(64))
    assignee: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    audit: Mapped[list[dict[str, str]]] = mapped_column(JSON)


class TurnReceipt(Base):
    __tablename__ = "turn_receipts"
    key: Mapped[str] = mapped_column(String(110), primary_key=True)
    response: Mapped[dict[str, Any]] = mapped_column(JSON)


def make_engine(url: str):
    engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30} if url.startswith("sqlite") else {})
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def configure_sqlite(connection, _record):
            connection.isolation_level = None

        @event.listens_for(engine, "begin")
        def begin_sqlite(connection):
            # Serialize local writes so retried confirmations cannot register twice.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
    return engine


def now() -> datetime:
    return datetime.now(timezone.utc)


def public_complaint(complaint: Complaint) -> dict[str, Any]:
    return {
        "reference": complaint.reference, "details": complaint.draft,
        "department": complaint.department, "status": complaint.status,
        "status_tamil": STATUSES[complaint.status], "assignee": complaint.assignee,
        "created_at": complaint.created_at.isoformat(), "audit": complaint.audit,
    }


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    request_id: str = Field(pattern=r"^[a-zA-Z0-9-]{16,64}$")


class TrackRequest(BaseModel):
    reference: str = Field(min_length=5, max_length=40)
    access_code: str = Field(min_length=1, max_length=80)


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)

    @field_validator("text")
    @classmethod
    def valid_speech(cls, value: str) -> str:
        if not value.strip() or "\0" in value or not any(char.isalnum() for char in value):
            raise ValueError("Provide non-empty speech text without null characters.")
        return value.strip()


class StaffUpdate(BaseModel):
    status: str
    assignee: str = Field(default="", max_length=100)
    note: str = Field(min_length=3, max_length=500)


def create_app(database_url: str | None = None, *, prewarm_speech: bool = True) -> FastAPI:
    data_directory = Path(os.environ.get("NAMMAVOICE_DATA_DIR", str(ROOT)))
    engine = make_engine(database_url or os.environ.get("DATABASE_URL", f"sqlite:///{data_directory / 'nammavoice.db'}"))
    logger.warning("Staff dashboard has no password. Do not expose this server publicly.")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        Base.metadata.create_all(engine)
        stopped = threading.Event()

        def prepare_voice() -> None:
            try:
                for text in [WELCOME + "\n" + QUESTIONS["category"], *QUESTIONS.values()]:
                    if stopped.is_set():
                        return
                    synthesize_tamil(text)
                logger.info("Local Tamil voice loaded; standard replies are cached.")
            except SpeechUnavailable:
                logger.exception("Tamil voice preparation failed. Hear reply will retry; check speech setup.")

        if prewarm_speech:
            threading.Thread(target=prepare_voice, name="tamil-speech-warmup", daemon=True).start()
        try:
            yield
        finally:
            stopped.set()
            engine.dispose()

    app = FastAPI(title="NammaVoice local demo", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    def database():
        with Session(engine) as db, db.begin():
            yield db

    def citizen(db: Annotated[Session, Depends(database)], authorization: Annotated[str | None, Header()] = None) -> CitizenSession:
        token = authorization.removeprefix("Bearer ") if authorization else ""
        session = db.scalar(select(CitizenSession).where(CitizenSession.token == token).with_for_update())
        if not session:
            raise HTTPException(401, "Session missing or expired. Start a new conversation.")
        return session

    def speech_citizen(authorization: Annotated[str | None, Header()] = None) -> None:
        # Release the database lock before potentially slow CPU speech generation.
        with Session(engine) as db, db.begin():
            citizen(db, authorization)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/api/health")
    def health():
        return {"status": "ok", "mode": "local-demo", "llm": False}

    @app.get("/api/config")
    def config():
        return {
            "categories": {key: item["label"] for key, item in CATEGORIES.items()},
            "localities": {key: item[0] for key, item in SUPPORTED_LOCALITIES.items()},
            "statuses": STATUSES,
        }

    @app.post("/api/sessions")
    def start(db: Annotated[Session, Depends(database)]):
        token = secrets.token_urlsafe(32)
        state: dict[str, Any] = {"stage": "category", "draft": {}}
        history = [{"role": "assistant", "text": WELCOME + "\n" + QUESTIONS["category"]}]
        db.add(CitizenSession(token=token, state=state, history=history))
        return {"token": token, "state": state, "history": history}

    @app.get("/api/session")
    def get_session(session: Annotated[CitizenSession, Depends(citizen)]):
        return {"state": session.state, "history": session.history}

    @app.post("/api/speech", dependencies=[Depends(speech_citizen)])
    def speech(body: SpeechRequest):
        try:
            audio = synthesize_tamil(body.text)
        except SpeechUnavailable as error:
            logger.exception("Local Tamil speech generation failed.")
            raise HTTPException(503, str(error)) from error
        return Response(content=audio, media_type="audio/wav", headers={"X-Speech-Language": "ta", "X-Speech-Model": MODEL_ID})

    @app.post("/api/reset")
    def reset(session: Annotated[CitizenSession, Depends(citizen)]):
        session.state = {"stage": "category", "draft": {}}
        session.history = [{"role": "assistant", "text": WELCOME + "\n" + QUESTIONS["category"]}]
        return {"state": session.state, "history": session.history}

    @app.post("/api/chat")
    def chat(message: Message, db: Annotated[Session, Depends(database)], session: Annotated[CitizenSession, Depends(citizen)]):
        receipt_key = session.token + ":" + message.request_id
        receipt = db.get(TurnReceipt, receipt_key)
        if receipt:
            return receipt.response
        text = message.text.strip()
        if not text:
            raise HTTPException(422, "Message cannot be blank.")
        reference_match = re.search(r"NV-\d{8}-[A-F0-9]{12}", text.upper())
        registration = None
        duplicates: list[dict[str, Any]] = []
        if normalize(text) in ("status", "track", "நிலை", "புகார் நிலை", "என் புகார் நிலை என்ன", "complaint status"):
            latest = db.scalar(select(Complaint).where(Complaint.owner == session.token).order_by(Complaint.created_at.desc()))
            reply = (
                f"{latest.reference}: {STATUSES[latest.status]}. இது செயல்விளக்கப் பதிவு."
                if latest else "இந்த அமர்வில் புகார் இல்லை. வேறு சாதனத்தில் பதிவு செய்திருந்தால் கண்காணிப்பு படிவத்தைப் பயன்படுத்தவும்."
            )
        elif reference_match:
            complaint = db.get(Complaint, reference_match.group())
            reply = (
                f"{complaint.reference}: {STATUSES[complaint.status]}. இது செயல்விளக்கப் பதிவு."
                if complaint and complaint.owner == session.token
                else "இந்த உரையாடலில் அந்த புகார் கிடைக்கவில்லை. வேறு சாதனத்தில் பதிவு செய்திருந்தால் கண்காணிப்பு படிவத்தில் குறிப்பு எண் மற்றும் அணுகல் குறியீட்டை உள்ளிடுங்கள்."
            )
        else:
            result = conversation.invoke({"state": session.state, "text": text, "reply": "", "action": "none"})
            session.state = result["state"]
            reply = result["reply"]
            draft = session.state.get("draft", {})
            if result["action"] == "review":
                candidates = db.scalars(select(Complaint).where(
                    Complaint.street_key == normalize(draft["street"]),
                    Complaint.status != "resolved",
                )).all()
                duplicates = [
                    {"category": item.draft["category"], "status": item.status}
                    for item in candidates
                    if item.draft["category"] == draft["category"] and item.draft["locality"] == draft["locality"]
                ]
                if duplicates:
                    reply += f"\nஇதே இடத்தில் இதே வகையில் {len(duplicates)} நிலுவைப் புகார் உள்ளது. மீண்டும் பதிவு செய்ய வேண்டுமா?"
                reply += "\nஇந்த விவரங்களுடன் செயல்விளக்கப் புகாரைப் பதிவு செய்யலாமா? 'ஆம்' அல்லது 'இல்லை' என்று சொல்லுங்கள்."
            elif result["action"] == "register":
                reference = "NV-" + now().strftime("%Y%m%d") + "-" + secrets.token_hex(6).upper()
                access_code = secrets.token_hex(6).upper()
                complaint = Complaint(
                    reference=reference, owner=session.token, draft=draft,
                    street_key=normalize(draft["street"]),
                    department=CATEGORIES[draft["category"]]["department"], status="registered",
                    access_hash=hashlib.sha256(access_code.encode()).hexdigest(),
                    assignee="", created_at=now(),
                    audit=[{"at": now().isoformat(), "status": "registered", "note": "Citizen explicitly confirmed demo registration."}],
                )
                db.add(complaint)
                session.state = {**session.state, "stage": "complete", "reference": reference}
                reply = f"செயல்விளக்கப் புகார் பதிவு செய்யப்பட்டது. குறிப்பு எண்: {reference}. அணுகல் குறியீடு: {access_code}. இவற்றைப் பாதுகாப்பாகச் சேமிக்கவும். இது அரசு பதிவு அல்ல."
                registration = {"reference": reference, "access_code": access_code}
        session.history = session.history[-98:] + [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
        response = {"state": session.state, "history": session.history, "reply": reply,
                    "registration": registration, "duplicates": duplicates}
        db.add(TurnReceipt(key=receipt_key, response=response))
        return response

    @app.get("/api/complaints")
    def own_complaints(db: Annotated[Session, Depends(database)], session: Annotated[CitizenSession, Depends(citizen)]):
        return [public_complaint(item) for item in db.scalars(
            select(Complaint).where(Complaint.owner == session.token).order_by(Complaint.created_at.desc())
        ).all()]

    @app.post("/api/track")
    def track(body: TrackRequest, db: Annotated[Session, Depends(database)]):
        complaint = db.get(Complaint, body.reference.strip().upper())
        supplied = hashlib.sha256(body.access_code.strip().upper().encode()).hexdigest()
        expected = complaint.access_hash if complaint else "0" * 64
        if not hmac.compare_digest(supplied, expected) or not complaint:
            raise HTTPException(404, "Complaint not found or access code incorrect.")
        return public_complaint(complaint)

    @app.get("/api/staff/complaints")
    def staff_complaints(db: Annotated[Session, Depends(database)]):
        return [public_complaint(item) for item in db.scalars(
            select(Complaint).order_by(Complaint.created_at.desc())
        ).all()]

    @app.patch("/api/staff/complaints/{reference}")
    def update(reference: str, body: StaffUpdate, db: Annotated[Session, Depends(database)]):
        if body.status not in STATUSES or len(body.note.strip()) < 3:
            raise HTTPException(422, "Choose a valid status and provide an audit note.")
        complaint = db.scalar(select(Complaint).where(Complaint.reference == reference).with_for_update())
        if not complaint:
            raise HTTPException(404, "Complaint not found.")
        transitions = {
            "registered": {"registered", "assigned", "in_progress"},
            "assigned": {"assigned", "in_progress"},
            "in_progress": {"in_progress", "resolved"},
            "resolved": {"resolved", "in_progress"},
        }
        if body.status not in transitions[complaint.status]:
            raise HTTPException(409, "Invalid status transition. Move through in_progress before resolution.")
        if body.status == "assigned" and not body.assignee.strip():
            raise HTTPException(422, "An assigned complaint must have an assignee.")
        complaint.status = body.status
        complaint.assignee = body.assignee.strip()
        complaint.audit = complaint.audit + [{
            "at": now().isoformat(), "status": body.status, "note": body.note.strip(),
            "assignee": complaint.assignee,
        }]
        return public_complaint(complaint)

    return app


app = create_app()
