// Runs the n8n Code-node logic on the sample inbox and checks every decision
// matches the Python prototype's output (out/results.json). Run after
// `python run_demo.py`:   node n8n/tests/check_against_python.js
const fs = require('fs'), path = require('path');
const root = path.join(__dirname, '..', '..');
const load = f => { const m = { exports: {} };
  new Function('module', '$input', fs.readFileSync(path.join(root, 'n8n/code', f), 'utf8'))(m, undefined);
  return m.exports; };
const { classify } = load('rules_classifier.js');
const { processItem } = load('route_and_reply.js');
const inbox = JSON.parse(fs.readFileSync(path.join(root, 'data/sample_inbox.json')));
const py = Object.fromEntries(JSON.parse(fs.readFileSync(path.join(root, 'out/results.json'))).map(r => [r.email_id, r]));
let fails = 0, checked = 0;
for (const email of inbox) {
  const p = py[email.id];
  if (p.category === 'lead_update') continue;   // handled by the "is it a reply?" node, not these two
  const out = processItem({ ...email, lead_ref: p.lead_id }, classify(email));
  const checks = [['category', out.category, p.category], ['owner', out.owner, p.owner],
                  ['reason', out.reason, p.reason], ['ack body', out.ack?.body ?? null, p.ack?.body ?? null],
                  ['ack to', out.ack?.to ?? null, p.ack_to ?? null]];
  for (const [name, js, pyv] of checks) {
    checked++;
    if (js !== pyv) { fails++; console.log(`MISMATCH ${email.id} ${name}\n  js: ${js}\n  py: ${pyv}`); }
  }
  console.log(`${email.id}  ${out.category.padEnd(19)} -> ${out.owner_name}`);
}
console.log(fails ? `\n${fails} mismatches` : `\nAll ${checked} checks match the Python prototype`);
process.exit(fails ? 1 : 0);
