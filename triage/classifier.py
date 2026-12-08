"""Reads one email and returns a structured decision.

Two interchangeable classifiers share one output schema:
  * LLMClassifier   - production: sends the prompt below to an LLM and
                      validates the JSON it returns.
  * RuleClassifier  - offline demo / fallback: keyword rules that mimic
                      the LLM's output so the pipeline runs with no API key.
If the LLM call fails, the pipeline falls back to the rules and flags the
item for human review, so nothing is ever dropped.
"""
from __future__ import annotations

import json
import os
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .config import CATEGORIES

Category = Literal[tuple(CATEGORIES)]  # type: ignore[valid-type]
WorkType = Literal["air_conditioning", "ventilation", "heating", "design_and_build", "mixed", "unknown"]


class Extracted(BaseModel):
    contact_name: Optional[str] = None
    company: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    site_address: Optional[str] = None
    premises_type: Optional[str] = None
    current_installation: Optional[str] = None
    photos: bool = False
    timescale: Optional[str] = None
    site_visit: Optional[str] = None


class Decision(BaseModel):
    category: Category
    work_type: WorkType = "unknown"
    estimated_value_gbp: Optional[int] = Field(None, description="Rough guess, used only for routing")
    urgency: Literal["low", "normal", "high"] = "normal"
    summary: str
    extracted: Extracted = Extracted()
    confidence: float = Field(ge=0, le=1)
    reasoning: str = ""
    source: str = "llm"


SYSTEM_PROMPT = """You triage the shared sales mailbox for Tarnwick Climate Services,
a commercial HVAC installer in Leeds covering Yorkshire.

Classify the email into exactly one category:
- new_enquiry: a potential customer asking about new work, a quote or a site visit
- service_request: an existing customer chasing a service visit, or a breakdown/repair
- tender_alert: automated tender portal alerts
- supplier_marketing: suppliers selling to Tarnwick
- job_applicant: CVs, job or apprenticeship applications
- other: anything else, or if you are unsure

For new enquiries also give work_type (air_conditioning, ventilation, heating,
design_and_build, mixed, unknown), a rough estimated_value_gbp (small single-unit
jobs are typically £1,500-£5,000; multi-room/multi-unit installs £8k-£40k;
building-wide design and build £100k+), urgency, and extract any of these
details that are actually stated: contact_name, company, email, phone,
site_address, premises_type, current_installation, photos (true if attached),
timescale, site_visit. Never invent details - use null if not stated.

Phone messages typed up by reception and website form emails contain the real
customer's details in the body: extract those, not the reception/noreply sender.

Return ONLY JSON matching this schema:
{schema}
"""


class LLMClassifier:
    """Uses Anthropic if ANTHROPIC_API_KEY is set, else OpenAI if OPENAI_API_KEY is set."""

    def __init__(self) -> None:
        self.provider = "anthropic" if os.getenv("ANTHROPIC_API_KEY") else (
            "openai" if os.getenv("OPENAI_API_KEY") else None)
        if not self.provider:
            raise RuntimeError("No LLM API key set")

    def classify(self, email: dict) -> Decision:
        system = SYSTEM_PROMPT.format(schema=json.dumps(Decision.model_json_schema()))
        user = f"From: {email['from_name']} <{email['from_email']}>\nSubject: {email['subject']}\n\n{email['body']}"
        if self.provider == "anthropic":
            import anthropic
            msg = anthropic.Anthropic().messages.create(
                model=os.getenv("TRIAGE_MODEL", "claude-sonnet-4-5"), max_tokens=800,
                system=system, messages=[{"role": "user", "content": user}])
            text = msg.content[0].text
        else:
            from openai import OpenAI
            resp = OpenAI().chat.completions.create(
                model=os.getenv("TRIAGE_MODEL", "gpt-4o-mini"),
                response_format={"type": "json_object"},
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}])
            text = resp.choices[0].message.content
        text = text[text.find("{"): text.rfind("}") + 1]
        return Decision.model_validate_json(text)


# --------------------------------------------------------------------------
# Rule-based stand-in (used for the demo run, and as a fallback)
# --------------------------------------------------------------------------
_PHONE = re.compile(r"(0\d{3,4}\s?\d{3}\s?\d{3,4}|07\d{3}\s?\d{6})")
_POSTCODE = re.compile(r"\b(LS|BD|HG|HX|HD|WF|S|YO|DN|HU)\d{1,2}(\s?\d[A-Z]{2})?\b")


def _field(body: str, label: str) -> Optional[str]:
    # "Name: Tom Bradley" on a form, or "Caller: Gareth Lloyd, facilities..." in a phone note
    # stop at a new line or a full stop followed by a space - not the dots in an email address
    m = re.search(rf"\b{label}:\s*(.+?)(?=\.\s|\.$|\n|$)", body, re.I)
    return m.group(1).strip() if m else None


class RuleClassifier:
    def classify(self, email: dict) -> Decision:
        subj, body = email["subject"], email["body"]
        text = f"{subj}\n{body}".lower()
        sender = email["from_email"].lower()

        def d(category, conf, why, **kw):
            return Decision(category=category, confidence=conf, reasoning=why, source="rules",
                            summary=kw.pop("summary", subj), **kw)

        # Pull out whatever contact details are in there first - the service desk
        # needs them too, not just the estimators
        ex = Extracted()
        ex.contact_name = _field(body, "Name") or _field(body, "Caller")
        ex.company = _field(body, "Company")
        if not ex.company and ex.contact_name and " from " in ex.contact_name:
            ex.contact_name, ex.company = [x.strip() for x in ex.contact_name.split(" from ", 1)]
        ex.email = _field(body, "Email") or (None if "tarnwick" in sender else email["from_email"])
        if not ex.contact_name and "tarnwick" not in sender:
            ex.contact_name = email["from_name"]
        if ex.contact_name and "," in ex.contact_name:
            ex.contact_name, rest = [s.strip() for s in ex.contact_name.split(",", 1)]
            ex.company = ex.company or re.sub(r"^(facilities( manager)?|manager|from)\s+(at\s+)?", "", rest, flags=re.I)
        m = _PHONE.search(body)
        ex.phone = m.group(0) if m else None
        pc = _POSTCODE.search(body)
        full_pc = re.search(r"([A-Z][\w ,]{3,60}?,?\s*)?\b[A-Z]{1,2}\d{1,2}\s?\d[A-Z]{2}\b", body)
        if full_pc:
            ex.site_address = full_pc.group(0).strip(" ,")
        for town in ("leeds", "wakefield", "ilkley", "sheffield", "harrogate", "york", "bradford"):
            if town in text and not ex.site_address:
                ex.site_address = (pc.group(0) + " " if pc else "") + town.title() + " (partial)"
                break
        for p in ("dental surgery", "surgery", "office", "workshop", "cafe", "school", "academy", "warehouse", "shop"):
            if p in text:
                ex.premises_type = p
                break
        if "existing" in text or "current" in text or "isn't coping" in text or "replace" in text:
            ex.current_installation = "Mentioned (see message)"
        for t in ("before we open in march", "new year", "before summer", "april", "summer"):
            if t in text:
                ex.timescale = t
                break
        if "come and look" in text or "site visit" in text:
            ex.site_visit = "Requested"

        if "tender" in text and ("alert" in text or "opportunity" in text) and "published" in text:
            return d("tender_alert", 0.95, "Automated tender portal alert", extracted=ex)
        if any(k in text for k in ("service was due", "still waiting", "engineer is booked",
                                   "not cooling", "broken", "breakdown", "fault", "overheating")):
            urgent = any(k in text for k in ("overheating", "not cooling", "server"))
            return d("service_request", 0.8, "Chasing a visit or reporting a fault",
                     urgency="high" if urgent else "normal", extracted=ex)
        if "unsubscribe" in text or "use code" in text or re.search(r"\b(\d+% off|winter sale|sale:)", text):
            return d("supplier_marketing", 0.9, "Marketing language and an unsubscribe link", extracted=ex)
        if any(k in text for k in (" cv", "apprenticeship", "job application", "vacancy")):
            return d("job_applicant", 0.9, "Mentions a CV or apprenticeship", extracted=ex)

        has_ac = any(k in text for k in ("air con", "air-con", "cooling", "wall unit", "split", "hot in summer"))
        has_vent = any(k in text for k in ("ventilation", "extraction", "heat recovery"))
        has_heat = any(k in text for k in ("boiler", "heating"))
        dnb = "design and build" in text or "fit out" in text
        work = ("design_and_build" if dnb else
                "mixed" if sum([has_ac, has_vent, has_heat]) > 1 else
                "air_conditioning" if has_ac else "ventilation" if has_vent else
                "heating" if has_heat else "unknown")

        if dnb or "sq m" in text or "3-storey" in text:
            value = 250000
        elif "big site" in text or "two commercial boilers" in text:
            value = 60000
        elif any(k in text for k in ("single wall unit", "small cafe", "rough price")):
            value = 2500
        elif re.search(r"\b[2-9] (treatment )?rooms\b|\b\d+ treatment rooms\b", text):
            value = 15000
        else:
            value = 8000

        if work == "unknown":
            return d("other", 0.4, "Could not tell what this is", extracted=ex)
        summary = body.split("Message:")[-1].strip().split(".")[0][:140]
        return d("new_enquiry", 0.85 if ex.phone or ex.email else 0.65,
                 "Customer asking about new work", work_type=work, estimated_value_gbp=value,
                 urgency="high" if value >= 50000 else "normal", extracted=ex, summary=summary)


def get_classifier():
    try:
        return LLMClassifier()
    except RuntimeError:
        return RuleClassifier()
