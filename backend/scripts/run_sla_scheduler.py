"""Standalone background worker for periodic SLA escalation sweeps."""
import argparse
import logging
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import SessionLocal
from app.services.escalation_service import EscalationService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("sla_scheduler")


def run_once() -> int:
    db = SessionLocal()
    try:
        escalated = EscalationService.run_escalation_check(db)
        logger.info("SLA sweep finished: %d complaint(s) escalated.", len(escalated))
        return len(escalated)
    except Exception as exc:
        logger.exception("SLA sweep error: %s", exc)
        return -1
    finally:
        db.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="JanSahayak AI SLA Escalation Worker")
    parser.add_argument("--once", action="store_true", help="Run a single sweep and exit")
    parser.add_argument("--interval", type=int, default=300, help="Polling interval in seconds")
    args = parser.parse_args()

    if args.once:
        run_once()
        return

    logger.info("Starting SLA escalation worker (interval=%ds)...", args.interval)
    while True:
        run_once()
        time.sleep(max(10, args.interval))


if __name__ == "__main__":
    main()
