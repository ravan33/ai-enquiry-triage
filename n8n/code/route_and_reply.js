// n8n Code node: "Route + write reply"
// Mode: Run Once for Each Item
// Input:  the email ($json.email) and the AI's decision ($json.decision)
// Output: who it goes to, why, and the acknowledgement email (if one is needed)

const TEAM = {
  dana:  { name: 'Dana Whitlock',   email: 'dana.whitlock@tarnwick-climate.co.uk' },
  marek: { name: 'Marek Zielinski', email: 'marek.zielinski@tarnwick-climate.co.uk' },
  jo:    { name: 'Jo Parfitt',      email: 'jo.parfitt@tarnwick-climate.co.uk' },
  service_desk:  { name: 'Service Desk', email: 'service@tarnwick-climate.co.uk' },
  callum_digest: { name: "Callum's tender digest" },
  archive: { name: 'Suppliers folder' },
  office:  { name: 'Office team', email: 'office@tarnwick-climate.co.uk' },
  review:  { name: 'Needs a human', email: 'office@tarnwick-climate.co.uk' },
};
const SMALL_WORKS = 5000;
const MIN_CONFIDENCE = 0.7;
const QUOTE_QUESTIONS = {
  site_address: 'The site address (including postcode)',
  premises_type: 'What type of premises it is (office, retail, school, industrial, etc.)',
  current_installation: 'What is installed at the moment, if anything',
  photos: 'A few photos of the area and any existing equipment',
  timescale: 'When you would like the work done',
  site_visit: 'Whether a site visit is possible, and any access times',
};

function route(d) {
  if (d.confidence < MIN_CONFIDENCE)
    return ['review', `Not confident enough (${Math.round(d.confidence * 100)}%), so a person checks it`];
  const simple = {
    service_request: ['service_desk', 'Existing customer asking about a service or repair'],
    tender_alert: ['callum_digest', "Tender alert, goes into Callum's Friday digest"],
    supplier_marketing: ['archive', 'Supplier marketing, filed away'],
    job_applicant: ['office', 'Job applicant, passed to the office team'],
    other: ['review', "Not sure what this is, so a person checks it"],
  };
  if (simple[d.category]) return simple[d.category];
  const value = d.estimated_value_gbp || 0;
  if (value > 0 && value < SMALL_WORKS)
    return ['jo', `Looks like a small job (about £${value.toLocaleString('en-GB')}), so it goes to small works`];
  if (d.work_type === 'air_conditioning') return ['dana', 'Air conditioning work'];
  if (['ventilation', 'heating', 'design_and_build', 'mixed'].includes(d.work_type)) {
    const label = { design_and_build: 'Design and build', mixed: 'Mixed HVAC work' }[d.work_type]
      || d.work_type[0].toUpperCase() + d.work_type.slice(1);
    return ['marek', `${label} work`];
  }
  return ['review', "New enquiry, but the type of work isn't clear"];
}

function missingInfo(ex) {
  return Object.entries(QUOTE_QUESTIONS)
    .filter(([k]) => !ex[k] || (typeof ex[k] === 'string' && ex[k].includes('(partial)')))
    .map(([, q]) => q);
}

function acknowledgement(d, ownerKey, leadRef) {
  const ex = d.extracted || {};
  const owner = TEAM[ownerKey].name;
  const first = ex.contact_name ? ex.contact_name.split(' ')[0] : 'there';
  const asks = missingInfo(ex);
  let body = `Hi ${first},\n\nThanks for getting in touch with Tarnwick Climate Services. We've got your enquiry and ${owner} will be looking after it. ${owner.split(' ')[0]} will call or email you within one working day.`;
  if (asks.length) {
    body += `\n\nSo we can give you an accurate price, it would help if you could reply with:\n${asks.map(a => `  - ${a}`).join('\n')}`;
    body += "\n\nIf you don't have all of that to hand, don't worry. We can pick it up when we speak.";
  }
  body += `\n\nYour reference is ${leadRef}.\n\nBest wishes,\nThe sales team\nTarnwick Climate Services\n0113 000 0000`;
  return { to: ex.email, subject: `We've received your enquiry (${leadRef})`, body, missing: asks };
}

function processItem(email, decision) {
  const [owner, reason] = route(decision);
  const out = { email_id: email.id, subject: email.subject, category: decision.category,
                confidence: decision.confidence, owner, owner_name: TEAM[owner].name,
                owner_email: TEAM[owner].email || null, reason, is_lead: false };
  if (['dana', 'marek', 'jo'].includes(owner)) {
    // Lead ref is a placeholder until the job system returns the real one
    const ref = email.lead_ref || 'L-PENDING';
    out.is_lead = true;
    out.urgency = decision.urgency || 'normal';
    out.lead = { contact: decision.extracted?.contact_name, company: decision.extracted?.company,
                 email: decision.extracted?.email, phone: decision.extracted?.phone,
                 site: decision.extracted?.site_address, work_type: decision.work_type,
                 est_value: decision.estimated_value_gbp, owner: TEAM[owner].name,
                 summary: decision.summary };
    if (decision.extracted?.email) out.ack = acknowledgement(decision, owner, ref);
    else out.callback = `No email address - ${TEAM[owner].name.split(' ')[0]} to phone ${decision.extracted?.phone || 'the caller'} back within the hour`;
  }
  return out;
}

// ---- n8n entry point (ignored when this file is required by the tests) ----
if (typeof $input !== 'undefined') {
  return $input.all().map(item => ({ json: processItem(item.json.email, item.json.decision) }));
}
module.exports = { route, missingInfo, acknowledgement, processItem };
