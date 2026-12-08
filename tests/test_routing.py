from datetime import datetime
from pathlib import Path

import pytest

from triage.classifier import Decision, Extracted, RuleClassifier
from triage.followup import check_leads
from triage.pipeline import MockJobSystem, acknowledgement, process, route

ROOT = Path(__file__).parent.parent


def dec(**kw):
    base = dict(category="new_enquiry", summary="x", confidence=0.9)
    base.update(kw)
    return Decision(**base)


def mail(subject, body, sender="someone@example.co.uk", name="Someone", **kw):
    return {"id": "t", "received": "2026-12-08T09:00:00", "from_name": name,
            "from_email": sender, "subject": subject, "body": body, **kw}


@pytest.fixture
def jms():
    return MockJobSystem(ROOT / "data/jms_customers.json")


# ---- routing rules -----------------------------------------------------------
def test_small_jobs_go_to_jo_whatever_the_type():
    assert route(dec(work_type="air_conditioning", estimated_value_gbp=2500))[0] == "jo"
    assert route(dec(work_type="heating", estimated_value_gbp=4999))[0] == "jo"


def test_five_thousand_exactly_is_not_small_works():
    assert route(dec(work_type="air_conditioning", estimated_value_gbp=5000))[0] == "dana"


def test_aircon_goes_to_dana():
    assert route(dec(work_type="air_conditioning", estimated_value_gbp=15000))[0] == "dana"


@pytest.mark.parametrize("work", ["ventilation", "heating", "design_and_build", "mixed"])
def test_everything_else_goes_to_marek(work):
    assert route(dec(work_type=work, estimated_value_gbp=20000))[0] == "marek"


def test_low_confidence_goes_to_a_human():
    assert route(dec(work_type="air_conditioning", confidence=0.5))[0] == "review"


# ---- classifier edge cases ---------------------------------------------------
def test_car_sales_breakdown_is_not_marketing():
    e = mail("Phone message", "Caller: Dave from York Car Sales. Server room AC not cooling.")
    assert RuleClassifier().classify(e).category == "service_request"


def test_reception_phone_note_extracts_the_caller_not_reception():
    e = mail("Phone message", "Message taken 08:05. Caller: Gareth Lloyd, facilities at Harrogate Academy. "
             "Wants new boilers. Call 01423 555 0199.", sender="reception@tarnwick-climate.co.uk", name="Reception")
    ex = RuleClassifier().classify(e).extracted
    assert ex.contact_name == "Gareth Lloyd" and ex.email is None and ex.phone == "01423 555 0199"


def test_website_form_email_address_is_kept_whole():
    e = mail("New website enquiry", "Name: Tom Bradley\nCompany: Bradley Joinery Ltd\nEmail: tom@bradleyjoinery.co.uk\n"
             "Phone: 07700 900456\nMessage: Workshop extraction isn't coping.", sender="noreply@tarnwick-climate.co.uk")
    ex = RuleClassifier().classify(e).extracted
    assert ex.email == "tom@bradleyjoinery.co.uk" and ex.company == "Bradley Joinery Ltd"


def test_every_acknowledgement_goes_to_a_valid_address():
    import json, re
    from triage.pipeline import run
    results, _ = run(ROOT / "data/sample_inbox.json", ROOT / "data/jms_customers.json", RuleClassifier())
    for r in results:
        if r.ack:
            assert re.fullmatch(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", r.ack["to"]) and "." in r.ack["to"].split("@")[1]
            assert r.ack["to"] != "noreply@tarnwick-climate.co.uk"


# ---- pipeline behaviour ------------------------------------------------------
def test_existing_customer_breakdown_found_by_phone(jms):
    e = mail("Phone message", "Caller: Dave. Server room overheating. 01904 555 0142.",
             sender="reception@tarnwick-climate.co.uk", name="Reception")
    r = process(e, RuleClassifier(), jms)
    assert r.owner == "service_desk" and r.existing_customer.startswith("C-1107")


def test_enquiry_without_email_still_creates_lead_and_callback(jms):
    e = mail("Phone message - boiler", "Caller: Ann Lee. Wants a quote to replace two commercial boilers. "
             "Call 01423 555 0100.", sender="reception@tarnwick-climate.co.uk", name="Reception")
    r = process(e, RuleClassifier(), jms)
    assert r.lead_id and r.ack is None
    assert any("back within the hour" in a for a in r.actions)


def test_customer_reply_goes_on_the_existing_lead(jms):
    first = process(mail("Air con quote", "Need air con in 3 rooms at our office, Leeds LS1 4AB."), RuleClassifier(), jms)
    reply = process(mail(f"Re: We've received your enquiry ({first.lead_id})", "Photos attached",
                         attachments=["a.jpg"]), RuleClassifier(), jms)
    assert reply.category == "lead_update" and reply.lead_id == first.lead_id
    assert len(jms.leads) == 1 and jms.leads[first.lead_id]["updates"]


def test_classifier_failure_never_drops_an_email(jms):
    class Broken:
        def classify(self, e):
            raise TimeoutError("AI timeout")
    r = process(mail("Air con quote", "Need air con in our office in Leeds LS1 4AB."), Broken(), jms)
    assert r.owner == "review"


# ---- acknowledgement + follow-up --------------------------------------------
def test_ack_only_asks_for_what_is_missing():
    d = dec(work_type="air_conditioning", extracted=Extracted(
        contact_name="Priya Shah", email="p@x.co.uk", site_address="1 High St, Leeds LS1 1AA",
        premises_type="office", timescale="March", site_visit="yes"))
    ack = acknowledgement(d, "dana", "L-2601")
    assert ack["body"].startswith("Hi Priya,")
    assert len(ack["missing"]) == 2  # current installation + photos
    assert "Dana Whitlock will be looking after it" in ack["body"]


def test_followup_reminds_then_escalates():
    leads = {"L-1": {"created_at": "2026-12-08T09:00:00", "owner": "Dana Whitlock"},
             "L-2": {"created_at": "2026-12-08T09:00:00", "owner": "Marek Zielinski"},
             "L-3": {"created_at": "2026-12-08T09:00:00", "owner": "Jo Parfitt"}}
    out = {f["lead_id"]: f["status"] for f in check_leads(leads, {"L-3": "2026-12-08T10:00:00"},
                                                           datetime(2026, 12, 8, 14, 0))}
    assert out == {"L-1": "reminder", "L-2": "reminder", "L-3": "contacted"}
    later = check_leads(leads, {}, datetime(2026, 12, 9, 9, 30))
    assert all(f["status"] == "escalated" for f in later)
