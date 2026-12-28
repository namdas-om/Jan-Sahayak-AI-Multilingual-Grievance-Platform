from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password, create_access_token
from app.models.complaint import IncidentCluster
from app.models.department import Department, ComplaintCategory
from app.models.user import User, UserRole
from app.services.complaint_service import ComplaintService


def _auth_headers(user_id: str, role: str, dept_id: str | None = None) -> dict:
    tok = create_access_token(subject=user_id, role=role, department_id=dept_id)
    return {"Authorization": f"Bearer {tok}"}


def test_gis_clustering_and_semantic_duplicate_detection(client: TestClient, db_session: Session):
    citizen1 = User(email="gis1@test.in", hashed_password=hash_password("Pass@1234"), full_name="Citizen 1")
    citizen2 = User(email="gis2@test.in", hashed_password=hash_password("Pass@1234"), full_name="Citizen 2")
    head = User(email="gishead@test.in", hashed_password=hash_password("Pass@1234"), full_name="Dept Head")
    dept = Department(name="Municipal Sanitation GIS", code="SAN1")
    cat = ComplaintCategory(name="Sanitation GIS Test", code="CAT_SAN1")
    db_session.add_all([citizen1, citizen2, head, dept, cat])
    db_session.flush()
    db_session.add(UserRole(user_id=citizen1.id, role="citizen"))
    db_session.add(UserRole(user_id=citizen2.id, role="citizen"))
    db_session.add(UserRole(user_id=head.id, role="department_head", department_id=dept.id))
    db_session.commit()

    # Citizen 1 submits complaint with coordinates
    r1 = client.post(
        "/api/v1/complaints",
        json={
            "title": "Garbage accumulation outside building",
            "description": "There is garbage lying outside my building for 4 days.",
            "category_id": cat.id,
            "assigned_department_id": dept.id,
            "latitude": 19.0760,
            "longitude": 72.8777,
        },
        headers=_auth_headers(citizen1.id, "citizen"),
    )
    assert r1.status_code == 201
    c1 = r1.json()
    assert c1["cluster_id"] is not None

    # Citizen 2 checks semantic duplicate before submitting
    dup_resp = client.post(
        "/api/v1/ai/check-duplicates",
        json={
            "title": "Uncollected waste near apartment",
            "description": "Waste has not been collected near my apartment.",
            "category_id": cat.id,
            "latitude": 19.0765,
            "longitude": 72.8780,
            "threshold": 0.35,
        },
        headers=_auth_headers(citizen2.id, "citizen"),
    )
    assert dup_resp.status_code == 200
    assert dup_resp.json()["is_potential_duplicate"] is True
    assert dup_resp.json()["matches"][0]["ticket_id"] == c1["ticket_id"]

    # Citizen 2 still submits (never auto-rejected) -> joins same GIS cluster
    r2 = client.post(
        "/api/v1/complaints",
        json={
            "title": "Garbage pile near apartment road",
            "description": "Waste has not been collected near my apartment.",
            "category_id": cat.id,
            "assigned_department_id": dept.id,
            "latitude": 19.0765,
            "longitude": 72.8780,
        },
        headers=_auth_headers(citizen2.id, "citizen"),
    )
    assert r2.status_code == 201
    c2 = r2.json()
    assert c2["cluster_id"] == c1["cluster_id"]

    cluster = db_session.query(IncidentCluster).filter(IncidentCluster.id == c1["cluster_id"]).first()
    assert cluster is not None
    assert cluster.affected_count == 2

    # Dept Head inspects clusters
    cl_list = client.get("/api/v1/complaints/clusters", headers=_auth_headers(head.id, "department_head", dept.id))
    assert cl_list.status_code == 200
    assert len(cl_list.json()) == 1
    assert cl_list.json()[0]["affected_count"] == 2


def test_image_verification_and_human_review(client: TestClient, db_session: Session):
    citizen = User(email="imgcit@test.in", hashed_password=hash_password("Pass@1234"), full_name="Img Citizen")
    staff = User(email="imgstaff@test.in", hashed_password=hash_password("Pass@1234"), full_name="Img Officer")
    dept = Department(name="PWD Roads P1", code="PWD1")
    cat = ComplaintCategory(name="Roads P1 Test", code="CAT_ROAD1")
    db_session.add_all([citizen, staff, dept, cat])
    db_session.flush()
    db_session.add(UserRole(user_id=citizen.id, role="citizen"))
    db_session.add(UserRole(user_id=staff.id, role="department_officer", department_id=dept.id))
    db_session.commit()

    comp = ComplaintService.create_complaint(
        db=db_session,
        citizen_id=citizen.id,
        title="Deep pothole on main road",
        description="Large pothole causing accidents near junction.",
        category_id=cat.id,
        assigned_department_id=dept.id,
    )

    # Reject corrupt/invalid bytes
    bad = client.post(
        f"/api/v1/complaints/{comp.id}/verify-image",
        files={"image": ("bad.png", b"not-a-real-png", "image/png")},
        headers=_auth_headers(citizen.id, "citizen"),
    )
    assert bad.status_code == 400

    # Valid PNG header bytes
    valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
    ok = client.post(
        f"/api/v1/complaints/{comp.id}/verify-image",
        files={"image": ("pothole.png", valid_png, "image/png")},
        headers=_auth_headers(citizen.id, "citizen"),
    )
    assert ok.status_code == 200
    ver_data = ok.json()
    assert ver_data["predicted_issue"] == "road_potholes"
    assert ver_data["needs_human_review"] is True

    # Staff human verification
    rev = client.patch(
        f"/api/v1/complaints/verifications/{ver_data['verification_id']}/review",
        json={"human_verified": True, "notes": "Confirmed pothole photo"},
        headers=_auth_headers(staff.id, "department_officer", dept.id),
    )
    assert rev.status_code == 200
    assert rev.json()["human_verified"] is True
    assert rev.json()["needs_human_review"] is False


def test_intelligent_officer_routing_balances_workload(client: TestClient, db_session: Session):
    citizen = User(email="rtcit@test.in", hashed_password=hash_password("Pass@1234"), full_name="Citizen")
    head = User(email="rthead@test.in", hashed_password=hash_password("Pass@1234"), full_name="Head")
    busy_off = User(email="busy@test.in", hashed_password=hash_password("Pass@1234"), full_name="Busy Officer")
    free_off = User(email="free@test.in", hashed_password=hash_password("Pass@1234"), full_name="Free Officer")
    dept = Department(name="Power Dept", code="DEP1")
    db_session.add_all([citizen, head, busy_off, free_off, dept])
    db_session.flush()
    db_session.add(UserRole(user_id=head.id, role="department_head", department_id=dept.id))
    db_session.add(UserRole(user_id=busy_off.id, role="department_officer", department_id=dept.id))
    db_session.add(UserRole(user_id=free_off.id, role="department_officer", department_id=dept.id))
    db_session.commit()

    # Give busy_off 2 active complaints
    for i in range(2):
        c = ComplaintService.create_complaint(
            db=db_session,
            citizen_id=citizen.id,
            title=f"Power outage {i}",
            description="Transformer sparking in sector 4.",
            assigned_department_id=dept.id,
        )
        ComplaintService.assign_complaint(db_session, c, head.id, dept.id, busy_off.id)

    new_comp = ComplaintService.create_complaint(
        db=db_session,
        citizen_id=citizen.id,
        title="Voltage fluctuation",
        description="Severe voltage fluctuation damaging appliances.",
        assigned_department_id=dept.id,
    )

    rec = client.get(
        f"/api/v1/complaints/{new_comp.id}/recommend-officers",
        headers=_auth_headers(head.id, "department_head", dept.id),
    )
    assert rec.status_code == 200
    recs = rec.json()["recommendations"]
    assert recs[0]["officer_id"] == free_off.id

    auto = client.post(
        f"/api/v1/complaints/{new_comp.id}/auto-assign",
        headers=_auth_headers(head.id, "department_head", dept.id),
    )
    assert auto.status_code == 200
    db_session.refresh(new_comp)
    assert new_comp.assigned_officer_id == free_off.id


def test_hinglish_mixed_language_detection(client: TestClient, db_session: Session):
    citizen = User(email="mix@test.in", hashed_password=hash_password("Pass@1234"), full_name="Mix Cit")
    db_session.add(citizen)
    db_session.commit()

    resp = client.post(
        "/api/v1/ai/analyze",
        json={
            "title": "Paani nahi aa raha",
            "description": "Hamare area me 3 din se paani nahi aa raha hai kripya check kare",
            "selected_language": "en",
        },
        headers=_auth_headers(citizen.id, "citizen"),
    )
    assert resp.status_code == 200
    assert resp.json()["detected_language"] == "hi"
