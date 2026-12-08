# Tarnwick Climate Services: getting every enquiry answered within the hour

**Prepared by:** Sai Kiran Reddy Pullamgari  
**Client contact:** Callum Hughes, Sales Director (fictional client, used as a case study)

---

## 1. What I heard

- Enquiries come in three ways: the shared sales mailbox, the website form (which emails that same mailbox) and phone messages that reception types up and drops into it. **So everything ends up in one Microsoft 365 mailbox.** That helps, because there's one place to watch.
- About **60 emails a day** arrive, but only **8–10 are real new enquiries** (around 45 a week). The rest are supplier marketing, existing customers chasing service visits, tender alerts and job applicants.
- At the moment a reply takes **2–3 days**, and some enquiries never get one. Last month a **£40,000 job was lost** because an email sat unread for six days.
- Callum wants every genuine enquiry **acknowledged within the hour** and in front of the right person:
    - **Dana Whitlock**: air conditioning
    - **Marek Zielinski**: ventilation, heating, and larger design and build
    - **Jo Parfitt**: anything likely to be under £5,000
    - **Service desk**: existing customers asking about servicing or repairs
- Estimators usually have to go back to the customer for the site address, premises type, current installation, photos, timescale, and whether a site visit is possible.
- The job management system can **read customers and sites and create leads**.

The estimators aren't failing. They're out on site, and they're being asked to sort a busy mailbox between visits. The aim is to take the sorting off them completely.

## 2. What I'd build

A small automation that watches the sales mailbox and handles every email within a couple of minutes:

```
 New email in sales@ mailbox
          │
          ▼
 1. Read & classify (AI) ── enquiry / service / tender / supplier / applicant / unsure
          │
          ▼
 2. Check job system ────── existing customer? which site?
          │
          ▼
 3. Route ───────────────── Dana / Marek / Jo / service desk / Callum's digest / archive
          │
          ├─► 4. Create a lead in the job system (with everything already extracted)
          ├─► 5. Email the customer: "we've got it, X is looking after it, ref L-1234"
          │       and ask for any of the six missing details in the same email
          ├─► 6. Teams + email alert to the estimator with a 3-line summary
          └─► 7. Follow-up check every 30 min: no contact after 4h → reminder,
                  after 24h → Callum is told
```

**Things that make it safe to switch on:**

- **If it's unsure, a person decides.** Anything below 70% confidence goes into a "Needs a human" folder for the office team, and is still acknowledged within the hour.
- **Nothing is deleted.** Emails are only moved into folders, so anyone can open the mailbox and see exactly what happened.
- **The AI never makes up details.** It only extracts what the customer actually wrote. If a phone message has no email address, the estimator gets a "call back within the hour" alert instead of an auto-reply.
- **If the AI service is down,** a simpler keyword rule-set takes over and marks everything for review. No email is ever dropped.
- **Customer replies don't become new leads.** If Priya replies to her acknowledgement with photos, the reply is added to her existing lead and Dana is told. It isn't treated as a second enquiry.
- **The follow-up check is what would have saved the £40k job.** Sending an acknowledgement isn't enough if nobody then calls the customer. Every lead has a clock on it. After 4 hours with no contact the estimator gets a reminder, and after 24 hours Callum is told.
- **Existing customers chasing a service visit** go straight to the service desk with their customer record attached. They stop clogging up the estimators' view.

## 3. What the customer gets

Here's the automatic reply Priya got in the demo, two minutes after she emailed:

> Hi Priya,
>
> Thanks for getting in touch with Tarnwick Climate Services. We've got your enquiry and Dana Whitlock will be looking after it. Dana will call or email you within one working day.
>
> So we can give you an accurate price, it would help if you could reply with:
>
> - What is installed at the moment, if anything
> - A few photos of the area and any existing equipment
>
> If you don't have all of that to hand, don't worry. We can pick it up when we speak.
>
> Your reference is L-2601.

It only asks for the details that are actually missing. In the demo, Priya replied with photos 2.5 hours later, and they went straight onto her lead before Dana had even called.

## 4. Proof it works (prototype)

I built a working prototype in Python and ran it on a morning's sample inbox of 12 emails, written to match the real mix. There's a clickable version in `out/demo.html`.

| Time | Email | Sent to | Why |
|---|---|---|---|
| 07:42 | Dental surgery, air con in 4 rooms and reception | **Dana** | Air conditioning, about £15k |
| 07:55 | Joinery workshop, extraction not coping (website form) | **Marek** | Ventilation. Already a customer, so the lead is linked to their record |
| 08:03 | Supplier "Winter sale" | Suppliers folder | Marketing |
| 08:10 | Phone message, school trust boiler replacement | **Marek** | Heating, large job, high priority. No email address, so Marek is told to call back |
| 08:21 | "Annual service still waiting" | Service desk | Existing customer |
| 08:40 | Tender portal alert | Callum's Friday digest | Tender |
| 09:02 | Apprentice CV | Office team | Applicant |
| 09:15 | Café, single wall unit, "rough price" | **Jo** | Likely under £5k |
| 09:30 | 2,400 m² office design and build, Sheffield | **Marek** | Design and build, high priority, Callum copied in |
| 09:48 | Phone message, car dealer's server room overheating | Service desk | Matched to the existing customer by phone number |
| 10:12 | Priya replies with 3 photos | **Dana** (added to lead L-2601) | Reply to an existing lead, not a new one |
| 10:30 | "Do you cover Scarborough?" | Needs a human | Too vague to act on automatically |

**Result:**

- 5 genuine enquiries, 5 leads created.
- 4 acknowledged by email within 2 minutes. The fifth came by phone with no email address, so it became a call-back alert.
- 6 of the 12 emails never reached an estimator.
- At 09:00 the next morning, the follow-up check found one lead nobody had contacted after 25 hours and told Callum. It also sent Marek a reminder about another lead.

**Two bugs testing caught:** an early version of the keyword rules filed the car dealer's breakdown as marketing, because "Car **Sales**" contains the word "sale". That's why production should use an AI model that reads for meaning, with the keyword rules only as a backup. Running the workflow in n8n caught a second one: website-form email addresses were being cut off at the first dot ("tom@bradleyjoinery"), so the reply would have bounced. Both are fixed, and each has its own test. There are 18 tests in all, covering routing, phone messages, replies to existing leads, the AI service failing and the follow-up timings.

## 5. How I'd build it for real

I've built it two ways, with the same rules in both:

- **n8n workflows** (`n8n/`), which is how I'd ship it for Tarnwick. The demo workflow runs the same 12 emails offline in n8n with no setup. I've run it in n8n 2.50.8 and its results match the Python version exactly (55 automated checks). The production workflow reads the Microsoft 365 mailbox through Microsoft Graph every 2 minutes, asks an AI model to read each email (falling back to the rules if the AI fails), creates the lead, sends the reply, posts to Teams, and runs the follow-up chaser every 30 minutes.
- **A Python prototype**, which is what the tests run against.

Tarnwick already runs on Microsoft 365, so I'd stay inside it:

- **Trigger:** n8n checks the sales mailbox through Microsoft Graph every 2 minutes. A Graph webhook could make it instant.
- **Brain:** an AI model with a fixed prompt that returns structured JSON. Tarnwick's routing rules live in one Code node and one config file.
- **Actions:** Graph API to move, reply and forward; the job management system's API to look up customers and create leads; Teams for alerts.
- **Rules live in one place.** If Callum hires a third estimator or changes the £5k threshold, it's a one-line change.
- **Running cost:** about 60 short emails a day through an AI model. My rough estimate is a few pounds a month on top of their existing Microsoft 365 licences.

## 6. How I'd roll it out

1. **Week 1, shadow mode.** It classifies and logs everything but sends nothing. Each day Callum or the office checks the log against what they'd have done, and we tune the rules.
2. **Week 2, internal only.** It routes, creates leads and sends Teams alerts, but customer replies are held for a quick one-click approval.
3. **Week 3 onwards, live.** Customer acknowledgements go out automatically. Callum gets a short Monday summary: number of enquiries, average time to acknowledge, time to first estimator contact, and anything that went past the deadline.

**How we'd know it worked:** 100% of genuine enquiries acknowledged within 60 minutes, and none left without an owner. Over time, we'd also look at the share of enquiries that come back with the extra details before the first call.

## 7. Assumptions I made

- The job management system's "connection" is a REST API that can search customers by email domain or phone and create a lead. I mocked it in the prototype.
- "Contact within one working day" for estimators, and the 4-hour reminder, are my suggestions. Callum only gave the one-hour target for the acknowledgement.
- Job values are rough guesses made from the wording, and they're only used for routing to Jo. They're never shown to the customer.
- Phone messages from reception follow a loose "Caller / number / message" format.
- The follow-up check counts plain hours, not working hours. The real version would skip evenings and weekends.
- All sample emails and customers are invented.

## 8. Questions I'd take back to Callum

1. Who covers Dana's or Marek's enquiries when they're on holiday? Should those go to the other estimator, or to Callum?
2. Is there anyone in the office who could own the "Needs a human" folder each day?
3. Should tender alerts be filtered by region or type of work, or are they all worth a look?
4. Are there key customers or contractors who should always go straight to Callum?

---

*Everything is in `tarnwick-triage.zip`. For the Python version, run `python run_demo.py` and open `out/demo.html`. For n8n, import `n8n/tarnwick_triage_demo.json` and click Execute. Neither needs an API key. There's also a 2-minute walkthrough video.*
