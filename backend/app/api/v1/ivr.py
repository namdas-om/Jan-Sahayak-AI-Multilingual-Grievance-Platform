"""Interactive Voice Response (IVR) telephony webhook API for non-smartphone citizens."""
import secrets
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import require_admin, AuthenticatedUserContext
from app.core.security import hash_password
from app.models.department import ComplaintCategory, Department
from app.models.ivr import IVRCallSession
from app.models.user import User, UserRole
from app.services.ai.factory import get_ai_provider
from app.services.complaint_service import ComplaintService
from app.services.notification_service import NotificationService, normalize_phone_e164

router = APIRouter(prefix="/ivr", tags=["IVR Telephony"])

_DTMF_LANGUAGE_MAP = {
    "1": "hi",
    "2": "en",
    "3": "mr",
    "4": "ta",
    "5": "te",
    "6": "bn",
    "7": "gu",
    "8": "kn",
    "9": "pa",
}


def _verify_ivr_secret(x_ivr_secret: Optional[str]) -> None:
    expected = (settings.IVR_WEBHOOK_SECRET or "").strip()
    if expected:
        if not x_ivr_secret or not secrets.compare_digest(x_ivr_secret.strip(), expected):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid IVR webhook secret.")
    elif settings.is_production:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="IVR_WEBHOOK_SECRET is not configured in production.",
        )


@router.post("/welcome")
def ivr_welcome_webhook(
    payload: dict,
    x_ivr_secret: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    """Initial IVR call greeting: creates call session and prompts language selection."""
    _verify_ivr_secret(x_ivr_secret)
    call_sid = str(payload.get("call_sid") or "").strip()
    caller_phone = normalize_phone_e164(payload.get("caller_phone")) or str(payload.get("caller_phone") or "").strip()
    if not call_sid or not caller_phone:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="call_sid and caller_phone are required.")

    session = db.query(IVRCallSession).filter(IVRCallSession.call_sid == call_sid).first()
    if not session:
        session = IVRCallSession(call_sid=call_sid, caller_phone=caller_phone, status="initiated")
        db.add(session)
        db.commit()

    return {
        "call_sid": call_sid,
        "status": session.status,
        "prompt": "Welcome to JanSahayak AI. Press 1 for Hindi, 2 for English, 3 for Marathi, 4 for Tamil, 5 for Telugu.",
        "supported_digits": _DTMF_LANGUAGE_MAP,
    }


@router.post("/language")
def ivr_language_selection(
    payload: dict,
    x_ivr_secret: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    _verify_ivr_secret(x_ivr_secret)
    call_sid = str(payload.get("call_sid") or "").strip()
    digit = str(payload.get("digit") or "1").strip()
    lang_code = _DTMF_LANGUAGE_MAP.get(digit, str(payload.get("language_code") or "hi"))

    session = db.query(IVRCallSession).filter(IVRCallSession.call_sid == call_sid).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="IVR call session not found.")

    session.selected_language = lang_code
    session.status = "language_selected"
    db.commit()
    return {
        "call_sid": call_sid,
        "selected_language": lang_code,
        "prompt": "Please describe your civic grievance after the beep.",
    }


@router.post("/recording")
async def ivr_process_recording(
    payload: dict,
    x_ivr_secret: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    """Processes recorded IVR grievance, classifies via AI, registers complaint, and confirms ticket ID."""
    _verify_ivr_secret(x_ivr_secret)
    call_sid = str(payload.get("call_sid") or "").strip()
    session = db.query(IVRCallSession).filter(IVRCallSession.call_sid == call_sid).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="IVR call session not found.")

    try:
        transcript_text = str(payload.get("transcript_text") or "").strip()
        recording_url = str(payload.get("recording_url") or "").strip() or None
        session.recording_url = recording_url

        if not transcript_text:
            raise ValueError("Empty voice transcription received from telephony provider.")

        session.transcription = transcript_text
        session.status = "recorded"

        provider = get_ai_provider()
        cats = [{"id": c.id, "name": c.name} for c in db.query(ComplaintCategory).filter(ComplaintCategory.is_active == True).all()]
        depts = [{"id": d.id, "name": d.name} for d in db.query(Department).filter(Department.is_active == True).all()]

        analysis = await provider.classify_and_analyze(
            title=transcript_text[:80],
            description=transcript_text,
            detected_language=session.selected_language,
            available_categories=cats,
            available_departments=depts,
        )

        # Find or create citizen account tied to verified caller phone
        phone_digits = "".join(ch for ch in session.caller_phone if ch.isdigit())
        citizen = db.query(User).filter(User.phone_number == session.caller_phone).first()
        if not citizen:
            synthetic_email = f"ivr.{phone_digits}@citizen.jansahayak.gov.in"
            citizen = db.query(User).filter(User.email == synthetic_email).first()
        if not citizen:
            citizen = User(
                email=f"ivr.{phone_digits}@citizen.jansahayak.gov.in",
                hashed_password=hash_password(secrets.token_urlsafe(24)),
                full_name=f"IVR Citizen ({session.caller_phone})",
                preferred_language=session.selected_language,
                phone_number=session.caller_phone,
                account_status="active",
            )
            db.add(citizen)
            db.flush()
            db.add(UserRole(user_id=citizen.id, role="citizen"))

        complaint = ComplaintService.create_complaint(
            db=db,
            citizen_id=citizen.id,
            title=f"IVR Grievance: {transcript_text[:60]}",
            description=transcript_text,
            language=session.selected_language,
            ai_summary=analysis.get("summary"),
            category_id=analysis.get("suggested_category_id"),
            assigned_department_id=analysis.get("suggested_department_id"),
            ai_suggested_department_id=analysis.get("suggested_department_id"),
            ai_confidence=analysis.get("confidence"),
            ai_suggested_urgency=analysis.get("suggested_urgency"),
            priority=analysis.get("suggested_urgency") or "medium",
        )

        session.complaint_id = complaint.id
        session.ticket_id = complaint.ticket_id
        session.status = "registered"
        db.commit()

        NotificationService.dispatch(
            db=db,
            recipient_id=citizen.id,
            complaint_id=complaint.id,
            title=f"IVR Grievance Registered: {complaint.ticket_id}",
            message=f"Your voice grievance has been registered with Ticket ID {complaint.ticket_id}.",
            event_type="ivr_registered",
            commit=True,
        )

        return {
            "call_sid": call_sid,
            "status": "registered",
            "ticket_id": complaint.ticket_id,
            "complaint_id": complaint.id,
            "suggested_category": analysis.get("suggested_category"),
            "confirmation_prompt": f"Thank you. Your grievance has been registered. Your reference ticket number is {complaint.ticket_id}.",
        }
    except Exception as exc:
        session.status = "failed"
        session.error_message = str(exc)[:300]
        db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"IVR processing failed: {exc}")


@router.get("/calls/{call_sid}")
def get_ivr_call_status(
    call_sid: str,
    admin: AuthenticatedUserContext = Depends(require_admin),
    db: Session = Depends(get_db),
):
    session = db.query(IVRCallSession).filter(IVRCallSession.call_sid == call_sid).first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="IVR call session not found.")
    return {
        "call_sid": session.call_sid,
        "caller_phone": session.caller_phone,
        "selected_language": session.selected_language,
        "status": session.status,
        "ticket_id": session.ticket_id,
        "complaint_id": session.complaint_id,
        "error_message": session.error_message,
        "created_at": session.created_at,
    }
