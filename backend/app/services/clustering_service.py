"""GIS-based complaint clustering service using Haversine proximity, category, time, and semantic similarity."""
import datetime
import random
from typing import Optional
from sqlalchemy.orm import Session
from app.models.complaint import Complaint, IncidentCluster
from app.services.semantic_service import SemanticService, haversine_meters


class GISClusteringService:
    @staticmethod
    def assign_or_create_cluster(
        db: Session,
        complaint: Complaint,
        radius_meters: float = 500.0,
        window_days: int = 30,
        semantic_threshold: float = 0.25,
    ) -> Optional[IncidentCluster]:
        """
        Groups geographically nearby, temporally close, semantically related complaints
        into a shared IncidentCluster without merging or deleting individual complaints.
        """
        if complaint.latitude is None or complaint.longitude is None:
            return None

        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=window_days)
        active_clusters = (
            db.query(IncidentCluster)
            .filter(
                IncidentCluster.status.in_(["active", "in_progress"]),
                IncidentCluster.updated_at >= cutoff,
            )
            .all()
        )

        comp_text = f"{complaint.title} {complaint.translated_description or complaint.original_description}"
        best_cluster: Optional[IncidentCluster] = None
        best_score = -1.0

        for cluster in active_clusters:
            if complaint.category_id and cluster.category_id and complaint.category_id != cluster.category_id:
                continue
            dist = haversine_meters(
                complaint.latitude,
                complaint.longitude,
                cluster.centroid_lat,
                cluster.centroid_lng,
            )
            if dist > radius_meters:
                continue

            sim = SemanticService.compute_similarity(
                comp_text,
                cluster.title,
                same_category=bool(complaint.category_id and cluster.category_id == complaint.category_id),
                distance_meters=dist,
            )
            if sim >= semantic_threshold and sim > best_score:
                best_score = sim
                best_cluster = cluster

        if best_cluster:
            n = max(1, best_cluster.affected_count)
            best_cluster.centroid_lat = (best_cluster.centroid_lat * n + complaint.latitude) / (n + 1)
            best_cluster.centroid_lng = (best_cluster.centroid_lng * n + complaint.longitude) / (n + 1)
            best_cluster.affected_count = n + 1
            best_cluster.updated_at = datetime.datetime.now(datetime.timezone.utc)
            complaint.cluster_id = best_cluster.id
            db.commit()
            db.refresh(best_cluster)
            return best_cluster

        year = datetime.datetime.now(datetime.timezone.utc).year
        inc_code = f"INC-{year}-{random.randint(1000, 9999)}"
        while db.query(IncidentCluster).filter(IncidentCluster.incident_code == inc_code).first():
            inc_code = f"INC-{year}-{random.randint(1000, 9999)}"

        new_cluster = IncidentCluster(
            incident_code=inc_code,
            title=complaint.title[:255],
            category_id=complaint.category_id,
            department_id=complaint.assigned_department_id,
            centroid_lat=complaint.latitude,
            centroid_lng=complaint.longitude,
            affected_count=1,
            status="active",
        )
        db.add(new_cluster)
        db.flush()
        complaint.cluster_id = new_cluster.id
        db.commit()
        db.refresh(new_cluster)
        return new_cluster
