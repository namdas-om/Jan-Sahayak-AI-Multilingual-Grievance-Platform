"""Multilingual semantic similarity and duplicate detection service."""
import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from app.models.complaint import Complaint


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in meters."""
    r = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


# Lightweight cross-lingual civic concept synonyms for multilingual matching
_CIVIC_CONCEPT_SYNONYMS: Dict[str, List[str]] = {
    "garbage": ["waste", "trash", "rubbish", "litter", "kachra", "कचरा", "कूड़ा", "கचरा", "குப்பை", "చెత్త"],
    "water": ["pipe", "leakage", "leak", "paani", "pani", "जल", "पानी", "तलाब", "தண்ணீர்", "నీరు", "पाणी"],
    "road": ["pothole", "asphalt", "street", "sadak", "सड़क", "गड्ढा", "रस्ता", "खड्डा", "சாலை", "రోడ్డు"],
    "electricity": ["power", "outage", "blackout", "transformer", "bijli", "बिजली", "लाइट", "மின்சாரம்", "కరెంట్"],
    "drainage": ["sewer", "gutter", "drain", "nala", "नाला", "गटर", "சாக்கடை", "డ్రైనేజీ"],
}

_SYNONYM_TO_CANONICAL: Dict[str, str] = {}
for canonical, variants in _CIVIC_CONCEPT_SYNONYMS.items():
    _SYNONYM_TO_CANONICAL[canonical] = canonical
    for v in variants:
        _SYNONYM_TO_CANONICAL[v.lower()] = canonical


def _extract_features(text: str) -> Counter:
    normalized = re.sub(r"\s+", " ", (text or "").lower().strip())
    words = re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
    features: Counter = Counter()
    for w in words:
        canon = _SYNONYM_TO_CANONICAL.get(w, w)
        features[f"w:{canon}"] += 2.0
        # Character 3-grams handle Indic scripts and morphological variants
        if len(w) >= 3:
            for i in range(len(w) - 2):
                features[f"c:{w[i:i+3]}"] += 0.5
    return features


def cosine_similarity(a: Counter, b: Counter) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    dot = sum(a[k] * b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class SemanticService:
    @staticmethod
    def compute_similarity(
        text_a: str,
        text_b: str,
        same_category: bool = False,
        distance_meters: Optional[float] = None,
    ) -> float:
        base = cosine_similarity(_extract_features(text_a), _extract_features(text_b))
        score = base
        if same_category:
            score = min(1.0, score + 0.12)
        if distance_meters is not None:
            if distance_meters <= 250.0:
                score = min(1.0, score + 0.15)
            elif distance_meters <= 1000.0:
                score = min(1.0, score + 0.08)
        return round(score, 4)

    @staticmethod
    def find_similar_complaints(
        db: Session,
        title: str,
        description: str,
        category_id: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        threshold: float = 0.42,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        query_text = f"{title} {description}".strip()
        if not query_text:
            return []

        candidates = (
            db.query(Complaint)
            .filter(Complaint.status.notin_(["closed", "rejected"]))
            .order_by(Complaint.submitted_at.desc())
            .limit(200)
            .all()
        )

        matches: List[Dict[str, Any]] = []
        for comp in candidates:
            comp_text = f"{comp.title} {comp.translated_description or ''} {comp.original_description}".strip()
            dist: Optional[float] = None
            if (
                latitude is not None
                and longitude is not None
                and comp.latitude is not None
                and comp.longitude is not None
            ):
                dist = round(haversine_meters(latitude, longitude, comp.latitude, comp.longitude), 1)

            score = SemanticService.compute_similarity(
                query_text,
                comp_text,
                same_category=bool(category_id and comp.category_id == category_id),
                distance_meters=dist,
            )
            if score >= threshold:
                matches.append(
                    {
                        "complaint_id": comp.id,
                        "ticket_id": comp.ticket_id,
                        "title": comp.title,
                        "status": comp.status,
                        "similarity_score": score,
                        "distance_meters": dist,
                        "locality": comp.locality,
                        "district": comp.district,
                    }
                )

        matches.sort(key=lambda m: m["similarity_score"], reverse=True)
        return matches[:limit]
