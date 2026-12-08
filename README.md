# Tarnwick enquiry triage (prototype)

An AI automation that sorts a busy shared sales inbox, so every genuine enquiry gets a reply within the hour and lands with the right person. It's built in **n8n** and **Python**.

The client is a fictional commercial HVAC firm, Tarnwick Climate Services in Leeds. Their sales inbox gets about 60 emails a day, but only 8 to 10 are real enquiries. Replies were taking 2 to 3 days, and a £40,000 job was lost because an email sat unread for six days.

![Demo: a morning's inbox, sorted](docs/demo_screenshot.png)

- **Watch the 2-minute walkthrough:** [`docs/walkthrough.mp4`](docs/walkthrough.mp4)
- **Click through the demo:** download [`out/demo.html`](out/demo.html) and open it in a browser
- **Read the client write-up:** [`docs/solution.md`](docs/solution.md) (PDF version: [`docs/solution.pdf`](docs/solution.pdf))

## Results on the sample inbox

- 12 emails in, 5 genuine enquiries, each with a lead created.
- 4 customers got a reply within 2 minutes. The 5th left only a phone number, so the estimator was told to phone them back.
- 6 emails never reached an estimator: supplier marketing, a tender alert, a CV and two service requests.
- A customer's reply with photos went onto her existing lead instead of creating a duplicate.
- The next morning's follow-up check escalated one lead nobody had called after 25 hours.

## What it does

For each email in the sales mailbox, it:

1. **Classifies** the email as a new enquiry, service request, tender alert, supplier marketing, job applicant or "not sure".
2. **Extracts** the customer's details from the email, website form or reception's phone note.
3. **Looks up** the customer in the job system to check whether they're an existing customer.
4. **Routes** it:
   - Dana for air con
   - Marek for ventilation, heating and design and build
   - Jo for anything likely under £5k
   - Service desk for existing customers
   - Callum's digest for tenders
   - Archive for supplier marketing
   - A person, when it isn't sure
5. **Creates a lead** in the job system and **emails the customer** an acknowledgement with a reference number. The same email asks only for the quote details that are missing.
6. **Alerts** the estimator.
7. **Chases** any lead nobody has contacted: a reminder after 4 hours, and Callum is told after 24.

A customer replying to their acknowledgement (with photos, say) is added to their existing lead rather than treated as a new enquiry.

## Run it

```bash
pip install pydantic pytest
python run_demo.py      # then open out/demo.html in a browser
python -m pytest -q     # 18 tests
node n8n/tests/check_against_python.js   # n8n logic gives the same answers as Python
```

No API key is needed. Without one, it uses a rule-based classifier that returns the same structured output as the AI version. To use a real model, set `ANTHROPIC_API_KEY` or `OPENAI_API_KEY`. If the AI call fails, it falls back to the rules and flags the email for a person to check.

## n8n version

- `n8n/tarnwick_triage_demo.json`: import into n8n and click **Execute workflow**. It runs the 12 sample emails offline, and you can click any node to see what it did. I tested it in n8n 2.50.8.
- `n8n/tarnwick_triage_production.json`: the real flow. It reads the Microsoft 365 mailbox through Graph every 2 minutes, has the AI read each email with the rules as a backup, then creates the lead, replies, posts to Teams, and marks the email as read. A follow-up chaser runs every 30 minutes. Fill in the **Settings** node and add the credentials before switching it on.
- `n8n/code/*.js`: the Code-node logic, kept in normal files so it can be tested. `n8n/build_workflows.py` builds the two JSON files from them.

## Tech

n8n (Schedule, HTTP Request, Code, IF, Switch, Merge and Set nodes), Microsoft Graph API (OAuth2), the OpenAI / Anthropic APIs with JSON output, Microsoft Teams webhooks, and Python 3 with pydantic and pytest.

## Layout

```
triage/config.py      team, routing rules, thresholds, the six quote questions
triage/classifier.py  AI prompt + schema, and the rule-based fallback
triage/pipeline.py    lookup -> route -> lead -> acknowledgement -> alerts
triage/followup.py    chases leads nobody has contacted, plus the daily numbers
data/                 invented sample inbox, job-system customers and estimator call times
out/                  demo.html, triage_log.csv, acknowledgements.txt, leads and follow-ups
tests/                routing, extraction and failure-handling tests
n8n/                  n8n workflows, their Code-node scripts and a cross-check against Python
docs/solution.md      the client-facing plan
```

In production this would run as an Azure Function triggered by Power Automate or Microsoft Graph on the Microsoft 365 mailbox. The mock job system would be replaced by the real API.
