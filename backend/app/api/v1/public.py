"""Read-only Public Transparency Dashboard API (strictly aggregated, zero PII)."""
import datetime
from collections import defaultdict
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.models.complaint import Complaint
from app.models.department import Department

router = APIRouter(prefix="/public", tags=["Public Transparency"])


@router.get("/transparency")
def get_public_transparency_metrics(db: Session = Depends(get_db)):
    """
    Aggregated, anonymized public grievance statistics.
    Never exposes citizen names, emails, phone numbers, descriptions, or officer credentials.
    """
    now = datetime.datetime.now(datetime.timezone.utc)
    all_complaints = db.query(Complaint).all()
    total = len(all_complaints)
    resolved = sum(1 for c in all_complaints if c.status in ("resolved", "closed"))
    pending = sum(
        1
        for c in all_complaints
        if c.status in ("submitted", "acknowledged", "under_review", "assigned", "awaiting_information", "in_progress", "escalated", "reopened")
    )
    overdue = 0
    for c in all_complaints:
        if c.status not in ("resolved", "closed", "rejected") and c.due_at:
            due = c.due_at if c.due_at.tzinfo else c.due_at.replace(tzinfo=datetime.timezone.utc)
            if due <= now:
                overdue += 1

    resolution_rate = round((resolved / total * 100), 1) if total > 0 else 0.0

    # Department distribution
    depts = {d.id: d for d in db.query(Department).all()}
    dept_agg = defaultdict(lambda: {"total": 0, "resolved": 0, "pending": 0})
    for c in all_complaints:
        key = c.assigned_department_id or "unassigned"
        dept_agg[key]["total"] += 1
        if c.status in ("resolved", "closed"):
            dept_agg[key]["resolved"] += 1
        elif c.status != "rejected":
            dept_agg[key]["pending"] += 1

    department_distribution = []
    for dept_id, counts in dept_agg.items():
        d_obj = depts.get(dept_id)
        department_distribution.append(
            {
                "department_name": d_obj.name if d_obj else "Pending Routing",
                "code": d_obj.code if d_obj else "N/A",
                **counts,
            }
        )
    department_distribution.sort(key=lambda x: -x["total"])

    # Monthly trends
    month_agg = defaultdict(lambda: {"total": 0, "resolved": 0})
    for c in all_complaints:
        if c.submitted_at:
            m_key = c.submitted_at.strftime("%Y-%m")
            month_agg[m_key]["total"] += 1
            if c.status in ("resolved", "closed"):
                month_agg[m_key]["resolved"] += 1

    monthly_trends = [{"month": m, **vals} for m, vals in sorted(month_agg.items())]

    # Geographic distribution (state / district counts only)
    geo_agg = defaultdict(int)
    for c in all_complaints:
        if c.state or c.district:
            geo_agg[(c.state or "Unspecified", c.district or "Unspecified")] += 1

    geographic_distribution = [
        {"state": st, "district": dist, "count": cnt}
        for (st, dist), cnt in sorted(geo_agg.items(), key=lambda item: -item[1])[:25]
    ]

    return {
        "total_complaints": total,
        "resolved_complaints": resolved,
        "pending_complaints": pending,
        "overdue_complaints": overdue,
        "resolution_rate_percent": resolution_rate,
        "department_distribution": department_distribution,
        "monthly_trends": monthly_trends,
        "geographic_distribution": geographic_distribution,
    }
