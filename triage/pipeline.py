"""The main flow for one email:

    classify -> look up customer -> route -> create lead -> acknowledge -> alert

In the real build each step is a Microsoft Graph or job-system API call (see
docs/solution.md). Here the mailbox, the job system and outgoing email are
faked so the whole thing can be run and checked on a laptop.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from .classifier import Decision, RuleClassifier, get_classifier
from .config import (ACK_SLA_MINUTES, CONFIDENCE_REVIEW_THRESHOLD, ESTIMATOR_FIRST_CONTACT_HOURS,
                     QUOTE_INFO_FIELDS, SMALL_WORKS_THRESHOLD_GBP, TEAM)

LEAD_REF = re.compile(r"\bL-\d{4}\b")
ESTIMATORS = ("dana", "marek", "jo")


# ----------------------------------------------------------------------------
# Job management system (mocked - the real one can read customers/sites and
# create leads, which is all we need)
# ----------------------------------------------------------------------------
class MockJobSystem:
    def __init__(self, customers_path: Path):
        self.customers = json.loads(customers_path.read_text())
        self.leads: dict[str, dict] = {}

    def find_customer(self, email: Optional[str], phone: Optional[str], company: Optional[str]):
        domain = email.split("@")[-1].lower() if email else None
        digits = re.sub(r"\D", "", phone or "")
        for c in self.customers:
            if domain and domain == c.get("email_domain"):
                return c
            if digits and re.sub(r"\D", "", c.get("phone", "")) == digits:
                return c
            if company and company.lower() in c["name"].lower():
                return c
        return None

    def create_lead(self, **fields) -> str:
        lead_id = f"L-{2601 + len(self.leads)}"
        self.leads[lead_id] = {"lead_id": lead_id, "status": "new", "updates": [], **fields}
        return lead_id

    def add_update(self, lead_id: str, note: str, when: str) -> bool:
        if lead_id not in self.leads:
            return False
        self.leads[lead_id]["updates"].append({"at": when, "note": note})
        return True


# ----------------------------------------------------------------------------
# Routing - Callum's rules, in the order he'd apply them
# ----------------------------------------------------------------------------
def route(decision: Decision, existing_customer: Optional[dict] = None) -> tuple[str, str]:
    """Return (owner_key, reason in plain English)."""
    if decision.confidence < CONFIDENCE_REVIEW_THRESHOLD:
        return "review", f"Not confident enough ({decision.confidence:.0%}), so a person checks it"

    simple = {
        "service_request": ("service_desk", "Existing customer asking about a service or repair"),
        "tender_alert": ("callum_digest", "Tender alert, goes into Callum's Friday digest"),
        "supplier_marketing": ("archive", "Supplier marketing, filed away"),
        "job_applicant": ("office", "Job applicant, passed to the office team"),
        "other": ("review", "Not sure what this is, so a person checks it"),
    }
    if decision.category in simple:
        return simple[decision.category]

    value = decision.estimated_value_gbp or 0
    if 0 < value < SMALL_WORKS_THRESHOLD_GBP:
        return "jo", f"Looks like a small job (about £{value:,}), so it goes to small works"
    if decision.work_type == "air_conditioning":
        return "dana", "Air conditioning work"
    if decision.work_type in ("ventilation", "heating", "design_and_build", "mixed"):
        label = {"design_and_build": "Design and build", "mixed": "Mixed HVAC work"}.get(
            decision.work_type, decision.work_type.capitalize())
        return "marek", f"{label} work"
    return "review", "New enquiry, but the type of work isn't clear"


# ----------------------------------------------------------------------------
# Customer acknowledgement
# ----------------------------------------------------------------------------
def missing_info(decision: Decision) -> list[str]:
    ex = decision.extracted
    missing = []
    for key, question in QUOTE_INFO_FIELDS.items():
        value = getattr(ex, key, None)
        if not value or (isinstance(value, str) and "(partial)" in value):
            missing.append(question)
    return missing


def acknowledgement(decision: Decision, owner_key: str, lead_id: str) -> dict:
    ex = decision.extracted
    owner = TEAM[owner_key]["name"]
    owner_first = owner.split()[0]
    first_name = (ex.contact_name or "").split()[0] if ex.contact_name else "there"
    asks = missing_info(decision)

    lines = [
        f"Hi {first_name},",
        "",
        "Thanks for getting in touch with Tarnwick Climate Services. We've got your enquiry and "
        f"{owner} will be looking after it. {owner_first} will call or email you within one working day.",
    ]
    if asks:
        lines += ["", "So we can give you an accurate price, it would help if you could reply with:"]
        lines += [f"  - {a}" for a in asks]
        lines += ["", "If you don't have all of that to hand, don't worry. We can pick it up when we speak."]
    lines += ["", f"Your reference is {lead_id}.", "",
              "Best wishes,", "The sales team", "Tarnwick Climate Services", "0113 000 0000"]
    return {"to": ex.email, "subject": f"We've received your enquiry ({lead_id})",
            "body": "\n".join(lines), "missing": asks}


# ----------------------------------------------------------------------------
# Running one email through
# ----------------------------------------------------------------------------
@dataclass
class Result:
    email_id: str
    received: str
    sender: str
    subject: str
    category: str
    confidence: float
    owner: str
    reason: str
    lead_id: Optional[str] = None
    existing_customer: Optional[str] = None
    ack_to: Optional[str] = None
    ack_minutes: Optional[int] = None
    actions: list[str] = field(default_factory=list)
    decision: Optional[dict] = None
    ack: Optional[dict] = None


def _handle_reply_to_lead(email: dict, jms: MockJobSystem) -> Optional[Result]:
    """A customer replying to our acknowledgement (e.g. sending photos) belongs
    on the existing lead, not treated as a brand-new enquiry."""
    m = LEAD_REF.search(email["subject"])
    if not m or not jms.add_update(m.group(0), f"Customer replied: {email['body'][:120]}", email["received"]):
        return None
    lead = jms.leads[m.group(0)]
    owner_key = next(k for k, v in TEAM.items() if v["name"] == lead["owner"])
    attach = " (with attachments)" if email.get("attachments") else ""
    return Result(email_id=email["id"], received=email["received"], sender=email["from_email"],
                  subject=email["subject"], category="lead_update", confidence=1.0, owner=owner_key,
                  reason=f"Reply about existing lead {lead['lead_id']}", lead_id=lead["lead_id"],
                  actions=[f"Added to lead {lead['lead_id']} in the job system{attach}",
                           f"{lead['owner']} told the customer has replied"])


def process(email: dict, classifier, jms: MockJobSystem, processing_minutes: int = 2) -> Result:
    reply = _handle_reply_to_lead(email, jms)
    if reply:
        return reply

    try:
        decision = classifier.classify(email)
    except Exception as exc:
        # AI down or returned rubbish: use the rules, but make sure a person looks at it
        decision = RuleClassifier().classify(email)
        decision.confidence = min(decision.confidence, 0.5)
        decision.reasoning += f" | AI call failed ({type(exc).__name__}), used rules instead"

    ex = decision.extracted
    customer = jms.find_customer(ex.email or email["from_email"], ex.phone, ex.company)
    owner_key, reason = route(decision, customer)

    res = Result(email_id=email["id"], received=email["received"], sender=email["from_email"],
                 subject=email["subject"], category=decision.category,
                 confidence=round(decision.confidence, 2), owner=owner_key, reason=reason,
                 decision=decision.model_dump(),
                 existing_customer=f"{customer['customer_id']} {customer['name']}" if customer else None)
    received = datetime.fromisoformat(email["received"])

    if owner_key in ESTIMATORS:
        owner = TEAM[owner_key]["name"]
        res.lead_id = jms.create_lead(
            created_at=email["received"], customer_id=customer["customer_id"] if customer else None,
            contact=ex.contact_name, company=ex.company, email=ex.email, phone=ex.phone,
            site=ex.site_address, work_type=decision.work_type, est_value=decision.estimated_value_gbp,
            owner=owner, urgency=decision.urgency, summary=decision.summary, source_email=email["id"])
        res.actions.append(f"Lead {res.lead_id} created in the job system" + (
            f", linked to existing customer {customer['customer_id']}" if customer else " (new customer)"))

        if ex.email:
            res.ack = acknowledgement(decision, owner_key, res.lead_id)
            res.ack_to, res.ack_minutes = ex.email, processing_minutes
            n = len(res.ack["missing"])
            res.actions.append(f"Acknowledgement sent to {ex.email} after {processing_minutes} min"
                               + (f", asking for {n} missing detail{'s' if n != 1 else ''}" if n else ""))
        else:
            res.actions.append(f"No email address, so {owner.split()[0]} gets a Teams alert to "
                               f"phone {ex.phone or 'the caller'} back within the hour")

        res.actions.append(f"Teams message and email to {owner} with a short summary and a link to the lead")
        due = received + timedelta(hours=ESTIMATOR_FIRST_CONTACT_HOURS)
        res.actions.append(f"First contact due by {due:%a %d %b %H:%M}. Callum is told if it's missed")
        if decision.urgency == "high":
            res.actions.append("Marked high priority because of its likely size, so Callum is copied in")
    elif owner_key == "service_desk":
        res.actions.append("Forwarded to the service desk" + (
            f" with the customer record for {customer['name']} attached" if customer else ""))
    elif owner_key == "callum_digest":
        res.actions.append("Saved for Callum's Friday tender digest")
    elif owner_key == "archive":
        res.actions.append("Moved to the Suppliers folder. Nobody is notified")
    elif owner_key == "office":
        res.actions.append("Forwarded to the office team")
    else:
        res.actions.append(f"Moved to 'Needs a human' and the office team is alerted. "
                           f"It still needs a reply within {ACK_SLA_MINUTES} minutes")
    return res


def run(inbox_path: Path, customers_path: Path, classifier=None):
    classifier = classifier or get_classifier()
    jms = MockJobSystem(customers_path)
    emails = sorted(json.loads(inbox_path.read_text()), key=lambda e: e["received"])
    return [process(e, classifier, jms) for e in emails], jms
