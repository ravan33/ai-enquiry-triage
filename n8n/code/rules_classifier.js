// n8n Code node: "Rules classifier (backup)"
// Mode: Run Once for All Items
// Used in two places: the offline demo workflow, and as the fallback when the AI
// call fails. Gives the same shape of answer as the AI, so everything after it
// doesn't care which one ran. Anything it's unsure of goes to a person anyway.

const field = (body, label) => {
  // stop at a new line or a full stop followed by a space - not the dots in an email address
  const m = body.match(new RegExp(`\\b${label}:\\s*(.+?)(?=\\.\\s|\\.$|\\n|$)`, 'i'));
  return m ? m[1].trim() : null;
};

function classify(email) {
  const subj = email.subject, body = email.body;
  const text = `${subj}\n${body}`.toLowerCase();
  const sender = email.from_email.toLowerCase();
  const has = (...words) => words.some(w => text.includes(w));

  // contact details first - the service desk needs them too
  const ex = { contact_name: field(body, 'Name') || field(body, 'Caller'), company: field(body, 'Company'),
               email: field(body, 'Email') || (sender.includes('tarnwick') ? null : email.from_email),
               phone: null, site_address: null, premises_type: null, current_installation: null,
               photos: false, timescale: null, site_visit: null };
  if (ex.contact_name && !ex.company && ex.contact_name.includes(' from ')) {
    [ex.contact_name, ex.company] = ex.contact_name.split(' from ').map(s => s.trim());
  }
  if (!ex.contact_name && !sender.includes('tarnwick')) ex.contact_name = email.from_name;
  if (ex.contact_name && ex.contact_name.includes(',')) {
    const [n, rest] = ex.contact_name.split(/,(.*)/s).map(s => s.trim());
    ex.contact_name = n;
    ex.company = ex.company || rest.replace(/^(facilities( manager)?|manager|from)\s+(at\s+)?/i, '');
  }
  const phone = body.match(/(07\d{3}\s?\d{6}|0\d{3,4}\s?\d{3}\s?\d{3,4})/);
  ex.phone = phone ? phone[0] : null;
  const full = body.match(/([A-Z][\w ,]{3,60}?,?\s*)?\b[A-Z]{1,2}\d{1,2}\s?\d[A-Z]{2}\b/);
  if (full) ex.site_address = full[0].replace(/^[ ,]+|[ ,]+$/g, '');
  const partial = body.match(/\b(LS|BD|HG|HX|HD|WF|S|YO|DN|HU)\d{1,2}\b/);
  for (const town of ['leeds', 'wakefield', 'ilkley', 'sheffield', 'harrogate', 'york', 'bradford']) {
    if (!ex.site_address && text.includes(town)) {
      ex.site_address = `${partial ? partial[0] + ' ' : ''}${town[0].toUpperCase() + town.slice(1)} (partial)`;
      break;
    }
  }
  ex.premises_type = ['dental surgery', 'surgery', 'office', 'workshop', 'cafe', 'school', 'academy', 'warehouse', 'shop']
    .find(p => text.includes(p)) || null;
  if (has('existing', 'current', "isn't coping", 'replace')) ex.current_installation = 'Mentioned (see message)';
  ex.timescale = ['before we open in march', 'new year', 'before summer', 'april', 'summer'].find(t => text.includes(t)) || null;
  if (has('come and look', 'site visit')) ex.site_visit = 'Requested';

  const d = (category, confidence, reasoning, extra = {}) =>
    ({ category, confidence, reasoning, work_type: 'unknown', estimated_value_gbp: null, urgency: 'normal',
       summary: subj, extracted: ex, source: 'rules', ...extra });

  if (text.includes('tender') && has('alert', 'opportunity') && text.includes('published'))
    return d('tender_alert', 0.95, 'Automated tender portal alert');
  if (has('service was due', 'still waiting', 'engineer is booked', 'not cooling', 'broken', 'breakdown', 'fault', 'overheating'))
    return d('service_request', 0.8, 'Chasing a visit or reporting a fault',
             { urgency: has('overheating', 'not cooling', 'server') ? 'high' : 'normal' });
  if (has('unsubscribe', 'use code') || /\b(\d+% off|winter sale|sale:)/.test(text))
    return d('supplier_marketing', 0.9, 'Marketing language and an unsubscribe link');
  if (has(' cv', 'apprenticeship', 'job application', 'vacancy'))
    return d('job_applicant', 0.9, 'Mentions a CV or apprenticeship');

  const ac = has('air con', 'air-con', 'cooling', 'wall unit', 'split', 'hot in summer');
  const vent = has('ventilation', 'extraction', 'heat recovery');
  const heat = has('boiler', 'heating');
  const dnb = has('design and build', 'fit out');
  const work = dnb ? 'design_and_build' : (ac + vent + heat > 1) ? 'mixed'
    : ac ? 'air_conditioning' : vent ? 'ventilation' : heat ? 'heating' : 'unknown';

  let value = 8000;
  if (dnb || has('sq m', '3-storey')) value = 250000;
  else if (has('big site', 'two commercial boilers')) value = 60000;
  else if (has('single wall unit', 'small cafe', 'rough price')) value = 2500;
  else if (/\b[2-9] (treatment )?rooms\b|\b\d+ treatment rooms\b/.test(text)) value = 15000;

  if (work === 'unknown') return d('other', 0.4, 'Could not tell what this is');
  const summary = body.split('Message:').pop().trim().split('.')[0].slice(0, 140);
  return d('new_enquiry', (ex.phone || ex.email) ? 0.85 : 0.65, 'Customer asking about new work',
           { work_type: work, estimated_value_gbp: value, urgency: value >= 50000 ? 'high' : 'normal', summary });
}

if (typeof $input !== 'undefined') {
  return $input.all().map(item => ({ json: { email: item.json.email, decision: classify(item.json.email) } }));
}
module.exports = { classify };
