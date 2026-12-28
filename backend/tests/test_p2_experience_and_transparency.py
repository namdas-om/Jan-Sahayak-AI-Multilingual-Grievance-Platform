from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password, create_access_token
from app.models.department import Department
from app.models.notification import NotificationDeliveryLog
from app.models.user import User, UserRole
from app.services.complaint_service import ComplaintService
from app.services.notification_service import NotificationService


def _auth_headers(user_id: str, role: str, dept_id: str | None = None) -> dict:
    tok = create_access_token(subject=user_id, role=role, department_id=dept_id)
    return {"Authorization": f"Bearer {tok}"}


def test_citizen_resolution_verification_accept_and_reject(client: TestClient, db_session: Session):
    cit = User(email="vercit@test.in", hashed_password=hash_password("Pass@1234"), full_name="Ver Citizen")
    off = User(email="veroff@test.in", hashed_password=hash_password("Pass@1234"), full_name="Ver Officer")
    dept = Department(name="Water P2", code="WP2")
    db_session.add_all([cit, off, dept])
    db_session.flush()
    db_session.add(UserRole(user_id=cit.id, role="citizen"))
    db_session.add(UserRole(user_id=off.id, role="department_officer", department_id=dept.id))
    db_session.commit()

    c = ComplaintService.create_complaint(
        db=db_session,
        citizen_id=cit.id,
        title="Leakage at Sector 9",
        description="Continuous water leakage near Sector 9 park.",
        assigned_department_id=dept.id,
    )
    ComplaintService.assign_complaint(db_session, c, off.id, dept.id, off.id)
    ComplaintService.update_status(db_session, c, "resolved", off.id, resolution_summary="Pipe sealed.")

    # Citizen rejects resolution -> status becomes 'reopened'
    rej = client.post(
        f"/api/v1/complaints/{c.id}/verify-resolution",
        json={"accepted": False, "comment": "Water is still leaking today."},
        headers=_auth_headers(cit.id, "citizen"),
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "reopened"

    # Officer resolves again -> citizen accepts -> status becomes 'closed'
    ComplaintService.update_status(db_session, c, "in_progress", off.id)
    ComplaintService.update_status(db_session, c, "resolved", off.id, resolution_summary="Replaced main valve.")
    acc = client.post(
        f"/api/v1/complaints/{c.id}/verify-resolution",
        json={"accepted": True, "comment": "Fixed properly!", "rating": 5},
        headers=_auth_headers(cit.id, "citizen"),
    )
    assert acc.status_code == 200
    assert acc.json()["status"] == "closed"


def test_public_transparency_dashboard_zero_pii(client: TestClient, db_session: Session):
    cit = User(email="secret.citizen@test.in", hashed_password=hash_password("Pass@1234"), full_name="Secret Name")
    dept = Department(name="Public P2 Dept", code="PP2")
    db_session.add_all([cit, dept])
    db_session.commit()

    ComplaintService.create_complaint(
        db=db_session,
        citizen_id=cit.id,
        title="Private streetlight complaint",
        description="Streetlight broken outside my personal residence.",
        assigned_department_id=dept.id,
        state="Maharashtra",
        district="Pune",
    )

    resp = client.get("/api/v1/public/transparency")
    assert resp.status_code == 200
    body_text = resp.text
    assert "secret.citizen@test.in" not in body_text
    assert "Secret Name" not in body_text
    assert "Private streetlight complaint" not in body_text
    data = resp.json()
    assert data["total_complaints"] >= 1
    assert "department_distribution" in data
    assert "monthly_trends" in data
    assert "geographic_distribution" in data


def test_whatsapp_consent_and_dedup_notification_service(client: TestClient, db_session: Session):
    cit = User(
        email="wacit@test.in",
        hashed_password=hash_password("Pass@1234"),
        full_name="WA Citizen",
        phone_number="9876543210",
    )
    db_session.add(cit)
    db_session.commit()

    # Enable WhatsApp consent via API
    pref_resp = client.patch(
        "/api/v1/notifications/preferences",
        json={"whatsapp_enabled": True},
        headers=_auth_headers(cit.id, "citizen"),
    )
    assert pref_resp.status_code == 200
    assert pref_resp.json()["whatsapp_enabled"] is True

    # Dispatch twice with same event_type -> deduplicated
    NotificationService.dispatch(
        db=db_session,
        recipient_id=cit.id,
        title="Ticket Registered",
        message="Your ticket has been registered.",
        complaint_id=None,
        event_type="test_wa_event",
        commit=True,
    )
    NotificationService.dispatch(
        db=db_session,
        recipient_id=cit.id,
        title="Ticket Registered",
        message="Your ticket has been registered.",
        complaint_id=None,
        event_type="test_wa_event",
        commit=True,
    )

    wa_logs = (
        db_session.query(NotificationDeliveryLog)
        .filter(NotificationDeliveryLog.recipient_id == cit.id, NotificationDeliveryLog.channel == "whatsapp")
        .all()
    )
    assert len(wa_logs) == 1
    assert wa_logs[0].status == "awaiting_credentials"
