"""Intelligent officer recommendation and workload-balanced assignment service."""
from typing import Any, Dict, List
from sqlalchemy.orm import Session
from app.models.complaint import Complaint
from app.models.user import User, UserRole

_ACTIVE_STATUSES = ["submitted", "acknowledged", "under_review", "assigned", "awaiting_information", "in_progress", "escalated", "reopened"]


class OfficerRoutingService:
    @staticmethod
    def recommend_officers(db: Session, complaint: Complaint) -> List[Dict[str, Any]]:
        if not complaint.assigned_department_id:
            return []

        officers = (
            db.query(User)
            .join(UserRole, User.id == UserRole.user_id)
            .filter(
                UserRole.role == "department_officer",
                UserRole.department_id == complaint.assigned_department_id,
                User.account_status == "active",
            )
            .all()
        )

        ranked: List[Dict[str, Any]] = []
        for officer in officers:
            active_cases = (
                db.query(Complaint)
                .filter(
                    Complaint.assigned_officer_id == officer.id,
                    Complaint.status.in_(_ACTIVE_STATUSES),
                )
                .all()
            )
            workload = len(active_cases)
            critical_count = sum(1 for c in active_cases if c.priority in ("critical", "high"))

            # Score starts at 100, deducts for current workload and high-priority load
            score = max(5.0, 100.0 - (workload * 12.0) - (critical_count * 8.0))
            if complaint.assigned_officer_id == officer.id:
                score = max(1.0, score - 5.0)  # Slight preference for fresh officer on reassignment

            ranked.append(
                {
                    "officer_id": officer.id,
                    "full_name": officer.full_name,
                    "email": officer.email,
                    "active_workload": workload,
                    "high_priority_cases": critical_count,
                    "suitability_score": round(score, 1),
                    "reason": f"{workload} active case(s) ({critical_count} high/critical priority)",
                }
            )

        ranked.sort(key=lambda r: (-r["suitability_score"], r["active_workload"]))
        return ranked
