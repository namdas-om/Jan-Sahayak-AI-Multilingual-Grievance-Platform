import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import hash_password, verify_password, needs_rehash
from app.models.complaint import Complaint, ComplaintAssignment, ComplaintStatusHistory
from app.models.department import Department
from app.models.audit import AuditLog
from app.models.user import User, UserRole
from app.services.complaint_service import ComplaintService


def test_argon2id_hashing_and_legacy_pbkdf2_migration(client: TestClient, db_session: Session):
    # 1. New hashes use Argon2id
    argon_hash = hash_password("StrongPass@2026")
    assert argon_hash.startswith("$argon2id$")
    assert verify_password("StrongPass@2026", argon_hash) is True
    assert verify_password("WrongPass", argon_hash) is False
    assert needs_rehash(argon_hash) is False

    # 2. Legacy PBKDF2 hash verifies and upgrades to Argon2id on login
    salt = secrets.token_hex(16)
    pb_bytes = hashlib.pbkdf2_hmac("sha256", b"LegacyPass@2026", salt.encode("utf-8"), 2000)
    legacy_hash = f"pbkdf2:sha256:2000${salt}${pb_bytes.hex()}"
    assert needs_rehash(legacy_hash) is True

    user = User(
        email="legacy@jansahayak.gov.in",
        hashed_password=legacy_hash,
        full_name="Legacy User",
        preferred_language="en",
        account_status="active",
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(UserRole(user_id=user.id, role="citizen"))
    db_session.commit()

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "legacy@jansahayak.gov.in", "password": "LegacyPass@2026"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "access_token" in data
    assert "refresh_token" in data

    db_session.refresh(user)
    assert user.hashed_password.startswith("$argon2id$")


def test_refresh_token_rotation_and_logout_revocation(client: TestClient, db_session: Session):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": "rotator@jansahayak.gov.in",
            "password": "StrongPass@2026",
            "full_name": "Token Rotator",
            "preferred_language": "en",
        },
    )
    assert reg.status_code == 201
    access1 = reg.json()["access_token"]
    refresh1 = reg.json()["refresh_token"]

    # Rotate refresh token
    ref_resp = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh1})
    assert ref_resp.status_code == 200
    access2 = ref_resp.json()["access_token"]
    refresh2 = ref_resp.json()["refresh_token"]
    assert refresh2 != refresh1

    # Reusing already-rotated refresh1 must fail (and revoke active tokens)
    reuse_resp = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh1})
    assert reuse_resp.status_code == 401

    # Logout revokes access2 JTI immediately
    logout_resp = client.post(
        "/api/v1/auth/logout",
        json={"refresh_token": refresh2},
        headers={"Authorization": f"Bearer {access2}"},
    )
    assert logout_resp.status_code == 200

    me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access2}"})
    assert me_resp.status_code == 401


def test_production_config_fails_safely_without_jwt_secret_and_disables_demo():
    prod_missing = Settings(APP_ENV="production", JWT_SECRET="", SUPABASE_JWT_SECRET="", DEMO_MODE=None, _env_file=None)
    assert prod_missing.is_demo_enabled is False
    try:
        _ = prod_missing.effective_jwt_secret
        assert False, "Expected RuntimeError when production JWT secret is missing"
    except RuntimeError as exc:
        assert "CRITICAL SECURITY ERROR" in str(exc)

    prod_valid = Settings(
        APP_ENV="production",
        JWT_SECRET="super-secure-production-secret-key-at-least-32-chars",
        DEMO_MODE=None,
        _env_file=None,
    )
    assert prod_valid.effective_jwt_secret.startswith("super-secure")
    assert prod_valid.is_demo_enabled is False


def test_assignment_history_records_actual_previous_status_and_reassignment(db_session: Session):
    citizen = User(email="c_assign@test.in", hashed_password=hash_password("Pass@1234"), full_name="Cit")
    head = User(email="h_assign@test.in", hashed_password=hash_password("Pass@1234"), full_name="Head")
    off1 = User(email="o1_assign@test.in", hashed_password=hash_password("Pass@1234"), full_name="Off1")
    off2 = User(email="o2_assign@test.in", hashed_password=hash_password("Pass@1234"), full_name="Off2")
    dept = Department(name="Test Water Dept", code="TWD")
    db_session.add_all([citizen, head, off1, off2, dept])
    db_session.commit()

    complaint = ComplaintService.create_complaint(
        db=db_session,
        citizen_id=citizen.id,
        title="Broken water main",
        description="Water main burst near main market road.",
        assigned_department_id=dept.id,
    )
    assert complaint.status == "submitted"

    # Assign from 'submitted' -> must record previous_status='submitted', NOT 'under_review'
    ComplaintService.assign_complaint(
        db=db_session,
        complaint=complaint,
        assigned_by_id=head.id,
        department_id=dept.id,
        officer_id=off1.id,
        reason="Initial field dispatch",
    )
    latest_hist = (
        db_session.query(ComplaintStatusHistory)
        .filter(ComplaintStatusHistory.complaint_id == complaint.id, ComplaintStatusHistory.new_status == "assigned")
        .first()
    )
    assert latest_hist is not None
    assert latest_hist.previous_status == "submitted"

    # Reassign to off2 -> prior assignment must get unassigned_at
    ComplaintService.assign_complaint(
        db=db_session,
        complaint=complaint,
        assigned_by_id=head.id,
        department_id=dept.id,
        officer_id=off2.id,
        reason="Load balancing",
    )
    assignments = (
        db_session.query(ComplaintAssignment)
        .filter(ComplaintAssignment.complaint_id == complaint.id)
        .order_by(ComplaintAssignment.assigned_at.asc())
        .all()
    )
    assert len(assignments) == 2
    assert assignments[0].unassigned_at is not None
    assert assignments[1].unassigned_at is None
    assert assignments[1].assigned_to == off2.id

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.entity_id == complaint.id, AuditLog.action == "COMPLAINT_ASSIGNED")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert audit is not None
    meta = audit.get_metadata()
    assert meta["previous_officer_id"] == off1.id
    assert meta["new_officer_id"] == off2.id


def test_cron_sla_escalation_endpoint(client: TestClient, db_session: Session, monkeypatch):
    from app.core import config as cfg

    monkeypatch.setattr(cfg.settings, "CRON_SECRET", "test-cron-secret-123")

    # Unauthorized without secret
    bad = client.post("/api/v1/admin/cron/sla-escalation")
    assert bad.status_code == 401

    # Authorized with X-Cron-Secret
    ok = client.post(
        "/api/v1/admin/cron/sla-escalation",
        headers={"X-Cron-Secret": "test-cron-secret-123"},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "success"
