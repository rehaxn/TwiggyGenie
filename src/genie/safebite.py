"""Optional SafeBite demo module. Disabled by default and isolated from normal ranking."""

import csv
from datetime import date
import os
from pathlib import Path

from fastapi import APIRouter, Query

LABEL = "DEMO DATA"
NO_RECORD = "DEMO DATA · no demo record found (missing records provide no assurance of safety)"
PENALTY_MAX = 0.25
DECAY_DAYS = 365

router = APIRouter(prefix="/api/safebite", tags=["safebite-demo"])


def is_enabled() -> bool:
    return os.getenv("GENIE_SAFEBITE", "").strip().lower() in {"1", "true", "yes"}


def load_records(csv_path: str | Path = "data/safebite_demo.csv") -> list[dict]:
    """Load synthetic SafeBite demo fixtures. Reject non-synthetic rows."""
    path = Path(csv_path)
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if str(row.get("is_synthetic", "")).strip().lower() != "true":
                raise ValueError("SafeBite demo accepts synthetic fixtures only.")
            if (row.get("source_url") or "").strip():
                raise ValueError("SafeBite demo requires blank source_url.")
            rows.append(row)
    return rows


def evaluate_restaurant(
    restaurant_id: str,
    records: list[dict],
    today: date | None = None,
) -> dict:
    """Compute synthetic suspension/penalty status for one restaurant."""
    current = today or date.today()
    matches = [r for r in records if r["restaurant_id"] == restaurant_id]
    if not matches:
        return {
            "label": LABEL,
            "restaurant_id": restaurant_id,
            "excluded": False,
            "penalty": 0.0,
            "status": "no_record",
            "message": NO_RECORD,
            "is_synthetic": True,
        }
    penalty = 0.0
    for row in matches:
        action = row["action"].strip().lower()
        status = row["status"].strip().lower()
        if action == "suspension" and status == "active":
            return {
                "label": LABEL,
                "restaurant_id": restaurant_id,
                "excluded": True,
                "penalty": PENALTY_MAX,
                "status": "active_suspension",
                "message": f"{LABEL} · excluded due to active synthetic suspension",
                "is_synthetic": True,
            }
        if action == "violation" and status == "resolved" and row.get("resolved_date"):
            resolved = date.fromisoformat(row["resolved_date"])
            elapsed = max(0, (current - resolved).days)
            decayed = PENALTY_MAX * max(0.0, 1.0 - elapsed / DECAY_DAYS)
            penalty = max(penalty, round(decayed, 4))
    return {
        "label": LABEL,
        "restaurant_id": restaurant_id,
        "excluded": False,
        "penalty": penalty,
        "status": "reinstated" if penalty == 0.0 else "resolved_violation",
        "message": (
            f"{LABEL} · reinstated (penalty decayed to 0)"
            if penalty == 0.0
            else f"{LABEL} · resolved synthetic violation (penalty {penalty})"
        ),
        "is_synthetic": True,
    }


def apply_demo_filter(
    ranked_rows: list[dict],
    records: list[dict],
    today: date | None = None,
) -> list[dict]:
    """Filter and adjust scores for demo mode only. Never called in normal ranking."""
    result = []
    for row in ranked_rows:
        rid = row["restaurant"]["id"]
        info = evaluate_restaurant(rid, records, today=today)
        if info["excluded"]:
            continue
        result.append({**row, "safebite_demo": info})
    return result


@router.get("/demo")
def demo_status(restaurant_id: str | None = Query(None, min_length=1, max_length=64)):
    """Return synthetic SafeBite demo status when GENIE_SAFEBITE=1."""
    if not is_enabled():
        return {
            "enabled": False,
            "label": LABEL,
            "message": "SafeBite demo mode is disabled. Set GENIE_SAFEBITE=1 to enable.",
        }
    records = load_records()
    if restaurant_id:
        return {"enabled": True, **evaluate_restaurant(restaurant_id, records)}
    return {
        "enabled": True,
        "label": LABEL,
        "notice": "Fictional synthetic fixtures only. Not linked to real enforcement reports.",
        "records": records,
    }
