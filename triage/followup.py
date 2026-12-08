"""Acknowledging the customer is only half the job. The £40k job was lost
because nobody followed up, so this runs every 30 minutes (a scheduled
Power Automate flow in production) and chases leads nobody has contacted.

    over 4 hours, no contact  -> reminder to the estimator
    over 24 hours, no contact -> Callum is told
"""
from __future__ import annotations

from datetime import datetime

from .config import ESTIMATOR_FIRST_CONTACT_HOURS

REMINDER_AFTER_HOURS = 4


def check_leads(leads: dict, contacted: dict, now: datetime) -> list[dict]:
    """`contacted` maps lead_id -> time the estimator first contacted the customer."""
    out = []
    for lead_id, lead in leads.items():
        created = datetime.fromisoformat(lead["created_at"])
        first = contacted.get(lead_id)
        if first:
            hours = (datetime.fromisoformat(first) - created).total_seconds() / 3600
            out.append({"lead_id": lead_id, "owner": lead["owner"], "status": "contacted",
                        "detail": f"Contacted after {hours:.1f} hours", "hours": round(hours, 1)})
            continue
        age = (now - created).total_seconds() / 3600
        if age >= ESTIMATOR_FIRST_CONTACT_HOURS:
            status, detail = "escalated", f"No contact after {age:.1f} hours, so Callum has been told"
        elif age >= REMINDER_AFTER_HOURS:
            status, detail = "reminder", f"No contact after {age:.1f} hours, so {lead['owner'].split()[0]} got a reminder"
        else:
            status, detail = "waiting", f"{age:.1f} hours old, still within time"
        out.append({"lead_id": lead_id, "owner": lead["owner"], "status": status,
                    "detail": detail, "hours": round(age, 1)})
    return out


def daily_summary(results: list, followups: list[dict]) -> dict:
    enquiries = [r for r in results if r.lead_id and r.category != "lead_update"]
    acked = [r.ack_minutes for r in enquiries if r.ack_minutes is not None]
    return {
        "emails_in": len(results),
        "genuine_enquiries": len(enquiries),
        "kept_away_from_estimators": sum(1 for r in results if r.owner not in ("dana", "marek", "jo")),
        "acknowledged_by_email": len(acked),
        "phone_callbacks": len(enquiries) - len(acked),
        "slowest_ack_minutes": max(acked) if acked else None,
        "pipeline_value_gbp": sum((r.decision or {}).get("estimated_value_gbp") or 0 for r in enquiries),
        "needs_a_human": sum(1 for r in results if r.owner == "review"),
        "escalated_to_callum": sum(1 for f in followups if f["status"] == "escalated"),
    }
