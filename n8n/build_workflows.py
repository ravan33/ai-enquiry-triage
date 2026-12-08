"""Builds the two n8n workflow files from the shared Code-node scripts, so the
JavaScript lives in normal .js files (testable) instead of inside JSON strings.

    python n8n/build_workflows.py
"""
import json
import uuid
from pathlib import Path

HERE = Path(__file__).parent
CODE = {p.stem: p.read_text() for p in (HERE / "code").glob("*.js")}
INBOX = json.loads((HERE.parent / "data/sample_inbox.json").read_text())

AI_PROMPT = (HERE.parent / "triage/classifier.py").read_text().split('SYSTEM_PROMPT = """')[1].split('"""')[0]
AI_PROMPT = AI_PROMPT.replace("{schema}", (
    '{"category": "...", "work_type": "...", "estimated_value_gbp": 0, "urgency": "low|normal|high", '
    '"summary": "one line", "confidence": 0.0, "reasoning": "one line", "extracted": {"contact_name": null, '
    '"company": null, "email": null, "phone": null, "site_address": null, "premises_type": null, '
    '"current_installation": null, "photos": false, "timescale": null, "site_visit": null}}'))


class Flow:
    def __init__(self, name):
        self.name, self.nodes, self.conn = name, [], {}

    def node(self, name, type_, params, pos, version=1, **extra):
        self.nodes.append({"parameters": params, "id": str(uuid.uuid5(uuid.NAMESPACE_DNS, self.name + name)),
                           "name": name, "type": type_, "typeVersion": version, "position": pos, **extra})
        return name

    def link(self, a, b, out=0, inp=0):
        main = self.conn.setdefault(a, {"main": []})["main"]
        while len(main) <= out:
            main.append([])
        main[out].append({"node": b, "type": "main", "index": inp})

    def chain(self, *names):
        for a, b in zip(names, names[1:]):
            self.link(a, b)

    def code(self, name, js, pos, each=False):
        p = {"jsCode": js}
        if each:
            p["mode"] = "runOnceForEachItem"
        return self.node(name, "n8n-nodes-base.code", p, pos, version=2)

    def note(self, text, pos, w=380, h=200, color=7):
        self.nodes.append({"parameters": {"content": text, "width": w, "height": h, "color": color},
                           "id": str(uuid.uuid4()), "name": f"Note {len(self.nodes)}",
                           "type": "n8n-nodes-base.stickyNote", "typeVersion": 1, "position": pos})

    def save(self, path):
        path.write_text(json.dumps({"name": self.name, "nodes": self.nodes, "connections": self.conn,
                                    "settings": {"executionOrder": "v1"}, "pinData": {}}, indent=2))
        print("wrote", path.name, f"({len([n for n in self.nodes if 'stickyNote' not in n['type']])} nodes)")


REPLY_CHECK = r"""// Is this a customer replying to our acknowledgement? e.g. "Re: We've received your enquiry (L-2601)"
// If so it belongs on the existing lead, not treated as a new enquiry.
return $input.all().map(item => {
  const m = (item.json.email.subject || '').match(/\bL-\d{4}\b/);
  return { json: { ...item.json, reply_to_lead: m ? m[0] : null } };
});"""

MOCK_JMS = r"""// Stand-in for the job management system's "create lead" API.
// Gives each new lead a reference and puts it into the customer's reply.
const CUSTOMERS = """ + (HERE.parent / "data/jms_customers.json").read_text().strip() + r""";
let next = 2601;
return $input.all().map(item => {
  const j = item.json;
  const dom = (j.lead.email || '').split('@')[1];
  const cust = CUSTOMERS.find(c => c.email_domain === dom);
  const ref = `L-${next++}`;
  const ack = j.ack ? { ...j.ack, subject: j.ack.subject.replace('L-PENDING', ref), body: j.ack.body.replace('L-PENDING', ref) } : null;
  return { json: { ...j, lead_id: ref, existing_customer: cust ? cust.customer_id : null, ack } };
});"""

SUMMARY = r"""// What happened this run - the same numbers Callum would get each morning
const all = $input.all().map(i => i.json);
const leads = all.filter(r => r.is_lead);
return [{ json: {
  emails_in: all.length,
  genuine_enquiries: leads.length,
  acknowledged_by_email: leads.filter(r => r.ack).length,
  phone_callbacks: leads.filter(r => r.callback).length,
  kept_away_from_estimators: all.filter(r => !r.is_lead && !r.reply_to_lead).length,
  needs_a_human: all.filter(r => r.owner === 'review').length,
  by_person: all.reduce((acc, r) => (acc[r.owner_name] = (acc[r.owner_name] || 0) + 1, acc), {}),
} }];"""

FOLLOWUP = r"""// Runs every 30 min. Leads nobody has contacted: reminder after 4h, Callum after 24h.
const now = new Date();
return $input.all().flatMap(item => {
  const lead = item.json;
  if (lead.first_contact_at) return [];
  const hours = (now - new Date(lead.created_at)) / 36e5;
  if (hours >= 24) return [{ json: { ...lead, action: 'escalate',
    message: `Lead ${lead.lead_id} (${lead.contact || lead.company}) has had no contact for ${hours.toFixed(1)} hours. Owner: ${lead.owner}.` } }];
  if (hours >= 4 && !lead.reminder_sent) return [{ json: { ...lead, action: 'remind',
    message: `Reminder: ${lead.lead_id} (${lead.contact || lead.company}) came in ${hours.toFixed(1)} hours ago and hasn't been contacted yet.` } }];
  return [];
});"""


# =============================================================== DEMO (offline)
demo = Flow("Tarnwick enquiry triage - DEMO (runs offline)")
demo.note("## Tarnwick enquiry triage: demo\nRuns on 12 made-up emails with **no accounts or API keys**.\n\n"
          "Click **Execute workflow**, then open any node to see what it did. The real version "
          "(`tarnwick_triage_production.json`) uses the same logic, but reads the Microsoft 365 mailbox and uses an AI model to read each email.",
          [-80, -230], w=520, h=170, color=4)
demo.node("Run demo", "n8n-nodes-base.manualTrigger", {}, [0, 100])
demo.code("Sample inbox (12 emails)", "return " + json.dumps([{"json": {"email": e}} for e in INBOX], indent=1) + ";", [220, 100])
demo.code("Is it a reply to a lead?", REPLY_CHECK, [440, 100])
demo.node("Reply to a lead?", "n8n-nodes-base.if", {
    "conditions": {"options": {"caseSensitive": True, "typeValidation": "loose"}, "combinator": "and",
                   "conditions": [{"id": "r1", "leftValue": "={{ $json.reply_to_lead }}", "rightValue": "",
                                   "operator": {"type": "string", "operation": "notEmpty", "singleValue": True}}]},
    "looseTypeValidation": True, "options": {}}, [660, 100], version=2.2)
demo.code("Add to existing lead", r"""return $input.all().map(i => ({ json: {
  email_id: i.json.email.id, subject: i.json.email.subject, category: 'lead_update', owner: 'dana',
  owner_name: 'Dana Whitlock', reply_to_lead: i.json.reply_to_lead, is_lead: false,
  reason: `Reply about existing lead ${i.json.reply_to_lead}, added to it and owner told`,
  attachments: i.json.email.attachments || [] } }));""", [900, -60])
demo.code("Read + classify (rules)", CODE["rules_classifier"], [900, 200])
demo.code("Route + write reply", CODE["route_and_reply"], [1120, 200])
demo.node("Who gets it?", "n8n-nodes-base.if", {
    "conditions": {"options": {"caseSensitive": True, "typeValidation": "loose"}, "combinator": "and",
                   "conditions": [{"id": "l1", "leftValue": "={{ $json.is_lead }}", "rightValue": True,
                                   "operator": {"type": "boolean", "operation": "true", "singleValue": True}}]},
    "looseTypeValidation": True, "options": {}}, [1340, 200], version=2.2)
demo.code("Create lead (mock job system)", MOCK_JMS, [1560, 100])
demo.node("All results", "n8n-nodes-base.merge", {"numberInputs": 3}, [1800, 200], version=3)
demo.code("Run summary", SUMMARY, [2020, 200])

demo.chain("Run demo", "Sample inbox (12 emails)", "Is it a reply to a lead?", "Reply to a lead?")
demo.link("Reply to a lead?", "Add to existing lead", 0)
demo.link("Reply to a lead?", "Read + classify (rules)", 1)
demo.chain("Read + classify (rules)", "Route + write reply", "Who gets it?")
demo.link("Who gets it?", "Create lead (mock job system)", 0)
demo.link("Create lead (mock job system)", "All results", 0, 0)
demo.link("Who gets it?", "All results", 1, 1)
demo.link("Add to existing lead", "All results", 0, 2)
demo.link("All results", "Run summary")
demo.save(HERE / "tarnwick_triage_demo.json")


# ============================================================ PRODUCTION (M365)
GRAPH = "https://graph.microsoft.com/v1.0/users/{{ $('Settings').first().json.sales_mailbox }}"
MS = {"authentication": "predefinedCredentialType", "nodeCredentialType": "microsoftOutlookOAuth2Api"}


def http(flow, name, method, url, pos, body=None, auth=MS, **extra):
    p = {"method": method, "url": "=" + url, **(auth or {}), "options": {}}
    if body is not None:
        p.update({"sendBody": True, "specifyBody": "json", "jsonBody": "=" + body})
    return flow.node(name, "n8n-nodes-base.httpRequest", p, pos, version=4.2, **extra)


AI_PARSE = r"""// Check the AI's answer. If it's missing, broken or not valid, use the rules
// instead and force a human check, so no email is ever dropped.
""" + CODE["rules_classifier"].split("if (typeof $input")[0] + r"""
const CATS = ['new_enquiry', 'service_request', 'tender_alert', 'supplier_marketing', 'job_applicant', 'other'];
return $input.all().map((item, i) => {
  const email = $('Is it a reply to a lead?').all()[i].json.email;
  let decision;
  try {
    const raw = item.json.choices[0].message.content;
    decision = JSON.parse(raw.slice(raw.indexOf('{'), raw.lastIndexOf('}') + 1));
    if (!CATS.includes(decision.category) || typeof decision.confidence !== 'number') throw new Error('bad shape');
    decision.source = 'ai';
  } catch (e) {
    decision = classify(email);
    decision.confidence = Math.min(decision.confidence, 0.5);
    decision.reasoning += ` | AI answer unusable (${e.message}), used rules`;
  }
  return { json: { email, decision } };
});"""

prod = Flow("Tarnwick enquiry triage - PRODUCTION (Microsoft 365)")
prod.note("## Before switching on\n1. Fill in **Settings** (mailbox, job system URL, Teams webhook).\n"
          "2. Add a Microsoft Outlook OAuth2 credential to the Microsoft Graph nodes, an OpenAI credential "
          "(header auth) to **AI reads the email**, and the job system's API key to the job system nodes.\n"
          "3. Run in **shadow mode** first: disable the 'Send acknowledgement' node for a week and compare the log with what the team would have done.",
          [-120, -340], w=560, h=240, color=3)
prod.node("Every 2 minutes", "n8n-nodes-base.scheduleTrigger",
          {"rule": {"interval": [{"field": "minutes", "minutesInterval": 2}]}}, [0, 100], version=1.2)
prod.node("Settings", "n8n-nodes-base.set", {"mode": "raw", "jsonOutput": json.dumps({
    "sales_mailbox": "sales@tarnwick-climate.co.uk", "jms_base_url": "https://jobs.example-jms.co.uk/api",
    "teams_webhook_url": "https://example.webhook.office.com/REPLACE_ME", "ai_model": "gpt-4o-mini"}, indent=2),
    "options": {}}, [200, 100], version=3.4)
http(prod, "Get new emails (Graph)", "GET",
     GRAPH + "/mailFolders/inbox/messages?$filter=isRead eq false&$top=50&$select=id,subject,from,receivedDateTime,body,hasAttachments",
     [400, 100])
prod.code("Tidy emails", r"""// One item per email, in the same shape the demo uses
return $input.first().json.value.map(m => ({ json: { email: {
  id: m.id, received: m.receivedDateTime, subject: m.subject || '',
  from_name: m.from?.emailAddress?.name || '', from_email: m.from?.emailAddress?.address || '',
  body: (m.body?.content || '').replace(/<style[\s\S]*?<\/style>/gi, '').replace(/<[^>]+>/g, ' ').replace(/&nbsp;/g, ' ').replace(/\s+\n/g, '\n').trim(),
  has_attachments: m.hasAttachments } } }));""", [600, 100])
prod.code("Is it a reply to a lead?", REPLY_CHECK, [800, 100])
prod.node("Reply to a lead?", "n8n-nodes-base.if", demo.nodes[4]["parameters"], [1000, 100], version=2.2)
http(prod, "Add note to lead (job system)", "POST",
     "{{ $('Settings').first().json.jms_base_url }}/leads/{{ $json.reply_to_lead }}/notes", [1240, -80],
     body='{{ JSON.stringify({ note: "Customer replied: " + $json.email.body.slice(0, 500), has_attachments: $json.email.has_attachments }) }}',
     auth={"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"})
http(prod, "AI reads the email", "POST", "https://api.openai.com/v1/chat/completions", [1240, 240],
     body='{{ JSON.stringify({ model: $("Settings").first().json.ai_model, temperature: 0, '
          'response_format: { type: "json_object" }, messages: [ { role: "system", content: '
          + json.dumps(AI_PROMPT) + ' }, { role: "user", content: "From: " + $json.email.from_name + " <" + '
          '$json.email.from_email + ">\\nSubject: " + $json.email.subject + "\\n\\n" + $json.email.body.slice(0, 6000) } ] }) }}',
     auth={"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"},
     onError="continueRegularOutput", retryOnFail=True, maxTries=3)
prod.code("Check AI answer (rules backup)", AI_PARSE, [1460, 240])
prod.code("Route + write reply", CODE["route_and_reply"], [1680, 240])
prod.node("Who gets it?", "n8n-nodes-base.switch", {"rules": {"values": [
    {"conditions": {"options": {"caseSensitive": True, "typeValidation": "loose"}, "combinator": "and",
                    "conditions": [{"leftValue": "={{ $json.is_lead }}", "rightValue": True,
                                    "operator": {"type": "boolean", "operation": "true", "singleValue": True}}]},
     "renameOutput": True, "outputKey": "Estimator"},
    {"conditions": {"options": {"caseSensitive": True, "typeValidation": "loose"}, "combinator": "and",
                    "conditions": [{"leftValue": "={{ ['service_desk','office'].includes($json.owner) }}", "rightValue": True,
                                    "operator": {"type": "boolean", "operation": "true", "singleValue": True}}]},
     "renameOutput": True, "outputKey": "Forward"},
    {"conditions": {"options": {"caseSensitive": True, "typeValidation": "loose"}, "combinator": "and",
                    "conditions": [{"leftValue": "={{ $json.owner }}", "rightValue": "review",
                                    "operator": {"type": "string", "operation": "equals"}}]},
     "renameOutput": True, "outputKey": "Needs a human"}]},
    "options": {"fallbackOutput": "extra", "renameFallbackOutput": "File away"}}, [1900, 240], version=3.2)

http(prod, "Create lead (job system)", "POST", "{{ $('Settings').first().json.jms_base_url }}/leads", [2140, 20],
     body="{{ JSON.stringify($json.lead) }}",
     auth={"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"})
prod.code("Put lead ref in reply", r"""return $input.all().map((item, i) => {
  const routed = $('Route + write reply').all().filter(r => r.json.is_lead)[i].json;
  const ref = item.json.lead_id || item.json.id;
  const ack = routed.ack ? { ...routed.ack, subject: routed.ack.subject.replace('L-PENDING', ref),
                             body: routed.ack.body.replace('L-PENDING', ref) } : null;
  return { json: { ...routed, lead_id: ref, ack } };
});""", [2360, 20])
http(prod, "Send acknowledgement (Graph)", "POST", GRAPH + "/sendMail", [2580, -80],
     body='{{ JSON.stringify({ message: { subject: $json.ack.subject, body: { contentType: "Text", content: $json.ack.body }, '
          'toRecipients: [ { emailAddress: { address: $json.ack.to } } ] }, saveToSentItems: true }) }}',
     executeOnce=False)
http(prod, "Tell the estimator (Teams)", "POST", "{{ $('Settings').first().json.teams_webhook_url }}", [2580, 100],
     body='{{ JSON.stringify({ text: ($json.urgency === "high" ? "🔴 HIGH PRIORITY - " : "") + "New enquiry for " + $json.owner_name + " (" + $json.lead_id + "): " + ($json.lead.summary || "") + ($json.callback ? "\\n" + $json.callback : "") }) }}',
     auth=None)
http(prod, "Forward (Graph)", "POST", GRAPH + "/messages/{{ $json.email_id }}/forward", [2140, 200],
     body='{{ JSON.stringify({ comment: "Passed on automatically: " + $json.reason, toRecipients: [ { emailAddress: { address: $json.owner_email } } ] }) }}')
http(prod, "Alert office (Teams)", "POST", "{{ $('Settings').first().json.teams_webhook_url }}", [2140, 360],
     body='{{ JSON.stringify({ text: "Needs a human: \\"" + $json.subject + "\\" - " + $json.reason + ". Please reply within the hour." }) }}',
     auth=None)
prod.node("File away", "n8n-nodes-base.noOp", {}, [2140, 520])
http(prod, "Mark as read (Graph)", "PATCH", GRAPH + "/messages/{{ $('Tidy emails').item.json.email.id }}", [2840, 240],
     body='{{ JSON.stringify({ isRead: true, categories: ["Triaged"] }) }}', onError="continueRegularOutput")

prod.chain("Every 2 minutes", "Settings", "Get new emails (Graph)", "Tidy emails", "Is it a reply to a lead?", "Reply to a lead?")
prod.link("Reply to a lead?", "Add note to lead (job system)", 0)
prod.link("Reply to a lead?", "AI reads the email", 1)
prod.chain("AI reads the email", "Check AI answer (rules backup)", "Route + write reply", "Who gets it?")
prod.link("Who gets it?", "Create lead (job system)", 0)
prod.link("Who gets it?", "Forward (Graph)", 1)
prod.link("Who gets it?", "Alert office (Teams)", 2)
prod.link("Who gets it?", "File away", 3)
prod.chain("Create lead (job system)", "Put lead ref in reply")
prod.link("Put lead ref in reply", "Send acknowledgement (Graph)")
prod.link("Put lead ref in reply", "Tell the estimator (Teams)")
for n in ("Send acknowledgement (Graph)", "Forward (Graph)", "Alert office (Teams)", "File away", "Add note to lead (job system)"):
    prod.link(n, "Mark as read (Graph)")

# -- follow-up chaser, same file, own trigger
prod.note("## Follow-up chaser\nThe £40k job was lost because nobody followed up. Every 30 minutes this "
          "checks for leads with no contact: a reminder to the estimator after 4 hours, and Callum is told after 24.",
          [-120, 700], w=520, h=160, color=5)
prod.node("Every 30 minutes", "n8n-nodes-base.scheduleTrigger",
          {"rule": {"interval": [{"field": "minutes", "minutesInterval": 30}]}}, [0, 920], version=1.2)
http(prod, "Open leads (job system)", "GET",
     "https://jobs.example-jms.co.uk/api/leads?status=new&contacted=false", [240, 920],
     auth={"authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth"})
prod.code("Who needs chasing?", FOLLOWUP, [480, 920])
http(prod, "Remind / escalate (Teams)", "POST", "https://example.webhook.office.com/REPLACE_ME", [720, 920],
     body='{{ JSON.stringify({ text: ($json.action === "escalate" ? "@Callum Hughes " : "") + $json.message }) }}', auth=None)
prod.chain("Every 30 minutes", "Open leads (job system)", "Who needs chasing?", "Remind / escalate (Teams)")
prod.save(HERE / "tarnwick_triage_production.json")
