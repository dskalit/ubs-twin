// "Why this range": what drives the spread of a choice, a goal or a comparison, mostly in the twin's own words.
// Short block in the choice, goal and compare sheets; the full sheet opens from there and ends with "Back".
import './insight.css';
import { hooks, runDetailed, openSheet, openChoice, openGoal, openForm, baseEvs, slot, fmt, pc, lab, mOf, say, WAIT } from '../app.js';
import { TPL } from '../presets.js';

const sheet = () => document.getElementById('sheet');
const live = el => sheet().contains(el);              // false once the sheet was closed or replaced: drop late answers
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
const ask = async list => { try { return await runDetailed(list) } catch (e) { console.warn('twin:', e); return null } };
// amounts at the precision of the simulation (contracts/guide/06 rule 4): round to the scale of the standard error
const chf = (v, se) => { const s = se > 0 ? Math.max(10, 10 ** Math.floor(Math.log10(se))) : 100, r = Math.round(v / s) * s;
 return (r < 0 ? 'CHF −' : 'CHF ') + Math.abs(r).toLocaleString('de-CH') };
const signed = n => (n < -.5 ? 'CHF −' : 'CHF +') + fmt(Math.abs(n)).slice(4);
const endOf = b => lab(mOf(b.series.months[b.series.months.length - 1]));

/* ---------- the short block inside a sheet ---------- */
function brief(el, b, open) {
 if (!b) { el.innerHTML = '<h4>Why this range</h4><p class="para">No answer from the twin.</p>'; return }
 const src = ((b.uncertainty_breakdown || {}).sources || [])[0],
  line = (b.text || {}).uncertainty || (src ? `Largest source of uncertainty: ${src.label} (${pc(src.share)}).` : 'The twin gave no breakdown of the spread for this one.');
 el.innerHTML = `<h4>Why this range</h4><p class="para">${line}</p><button class="opt in-open"><b>What drives this range</b><span>Details</span></button>`;
 el.querySelector('.in-open').onclick = open }

hooks.choice.push((el, c, { without, with: w }) => {
 el.innerHTML = `<h4>Why this range</h4><p class="para">${WAIT}</p>`;
 const open = () => openWhy({ lead: `${c.title} · from ${lab(c.start)}`, list: [without, w], i: 1, back: () => openChoice(c.id), salary: { c, from: without.length } });
 ask([without, w]).then(d => { if (live(el)) brief(el, d && d.branches[1], open) }) });

hooks.goal.push((el, g) => {
 el.innerHTML = `<h4>What moves this chance</h4><p class="para">${WAIT}</p>`;
 const list = [baseEvs()];
 ask(list).then(d => { if (!live(el)) return;
  const b = d && d.branches[0];
  if (!b) { el.innerHTML = '<h4>What moves this chance</h4><p class="para">No answer from the twin.</p>'; return }
  const ranges = (b.value_of_information || []).flatMap(x => (x.goal_probability_ranges || []).filter(r => r.goal_id === g.gid)),
   line = ranges.length ? ranges.map(r => rangeLine(r, g.name)).join(' ') : 'For this goal the twin names no piece of information that would narrow its chance on your current path.';
  el.innerHTML = `<h4>What moves this chance</h4><p class="para">${line}</p>${(b.text || {}).uncertainty ? `<p class="para">${b.text.uncertainty}</p>` : ''}
   <button class="opt in-open"><b>What drives this range</b><span>Details</span></button>`;
  el.querySelector('.in-open').onclick = () => openWhy({ lead: `${g.name} · your current path`, list, i: 0, back: () => openGoal(g.id), goal: g }) }) });

hooks.compare.push((el, { now, a, b, ca, cb }) => {
 const ref = now.length ? 'changing nothing' : 'now';
 el.innerHTML = `<h4>Each choice against ${ref}</h4><p class="para">${WAIT}</p>`;
 ask([now, a, b]).then(d => { if (!live(el)) return;
  if (!d) { el.innerHTML = `<h4>Each choice against ${ref}</h4><p class="para">No answer from the twin.</p>`; return }
  const rows = [ca, cb].map((c, k) => { const br = d.branches[k + 1], dl = br && br.summary.delta_vs_baseline;
   if (!dl) return `<div class="outc"><b>${c.title}</b><span>No answer from the twin</span></div>`;
   return `<div class="outc"><b${k ? ' style="color:#E60000"' : ''}>${c.title}</b><span>${pc(dl.p_better_than_baseline)} chance of ending higher</span>
    <span class="in-wide">Typical difference in net worth by ${endOf(br)}: <b style="color:var(--ink)">${signed(dl.net_worth_end_median_difference)}</b>, compared with ${ref}.</span>
    ${(br.text || {}).comparison ? `<span class="in-wide in-say">${br.text.comparison}</span>` : ''}</div>` }).join('');
  el.innerHTML = `<h4>Each choice against ${ref}</h4>${rows}
   ${now.length ? '<p class="note">Your path already holds other choices. These figures compare each choice with changing nothing, not with your path as it is.</p>' : ''}
   ${[ca, cb].map((c, k) => `<button class="opt" data-w="${k}"><b>What drives the range for ${c.title}</b><span>Details</span></button>`).join('')}`;
  el.querySelectorAll('[data-w]').forEach(x => x.onclick = () => { const k = +x.dataset.w, c = [ca, cb][k];
   openWhy({ lead: c.title, list: [now, a, b], i: k + 1, back: () => document.getElementById('cChart').click(), salary: { c, from: baseEvs(slot(c)).length } }) }) }) });

/* ---------- the full sheet ---------- */
function openWhy(o) {
 openSheet(`<h2>What drives <em>this range</em></h2><p class="lead">${o.lead}</p><div class="in-body">${WAIT}</div>
  <div class="btns" style="margin-top:14px"><button class="btn in-back">Back</button></div>`, () => {
  const me = sheet().querySelector('.in-body');
  sheet().querySelector('.in-back').onclick = o.back;
  ask(o.list).then(d => { if (!live(me)) return;
   const b = d && d.branches[o.i];
   if (!b) { me.innerHTML = '<p class="para">No answer from the twin.</p>'; return }
   me.innerHTML = [goalPart(b, o.goal), words(b), endTable(b), spread(b), clearer(b, o), wrong(b), cash(b, d.res)].join('');
   me.querySelectorAll('.in-sal').forEach(x => x.onclick = () => openForm(o.salary.c.cat, o.salary.c.tpl, o.salary.c.id)) }) }) }

// the goal itself, in the wording of the display rules: a chance, and what a typical future looks like at the date
function goalPart(b, g) {
 const r = g && b.summary.goals.find(x => x.goal_id === g.gid);
 if (!r) return '';
 if (!r.in_horizon) return `<h4>${g.name}</h4><p class="para">The date of this goal is after the simulated period, so the twin gives no chance for it.</p>`;
 const q = r.liquid_at_target, gap = r.median_gap_chf, when = lab(mOf(r.target_month));
 return `<h4>${g.name}</h4><p class="para">Chance to ${g.kind === 'spend' ? 'afford' : 'have'} ${fmt(r.target_chf)} by ${when}: <b>${pc(r.probability)}</b>.
  ${gap == null ? '' : ` In a typical future you are ${gap > 0 ? `${fmt(gap)} short` : `about ${fmt(-gap)} above it`} then.`}
  ${q ? ` Cash and investments then: typically ${fmt(q.p50)}, 90% of futures between ${fmt(q.p5)} and ${fmt(q.p95)}.` : ''}
  ${r.month_median_reaches_target ? ` A typical future is at the target from ${lab(mOf(r.month_median_reaches_target))}.` : r.month_median_reaches_target === null ? ' A typical future does not get there within the simulated period.' : ''}</p>` }

// the twin's own sentences, verbatim
function words(b) { const t = b.text || {};
 return `<h4>In the twin’s words</h4>${t.headline ? `<p class="plain">${t.headline}</p>` : ''}
  ${(t.goal_lines || []).map(l => `<p class="para">${l}</p>`).join('')}
  ${(t.conflict_lines || []).map(l => `<p class="plain">${l}</p>`).join('')}
  ${t.comparison ? `<p class="para">${t.comparison}</p>` : ''}` }

function endTable(b) { const s = b.summary, q = s.net_worth_end, r = s.net_worth_end_real, se = s.net_worth_end_mc_se || {};
 const row = (name, sub, k) => `<tr><td><b>${name}</b><span class="dl">${sub}</span></td><td>${chf(q[k], se[k])}</td><td>${chf(r[k], se[k])}</td></tr>`;
 return `<h4>Net worth at the end (${endOf(b)})</h4>
  <table class="sb"><tr><th></th><th>In CHF of then</th><th>In today’s money</th></tr>${row('Typical', 'half of the futures above', 'p50')}${row('Low end', '1 in 20 futures below', 'p5')}${row('High end', '1 in 20 futures above', 'p95')}</table>
  <p class="note">${se.p50 > 0 ? `The typical value is ± ${fmt(se.p50)} from the simulation itself (its standard error); amounts are rounded to that scale.` : 'Amounts are rounded to what the simulation can tell apart.'}</p>` }

function spread(b) { const u = b.uncertainty_breakdown;
 if (!u) return '';
 const on = u.sources.filter(x => x.share > 0), off = u.sources.filter(x => !(x.share > 0));
 return `<h4>What drives the spread</h4>
  <p class="para">Across the simulated futures, net worth at the end varies by about ${fmt(u.total_sd_chf)} (standard deviation). Each source’s share of that spread:</p>
  ${on.map(x => `<div class="in-bar"><div class="in-bt"><span>${cap(x.label)}</span><b>${pc(x.share)}</b></div><div class="in-tr"><i style="width:${Math.max(1, Math.round(x.share * 100))}%"></i></div>
   <small>If this were known exactly, the spread would shrink by about ${fmt(x.sd_reduction_chf)}.</small></div>`).join('')}
  ${off.length ? `<p class="note">No measurable effect: ${off.map(x => x.label).join('; ')}.</p>` : ''}
  ${u.interaction_share >= .005 ? `<p class="note">Sources acting together (interaction): ${pc(u.interaction_share)}.</p>` : ''}` }

function rangeLine(r, goal) {
 return `If your salary lands at the low end (${fmt(r.low_case_salary_chf)} gross a year), your chance for ${goal} is ${pc(r.low_case_probability)}; at the high end (${fmt(r.high_case_salary_chf)}), ${pc(r.high_case_probability)}.` }

function clearer(b, o) { const v = b.value_of_information || [];
 if (!v.length) return '';
 const names = Object.fromEntries(b.summary.goals.map(g => [g.goal_id, g.name])),
  canSalary = o.salary && TPL[o.salary.c.tpl] && 'sal' in TPL[o.salary.c.tpl].f;
 return `<h4>What would make it clearer</h4>` + v.map(x => { const none = !(x.sd_reduction_chf > 0),
   j = (/^known_salary:b\d+e(\d+)$/.exec(x.id) || [])[1],
   mine = canSalary && j != null && +j >= o.salary.from;          // a salary offer for the job of this choice, not for one already on the path
  return `<div class="outc"><b>${x.label}</b><span>${none ? 'no measurable change' : `about ${fmt(x.sd_reduction_chf)} less spread`}</span>
   <span class="in-wide">${x.description}</span>
   ${(x.goal_probability_ranges || []).map(r => `<span class="in-wide in-say">${rangeLine(r, names[r.goal_id] || 'this goal')}</span>`).join('')}
   ${mine ? '<span class="in-wide"><button class="btn wide in-sal" style="margin-top:4px">I have a salary offer</button></span>' : ''}</div>` }).join('') }

const SHOCK = { job_loss: 'you lose your job at some point', high_unexpected_expenses: 'you face many unexpected expenses' };
const num = v => (Math.round(v * 10) / 10).toString().replace('-', '−');
// one driver value in words; units that read badly twice (months, standard deviations) go once at the end of the sentence
const val = (v, u) => u === 'CHF' ? fmt(v) : u === 'share' ? pc(v) : u === 'fraction/year' ? (Math.round(v * 1000) / 10) + '% a year' : num(v);
const unit = u => ['CHF', 'share', 'fraction/year'].includes(u) ? '' : ' ' + u;
const gap = x => Math.abs(x.worst_10_mean - x.other_90_mean) / (Math.max(Math.abs(x.worst_10_mean), Math.abs(x.other_90_mean)) || 1);
function wrong(b) { const sp = b.shock_splits || [],
  dr = (b.worst_decile_drivers || []).filter(x => val(x.worst_10_mean, x.unit) !== val(x.other_90_mean, x.unit)).sort((x, y) => gap(y) - gap(x)).slice(0, 3);   // a gap too small to show is not a driver
 if (!sp.length && !dr.length) return '';
 return `<h4>What could go wrong</h4>
  ${sp.map(x => `<p class="para">In <b>${pc(x.share_of_paths)}</b> of futures ${SHOCK[x.shock] || x.label.toLowerCase()}. Then you typically end with <b>${fmt(x.net_worth_end_median_with)}</b> instead of ${fmt(x.net_worth_end_median_without)}.</p>`).join('')}
  ${dr.length ? `<p class="para">The worst 10% of futures (by net worth at the end) against the other 90%, on average:</p><div class="in-list">${dr.map(x => `<p class="para">${cap(x.label)}: ${val(x.worst_10_mean, x.unit)} against ${val(x.other_90_mean, x.unit)}${unit(x.unit)}.</p>`).join('')}</div>` : ''}` }

function cash(b, res) { const s = b.summary, n = Math.round(s.median_months_cash_negative), cl = s.cash_low,
  limit = (res.warnings || []).find(w => w.branch_id === b.branch_id && w.code === 'CREDIT_LIMIT_REACHED');
 return `<h4>Cash stress</h4>
  <p class="para">In <b>${pc(s.p_cash_negative_ever)}</b> of futures your account goes below zero at some point${n > 0 ? `, typically for ${n} month${n === 1 ? '' : 's'}` : ''}. In a bad case (1 in 20) it dips to <b>${fmt(s.cash_low_p5)}</b>.
  ${cl ? ` The typical account is at its lowest in ${lab(mOf(cl.month))} (${fmt(cl.median_chf)}).` : ''} At the end of the period it is below zero in ${pc(s.p_cash_negative_end)} of futures.</p>
  ${limit ? `<p class="plain">${say(limit)}</p>` : ''}` }
