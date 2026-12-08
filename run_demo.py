"""Runs the sample inbox through the triage and writes everything to ./out

    python run_demo.py

No API key needed (uses the rule-based classifier). Set ANTHROPIC_API_KEY or
OPENAI_API_KEY to try it with a real model.

Open out/demo.html in a browser to see what happened to each email.
"""
import csv
import html
import json
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from triage.classifier import get_classifier
from triage.config import TEAM
from triage.followup import check_leads, daily_summary
from triage.pipeline import run

ROOT = Path(__file__).parent
OUT = ROOT / "out"
OUT.mkdir(exist_ok=True)

# The follow-up check is shown as if it ran at 9am the next morning
CHECK_TIME = datetime(2026, 12, 9, 9, 0)

LABEL = {**{k: v["name"] for k, v in TEAM.items()}, "callum_digest": "Callum's tender digest",
         "archive": "Suppliers folder", "office": "Office team", "review": "Needs a human"}

classifier = get_classifier()
inbox = {e["id"]: e for e in json.loads((ROOT / "data/sample_inbox.json").read_text())}
results, jms = run(ROOT / "data/sample_inbox.json", ROOT / "data/jms_customers.json", classifier)
contacts = json.loads((ROOT / "data/estimator_contacts.json").read_text())
followups = check_leads(jms.leads, contacts, CHECK_TIME)
summary = daily_summary(results, followups)

# ---- machine-readable outputs ------------------------------------------------
(OUT / "results.json").write_text(json.dumps([asdict(r) for r in results], indent=2, default=str))
(OUT / "leads_created.json").write_text(json.dumps(jms.leads, indent=2))
(OUT / "followups.json").write_text(json.dumps(followups, indent=2))
(OUT / "summary.json").write_text(json.dumps(summary, indent=2))

with open(OUT / "triage_log.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["email", "received", "from", "subject", "category", "confidence",
                "sent_to", "why", "lead", "existing_customer", "ack_sent_to", "ack_minutes"])
    for r in results:
        w.writerow([r.email_id, r.received, r.sender, r.subject, r.category, r.confidence,
                    LABEL[r.owner], r.reason, r.lead_id or "", r.existing_customer or "",
                    r.ack_to or "", "" if r.ack_minutes is None else r.ack_minutes])

with open(OUT / "acknowledgements.txt", "w") as f:
    for r in results:
        if r.ack:
            f.write(f"TO: {r.ack['to']}\nSUBJECT: {r.ack['subject']}\n\n{r.ack['body']}\n\n{'=' * 70}\n\n")

# ---- console output ---------------------------------------------------------
print(f"Classifier: {type(classifier).__name__}\n")
print(f"{'#':4} {'Subject':42} {'Category':19} Sent to")
print("-" * 92)
for r in results:
    print(f"{r.email_id:4} {r.subject[:41]:42} {r.category:19} {LABEL[r.owner]}"
          + (f"  [{r.lead_id}]" if r.lead_id else ""))
print(f"\nFollow-up check at {CHECK_TIME:%a %d %b %H:%M}:")
for f_ in followups:
    print(f"  {f_['lead_id']} ({f_['owner']}): {f_['detail']}")
print("\nSummary:", json.dumps(summary, indent=2))

# ---- demo.html --------------------------------------------------------------
e = html.escape
CHIP = {"new_enquiry": ("New enquiry", "#0f6b57"), "lead_update": ("Reply to a lead", "#2f6fb0"),
        "service_request": ("Service request", "#b26a00"), "tender_alert": ("Tender alert", "#6a4fb0"),
        "supplier_marketing": ("Supplier marketing", "#7a7a7a"), "job_applicant": ("Job applicant", "#7a7a7a"),
        "other": ("Not sure", "#b3261e")}
FSTAT = {"contacted": ("Contacted", "#0f6b57"), "waiting": ("In time", "#2f6fb0"),
         "reminder": ("Reminder sent", "#b26a00"), "escalated": ("Escalated to Callum", "#b3261e")}


def chip(text, colour):
    return f'<span class="chip" style="--c:{colour}">{e(text)}</span>'


cards = []
for r in results:
    src = inbox[r.email_id]
    label, colour = CHIP.get(r.category, (r.category, "#555"))
    if r.owner == "review":
        label, colour = "Needs a human", "#b3261e"
    t = datetime.fromisoformat(r.received).strftime("%H:%M")
    attach = "".join(f'<span class="att">📎 {e(a)}</span>' for a in src.get("attachments", []))
    ack = (f'<div class="ack"><div class="ack-h">Email sent to the customer · {e(r.ack["subject"])}</div>'
           f'<pre>{e(r.ack["body"])}</pre></div>') if r.ack else ""
    extra = []
    if r.existing_customer:
        extra.append(f"Existing customer: {e(r.existing_customer)}")
    if r.decision and r.decision.get("estimated_value_gbp") and r.lead_id:
        extra.append(f"Rough value: £{r.decision['estimated_value_gbp']:,}")
    extra.append(f"Confidence: {r.confidence:.0%}")
    cards.append(f"""
<details class="card">
  <summary>
    <span class="time">{t}</span>
    <span class="subj"><b>{e(src['from_name'])}</b><br><span class="muted">{e(r.subject)}</span></span>
    {chip(label, colour)}
    <span class="to">→ <b>{e(LABEL[r.owner])}</b>{f'<br><span class="muted">{r.lead_id}</span>' if r.lead_id else ''}</span>
  </summary>
  <div class="body">
    <div class="cols">
      <div><div class="h">Original email</div><div class="muted small">From {e(src['from_email'])}</div>
        <pre>{e(src['body'])}</pre>{attach}</div>
      <div><div class="h">What the automation did</div>
        <p class="why">{e(r.reason)}</p><ul>{''.join(f'<li>{e(a)}</li>' for a in r.actions)}</ul>
        <p class="muted small">{' · '.join(extra)}</p></div>
    </div>{ack}
  </div>
</details>""")

frows = "".join(
    f"<tr><td>{f_['lead_id']}</td><td>{e(f_['owner'])}</td><td>{chip(*FSTAT[f_['status']])}</td><td>{e(f_['detail'])}</td></tr>"
    for f_ in followups)
s = summary
tiles = [(s["emails_in"], "emails in"), (s["genuine_enquiries"], "genuine enquiries"),
         (s["kept_away_from_estimators"], "kept away from estimators"),
         (f"{s['slowest_ack_minutes']} min", "slowest acknowledgement (target 60)"),
         (f"£{s['pipeline_value_gbp']:,}", "rough value of today's leads"),
         (s["escalated_to_callum"], "escalated to Callum next morning")]

page = f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tarnwick enquiry triage, demo run</title>
<style>
:root{{--ink:#1c2321;--muted:#66706c;--line:#e3e8e6;--bg:#f6f8f7;--brand:#0f6b57}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg)}}
.wrap{{max-width:1080px;margin:0 auto;padding:32px 20px 60px}}
h1{{font-size:26px;margin:0 0 4px}}h2{{font-size:18px;margin:36px 0 12px}}
.lead{{color:var(--muted);margin:0 0 24px;max-width:760px}}
.tiles{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px}}
.tile{{background:#fff;border:1px solid var(--line);border-radius:10px;padding:14px}}
.tile b{{display:block;font-size:24px;color:var(--brand)}}.tile span{{font-size:13px;color:var(--muted)}}
.card{{background:#fff;border:1px solid var(--line);border-radius:10px;margin-bottom:8px}}
.card summary{{display:grid;grid-template-columns:52px 1fr 170px 210px;gap:12px;align-items:center;padding:12px 16px;cursor:pointer;list-style:none}}
.card summary::-webkit-details-marker{{display:none}}.card[open] summary{{border-bottom:1px solid var(--line)}}
.time{{font-variant-numeric:tabular-nums;color:var(--muted)}}
.chip{{justify-self:start;display:inline-block;font-size:12px;font-weight:600;padding:3px 9px;border-radius:99px;color:var(--c);background:color-mix(in srgb,var(--c) 12%,#fff);white-space:nowrap}}
.muted{{color:var(--muted)}}.small{{font-size:13px}}
.body{{padding:16px}}.cols{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}
.h{{font-weight:600;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:var(--muted);margin-bottom:4px}}
pre{{white-space:pre-wrap;font:13.5px/1.5 ui-monospace,Menlo,Consolas,monospace;background:var(--bg);padding:12px;border-radius:8px;margin:6px 0}}
.why{{font-weight:600;margin:4px 0}}ul{{margin:4px 0 8px;padding-left:18px}}li{{margin:3px 0}}
.att{{display:inline-block;font-size:13px;margin-right:10px;color:var(--muted)}}
.ack{{margin-top:14px;border:1px solid #cfe3dc;border-radius:8px;padding:10px 12px;background:#f3faf7}}
.ack-h{{font-size:13px;font-weight:600;color:var(--brand)}}.ack pre{{background:#fff;font:14.5px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif}}
table{{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden}}
td,th{{text-align:left;padding:10px 14px;border-bottom:1px solid var(--line)}}th{{font-size:13px;color:var(--muted)}}
.hint{{font-size:13px;color:var(--muted);margin:-4px 0 10px}}
@media(max-width:760px){{.card summary{{grid-template-columns:44px 1fr}}.cols{{grid-template-columns:1fr}}}}
</style></head><body><div class="wrap">
<h1>Tarnwick Climate Services: sales inbox triage</h1>
<p class="lead">A demo run of the prototype on a morning's sample inbox (all invented). Each email is read, sorted and sent to the right person within a couple of minutes. Real enquiries get a reply straight away and a lead in the job system. Click any email to see what happened and why.</p>
<div class="tiles">{''.join(f'<div class="tile"><b>{v}</b><span>{e(k)}</span></div>' for v, k in tiles)}</div>
<h2>Tuesday morning's inbox</h2><p class="hint">Click an email to open it.</p>
{''.join(cards)}
<h2>Follow-up check: Wednesday 09:00</h2>
<p class="hint">Runs every 30 minutes. If nobody has contacted a customer within 4 hours the estimator gets a reminder, and after 24 hours Callum is told. This is the step that would have saved the £40k job.</p>
<table><tr><th>Lead</th><th>Owner</th><th>Status</th><th>Detail</th></tr>{frows}</table>
<p class="muted small" style="margin-top:28px">Prototype by Sai Kiran Reddy Pullamgari · {'rule-based classifier, no API key' if type(classifier).__name__ == 'RuleClassifier' else 'AI classifier'} · generated {datetime.now():%d %b %Y %H:%M}</p>
</div></body></html>"""
(OUT / "demo.html").write_text(page)
print(f"\nWrote {OUT}/demo.html and the rest of the outputs")
