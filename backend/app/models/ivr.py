from sqlalchemy import Column, String, DateTime, ForeignKey, Text
from app.core.database import Base
from app.models.user import generate_uuid, utc_now


class IVRCallSession(Base):
    __tablename__ = "ivr_call_sessions"

    id = Column(String(36), primary_key=True, default=generate_uuid)
    call_sid = Column(String(64), unique=True, nullable=False, index=True)
    caller_phone = Column(String(30), nullable=False, index=True)
    selected_language = Column(String(20), default="hi", nullable=False)
    recording_url = Column(String(500), nullable=True)
    transcription = Column(Text, nullable=True)
    complaint_id = Column(String(36), ForeignKey("complaints.id", ondelete="SET NULL"), nullable=True)
    ticket_id = Column(String(32), nullable=True)
    status = Column(String(30), default="initiated", nullable=False)  # initiated, language_selected, recorded, registered, failed
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)
