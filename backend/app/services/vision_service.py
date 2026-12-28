"""AI-powered complaint image validation & civic issue verification service."""
import base64
import json
import logging
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, Optional
import httpx
from fastapi import HTTPException, status
from app.core.config import settings

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}

_CATEGORY_TO_ISSUE = {
    "water": "water_leakage",
    "power": "damaged_infrastructure",
    "electricity": "damaged_infrastructure",
    "roads": "road_potholes",
    "sanitation": "garbage_accumulation",
    "municipal": "damaged_infrastructure",
    "drainage": "drainage_problems",
}


def _get_upload_dir() -> Path:
    base = Path("/tmp/jansahayak_uploads") if os.getenv("VERCEL") else Path("uploads/complaints")
    base.mkdir(parents=True, exist_ok=True)
    return base


def _is_valid_image_bytes(content_type: str, data: bytes) -> bool:
    if len(data) < 12:
        return False
    if content_type == "image/jpeg":
        return data[:2] == b"\xff\xd8"
    if content_type == "image/png":
        return data[:8] == b"\x89PNG\r\n\x1a\n"
    if content_type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


class VisionService:
    @staticmethod
    def validate_and_store_image(
        filename: str,
        content_type: str,
        data: bytes,
    ) -> tuple[str, int]:
        if content_type not in ALLOWED_IMAGE_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Unsupported image format '{content_type}'. Allowed: JPEG, PNG, WEBP.",
            )
        max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
        if len(data) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Image exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
            )
        if not _is_valid_image_bytes(content_type, data):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is corrupted or does not match its declared image format.",
            )

        ext = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}[content_type]
        safe_name = f"{uuid.uuid4()}{ext}"
        target_path = _get_upload_dir() / safe_name
        target_path.write_bytes(data)
        return str(target_path), len(data)

    @staticmethod
    async def analyze_image(
        image_bytes: bytes,
        content_type: str,
        complaint_category_name: Optional[str] = None,
        complaint_title: str = "",
    ) -> Dict[str, Any]:
        """
        Analyzes an uploaded civic photo via Gemini Vision if configured;
        otherwise returns an honest local verification result marked for human review.
        Never rejects complaints automatically.
        """
        if settings.GEMINI_API_KEY and settings.VISION_PROVIDER in ("auto", "gemini"):
            try:
                b64 = base64.b64encode(image_bytes).decode("ascii")
                prompt = (
                    "Classify this civic grievance photo into exactly one of: "
                    "road_potholes, garbage_accumulation, water_leakage, damaged_infrastructure, "
                    "drainage_problems, other_civic_issue, irrelevant. "
                    f"Complaint title: '{complaint_title}', Category: '{complaint_category_name or 'unknown'}'. "
                    "Return strict JSON: {\"predicted_issue\": str, \"confidence\": float (0..1), "
                    "\"is_relevant\": bool, \"notes\": str}."
                )
                url = (
                    "https://generativelanguage.googleapis.com/v1beta/models/"
                    f"gemini-2.0-flash:generateContent?key={settings.GEMINI_API_KEY}"
                )
                async with httpx.AsyncClient(timeout=settings.AI_REQUEST_TIMEOUT_SECONDS) as client:
                    resp = await client.post(
                        url,
                        json={
                            "contents": [
                                {
                                    "parts": [
                                        {"text": prompt},
                                        {"inline_data": {"mime_type": content_type, "data": b64}},
                                    ]
                                }
                            ]
                        },
                    )
                    if resp.status_code == 200:
                        raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                        cleaned = raw_text.strip().strip("`").replace("json\n", "", 1)
                        parsed = json.loads(cleaned)
                        conf = float(parsed.get("confidence", 0.6))
                        return {
                            "predicted_issue": parsed.get("predicted_issue", "other_civic_issue"),
                            "confidence": round(max(0.0, min(1.0, conf)), 3),
                            "is_relevant": bool(parsed.get("is_relevant", True)),
                            "needs_human_review": conf < settings.AI_CONFIDENCE_THRESHOLD_MEDIUM or not parsed.get("is_relevant", True),
                            "provider": "gemini_vision",
                            "notes": parsed.get("notes", "Analyzed by Gemini Vision."),
                        }
            except Exception as exc:
                logger.warning("Gemini Vision call failed, using local fallback: %s", exc)

        # Honest local fallback (no external vision model configured)
        cat_lower = (complaint_category_name or "").lower()
        expected_issue = "other_civic_issue"
        for key, issue_label in _CATEGORY_TO_ISSUE.items():
            if key in cat_lower:
                expected_issue = issue_label
                break

        return {
            "predicted_issue": expected_issue,
            "confidence": 0.5,
            "is_relevant": True,
            "needs_human_review": True,
            "provider": "local_heuristic",
            "notes": "Image format validated and stored safely. External vision API not configured; queued for officer visual verification.",
        }
