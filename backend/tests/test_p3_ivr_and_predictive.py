from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password, create_access_token
from app.models.department import Department, ComplaintCategory
from app.models.user import User, UserRole
from app.services.complaint_service import ComplaintService


def _auth_headers(user_id: str, role: str, dept_id: str | None = None) -> dict:
    tok = create_access_token(subject=user_id, role=role, department_id=dept_id)
    return {"Authorization": f"Bearer {tok}"}


def test_ivr_end_to_end_call_flow(client: TestClient, db_session: Session, monkeypatch):
    from app.core import config as cfg

    monkeypatch.setattr(cfg.settings, "IVR_WEBHOOK_SECRET", "ivr-secret-key")

    admin = User(email="ivradmin@test.in", hashed_password=hash_password("Pass@1234"), full_name="Admin")
    dept = Department(name="Water P3", code="WP3")
    cat = ComplaintCategory(name="Water Supply P3", code="CAT_WP3")
    db_session.add_all([admin, dept, cat])
    db_session.flush()
    db_session.add(UserRole(user_id=admin.id, role="system_admin"))
    db_session.commit()

    # Unauthorized without secret
    unauth = client.post("/api/v1/ivr/welcome", json={"call_sid": "CA123", "caller_phone": "9876543210"})
    assert unauth.status_code == 401

    hdr = {"X-IVR-Secret": "ivr-secret-key"}
    w = client.post("/api/v1/ivr/welcome", json={"call_sid": "CA123", "caller_phone": "9876543210"}, headers=hdr)
    assert w.status_code == 200
    assert w.json()["status"] == "initiated"

    l = client.post("/api/v1/ivr/language", json={"call_sid": "CA123", "digit": "1"}, headers=hdr)
    assert l.status_code == 200
    assert l.json()["selected_language"] == "hi"

    rec = client.post(
        "/api/v1/ivr/recording",
        json={
            "call_sid": "CA123",
            "recording_url": "https://telephony.example/rec/CA123.wav",
            "transcript_text": "हमारे इलाके में पानी की पाइप लाइन टूट गई है",
        },
        headers=hdr,
    )
    assert rec.status_code == 200
    assert rec.json()["status"] == "registered"
    assert rec.json()["ticket_id"].startswith("JSA-")

    status_resp = client.get("/api/v1/ivr/calls/CA123", headers=_auth_headers(admin.id, "system_admin"))
    assert status_resp.status_code == 200
    assert status_resp.json()["ticket_id"] == rec.json()["ticket_id"]


def test_predictive_maintenance_insufficient_and_sufficient_data(client: TestClient, db_session: Session):
    admin = User(email="predadmin@test.in", hashed_password=hash_password("Pass@1234"), full_name="Admin")
    cit = User(email="predcit@test.in", hashed_password=hash_password("Pass@1234"), full_name="Cit")
    dept = Department(name="Drainage P3", code="DP3")
    cat = ComplaintCategory(name="Drainage P3", code="CAT_DP3")
    db_session.add_all([admin, cit, dept, cat])
    db_session.flush()
    db_session.add(UserRole(user_id=admin.id, role="system_admin"))
    db_session.commit()

    # Create 4 recurring drainage complaints in Andheri West
    for i in range(4):
        ComplaintService.create_complaint(
            db=db_session,
            citizen_id=cit.id,
            title=f"Blocked storm drain {i}",
            description="Repeated waterlogging and blocked drain on Link Road.",
            category_id=cat.id,
            assigned_department_id=dept.id,
            locality="Andheri West",
            district="Mumbai",
            state="Maharashtra",
        )

    resp = client.get("/api/v1/admin/predictive-insights", headers=_auth_headers(admin.id, "system_admin"))
    assert resp.status_code == 200
    data = resp.json()
    assert data["data_sufficiency"] == "sufficient"
    assert len(data["hotspots"]) >= 1
    assert data["hotspots"][0]["area"] == "Andheri West"
    assert data["hotspots"][0]["historical_count"] == 4
