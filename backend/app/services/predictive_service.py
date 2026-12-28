"""Predictive infrastructure maintenance analytics using historical grievance patterns."""
import datetime
from collections import defaultdict
from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.models.complaint import Complaint
from app.models.department import Department, ComplaintCategory


class PredictiveMaintenanceService:
    @staticmethod
    def generate_insights(db: Session, lookback_days: int = 90, min_samples: int = 3) -> Dict[str, Any]:
        """
        Analyzes real historical complaints to surface recurring locality/category hotspots
        and upward complaint trends. Explicitly flags insufficient data instead of fabricating predictions.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        cutoff = now - datetime.timedelta(days=lookback_days)
        recent_cutoff = now - datetime.timedelta(days=30)

        complaints = (
            db.query(Complaint)
            .filter(Complaint.submitted_at >= cutoff)
            .order_by(Complaint.submitted_at.desc())
            .all()
        )

        if len(complaints) < min_samples:
            return {
                "data_sufficiency": "insufficient_data",
                "total_analyzed": len(complaints),
                "lookback_days": lookback_days,
                "message": f"At least {min_samples} historical complaints are required for trend analysis (found {len(complaints)}).",
                "hotspots": [],
                "department_alerts": [],
            }

        cats = {c.id: c.name for c in db.query(ComplaintCategory).all()}
        depts = {d.id: d.name for d in db.query(Department).all()}

        # Group by (locality/district, category_id)
        groups = defaultdict(list)
        dept_groups = defaultdict(list)
        for comp in complaints:
            area = comp.locality or comp.district or comp.state or "Unspecified Area"
            cat_name = cats.get(comp.category_id, "General Civic Issue")
            groups[(area, cat_name)].append(comp)
            if comp.assigned_department_id:
                dept_groups[depts.get(comp.assigned_department_id, "Unknown Department")].append(comp)

        hotspots: List[Dict[str, Any]] = []
        for (area, cat_name), items in groups.items():
            if len(items) < min_samples:
                continue
            recent_30 = 0
            prior = 0
            unresolved = 0
            for item in items:
                sub = item.submitted_at if item.submitted_at.tzinfo else item.submitted_at.replace(tzinfo=datetime.timezone.utc)
                if sub >= recent_cutoff:
                    recent_30 += 1
                else:
                    prior += 1
                if item.status not in ("resolved", "closed", "rejected"):
                    unresolved += 1

            trend = "increasing" if recent_30 > prior else "recurring"
            confidence = round(min(0.92, 0.45 + len(items) * 0.06), 2)
            hotspots.append(
                {
                    "area": area,
                    "category": cat_name,
                    "historical_count": len(items),
                    "recent_30_days": recent_30,
                    "unresolved_count": unresolved,
                    "trend": trend,
                    "confidence": confidence,
                    "recommendation": f"Schedule preventive inspection for {cat_name.lower()} in {area} ({len(items)} historical reports).",
                }
            )

        hotspots.sort(key=lambda h: (-h["historical_count"], -h["recent_30_days"]))

        department_alerts: List[Dict[str, Any]] = []
        for dept_name, items in dept_groups.items():
            if len(items) >= min_samples:
                open_cnt = sum(1 for i in items if i.status not in ("resolved", "closed", "rejected"))
                department_alerts.append(
                    {
                        "department": dept_name,
                        "total_recent": len(items),
                        "open_backlog": open_cnt,
                        "backlog_ratio": round(open_cnt / len(items), 2),
                    }
                )
        department_alerts.sort(key=lambda d: -d["total_recent"])

        return {
            "data_sufficiency": "sufficient" if hotspots else "limited",
            "total_analyzed": len(complaints),
            "lookback_days": lookback_days,
            "message": "Historical pattern analysis based on verified database records (advisory, not guaranteed future events).",
            "hotspots": hotspots[:15],
            "department_alerts": department_alerts[:10],
        }
