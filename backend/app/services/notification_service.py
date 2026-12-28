"""Centralized multi-channel notification service (In-App, Email, SMS, WhatsApp Business API)."""
import logging
import re
from typing import Optional
import httpx
from sqlalchemy.orm import Session
from app.core.config import settings
from app.models.notification import Notification, NotificationPreference, NotificationDeliveryLog
from app.models.user import User

logger = logging.getLogger(__name__)


def normalize_phone_e164(phone: Optional[str]) -> Optional[str]:
    if not phone:
        return None
    digits = re.sub(r"[^\d+]", "", phone.strip())
    if digits.startswith("+") and 10 <= len(digits) <= 16:
        return digits
    only_digits = re.sub(r"\D", "", digits)
    if len(only_digits) == 10:
        return f"+91{only_digits}"
    if 11 <= len(only_digits) <= 15:
        return f"+{only_digits}"
    return None


class NotificationService:
    @staticmethod
    def dispatch(
        db: Session,
        recipient_id: str,
        title: str,
        message: str,
        complaint_id: Optional[str] = None,
        event_type: str = "general",
        template_name: str = "grievance_status_update",
        commit: bool = False,
    ) -> None:
        """
        Centralized dispatcher across In-App, Email, SMS, and WhatsApp (with consent & dedup).
        Never exposes confidential details in external notifications.
        """
        user = db.query(User).filter(User.id == recipient_id).first()
        if not user:
            return
        prefs = db.query(NotificationPreference).filter(NotificationPreference.user_id == recipient_id).first()

        # 1. In-App Notification
        in_app_allowed = prefs.in_app_enabled if prefs else True
        notif_obj: Optional[Notification] = None
        if in_app_allowed:
            dedup_inapp = f"{event_type}:{complaint_id or 'none'}:{recipient_id}:in_app"
            existing_log = db.query(NotificationDeliveryLog).filter(NotificationDeliveryLog.idempotency_key == dedup_inapp).first()
            if not existing_log:
                notif_obj = Notification(
                    recipient_id=recipient_id,
                    complaint_id=complaint_id,
                    channel="in_app",
                    title=title[:255],
                    message=message,
                    status="sent",
                )
                db.add(notif_obj)
                db.flush()
                db.add(
                    NotificationDeliveryLog(
                        notification_id=notif_obj.id,
                        recipient_id=recipient_id,
                        complaint_id=complaint_id,
                        channel="in_app",
                        provider="internal_db",
                        template_name=template_name,
                        status="sent",
                        idempotency_key=dedup_inapp,
                    )
                )

        # 2. WhatsApp Business API (requires explicit user consent + valid phone + credentials)
        if prefs and prefs.whatsapp_enabled:
            dedup_wa = f"{event_type}:{complaint_id or 'none'}:{recipient_id}:whatsapp"
            if not db.query(NotificationDeliveryLog).filter(NotificationDeliveryLog.idempotency_key == dedup_wa).first():
                phone_e164 = normalize_phone_e164(user.phone_number)
                if not phone_e164:
                    db.add(
                        NotificationDeliveryLog(
                            recipient_id=recipient_id,
                            complaint_id=complaint_id,
                            channel="whatsapp",
                            provider="whatsapp_cloud_api",
                            template_name=template_name,
                            status="failed",
                            error_message="Invalid or missing phone number.",
                            idempotency_key=dedup_wa,
                        )
                    )
                elif not settings.WHATSAPP_API_TOKEN or not settings.WHATSAPP_PHONE_NUMBER_ID:
                    db.add(
                        NotificationDeliveryLog(
                            recipient_id=recipient_id,
                            complaint_id=complaint_id,
                            channel="whatsapp",
                            provider="whatsapp_cloud_api",
                            template_name=template_name,
                            status="awaiting_credentials",
                            error_message="WHATSAPP_API_TOKEN / WHATSAPP_PHONE_NUMBER_ID not configured.",
                            idempotency_key=dedup_wa,
                        )
                    )
                else:
                    wa_status, wa_msg_id, wa_err = NotificationService._send_whatsapp_template(
                        to_phone=phone_e164,
                        template_name=template_name,
                        body_text=title,
                    )
                    db.add(
                        NotificationDeliveryLog(
                            recipient_id=recipient_id,
                            complaint_id=complaint_id,
                            channel="whatsapp",
                            provider="whatsapp_cloud_api",
                            template_name=template_name,
                            status=wa_status,
                            provider_message_id=wa_msg_id,
                            error_message=wa_err,
                            idempotency_key=dedup_wa,
                        )
                    )

        if commit:
            db.commit()

    @staticmethod
    def _send_whatsapp_template(
        to_phone: str,
        template_name: str,
        body_text: str,
    ) -> tuple[str, Optional[str], Optional[str]]:
        url = (
            f"https://graph.facebook.com/{settings.WHATSAPP_API_VERSION}/"
            f"{settings.WHATSAPP_PHONE_NUMBER_ID}/messages"
        )
        payload = {
            "messaging_product": "whatsapp",
            "to": to_phone.lstrip("+"),
            "type": "template",
            "template": {
                "name": template_name,
                "language": {"code": "en"},
                "components": [
                    {
                        "type": "body",
                        "parameters": [{"type": "text", "text": body_text[:100]}],
                    }
                ],
            },
        }
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.post(
                    url,
                    headers={"Authorization": f"Bearer {settings.WHATSAPP_API_TOKEN}"},
                    json=payload,
                )
                if resp.status_code in (200, 201):
                    msg_id = (resp.json().get("messages") or [{}])[0].get("id")
                    return "sent", msg_id, None
                return "failed", None, f"HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            logger.warning("WhatsApp delivery error: %s", exc)
            return "failed", None, str(exc)[:200]
