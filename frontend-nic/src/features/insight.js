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
 // a clash with a goal is the most useful thing the twin says about a choice: show it here, not only in the details
 el.innerHTML = `${conflicts(b)}<h4>Why this range</h4><p class="para">${line}</p><button class="opt in-open"><b>What drives this range</b><span>Details</span></button>`;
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
  // the goal reading first (how far a typical future is from the target); salary ranges only when the twin has them
  const ranges = (b.value_of_information || []).flatMap(x => (x.goal_probability_ranges || []).filter(r => r.goal_id === g.gid)),
   line = [readingLine(b, g), ...ranges.map(r => rangeLine(r, g.name))].filter(Boolean).join(' ');
  el.innerHTML = `${line ? `<h4>What moves this chance</h4><p class="para">${line}</p>` : ''}
   <button class="opt in-open"><b>What drives this chance</b><span>Details</span></button>`;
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
   // one short answer per question; the twin's full sentences repeat what the sheets above already say, so they are left out
   me.innerHTML = [goalPart(b, o.goal), conflicts(b), endLine(b), spread(b), clearer(b, o), wrong(b), cash(b, d.res)].join('');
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

// a clash between this path and a goal, in the twin's words (result 1.3.0 text.conflict_lines)
function conflicts(b) { const l = (b && b.text && b.text.conflict_lines) || [];
 return l.length ? `<h4>Clashes with your goals</h4>${l.map(x => `<p class="plain">${x}</p>`).join('')}` : '' }

// the goal reading in one sentence: how far a typical future is from the target, and when it gets there
function readingLine(b, g) { const r = g && b.summary.goals.find(x => x.goal_id === g.gid);
 if (!r || !r.in_horizon) return '';
 const gap = r.median_gap_chf, m = r.month_median_reaches_target, when = lab(mOf(r.target_month));
 const a = gap == null ? '' : gap > 0 ? `By ${when} a typical future is ${fmt(gap)} short.` : `By ${when} a typical future has about ${fmt(-gap)} more than needed.`;
 const z = m ? ` It reaches the target in ${lab(mOf(m))}.` : m === null && gap > 0 ? ' It doesn’t get there within the simulated period.' : '';
 return a + z }

// net worth at the end in one line, in CHF of then and of today, rounded to what the simulation can tell apart
function endLine(b) { const s = b.summary, q = s.net_worth_end, r = s.net_worth_end_real, se = s.net_worth_end_mc_se || {};
 return `<h4>Net worth by ${endOf(b)}</h4><p class="para">Typically <b>${chf(q.p50, se.p50)}</b> (${chf(r.p50, se.p50)} in today’s money). 90% of futures between ${chf(q.p5, se.p5)} and ${chf(q.p95, se.p95)}.</p>` }

// only the sources that matter: what is known about the spread is said once, in "What would make it clearer"
function spread(b) { const u = b.uncertainty_breakdown;
 if (!u) return '';
 const on = u.sources.filter(x => x.share > 0);
 if (!on.length) return '';
 return `<h4>What drives the spread</h4>
  ${on.map(x => `<div class="in-bar"><div class="in-bt"><span>${cap(x.label)}</span><b>${pc(x.share)}</b></div><div class="in-tr"><i style="width:${Math.max(1, Math.round(x.share * 100))}%"></i></div></div>`).join('')}` }

function rangeLine(r, goal) {
 return `If your salary lands at the low end (${fmt(r.low_case_salary_chf)} gross a year), your chance for ${goal} is ${pc(r.low_case_probability)}; at the high end (${fmt(r.high_case_salary_chf)}), ${pc(r.high_case_probability)}.` }

// what would narrow the range; items with no measurable effect are one short note at the end
function clearer(b, o) { const v = b.value_of_information || [], on = v.filter(x => x.sd_reduction_chf > 0), off = v.filter(x => !(x.sd_reduction_chf > 0));
 if (!v.length) return '';
 const names = Object.fromEntries(b.summary.goals.map(g => [g.goal_id, g.name])),
  canSalary = o.salary && TPL[o.salary.c.tpl] && 'sal' in TPL[o.salary.c.tpl].f;
 return (on.length ? `<h4>What would make it clearer</h4>` : '') + on.map(x => { const j = (/^known_salary:b\d+e(\d+)$/.exec(x.id) || [])[1],
   mine = canSalary && j != null && +j >= o.salary.from;          // a salary offer for the job of this choice, not for one already on the path
  return `<div class="outc"><b>${x.label}</b><span>about ${fmt(x.sd_reduction_chf)} less spread</span>
   ${(x.goal_probability_ranges || []).map(r => `<span class="in-wide in-say">${rangeLine(r, names[r.goal_id] || 'this goal')}</span>`).join('')}
   ${mine ? '<span class="in-wide"><button class="btn wide in-sal" style="margin-top:4px">I have a salary offer</button></span>' : ''}</div>` }).join('')
  + (off.length ? `<p class="note">${off.map(x => x.label).join('; ')}: no measurable change to the range.</p>` : '') }

const SHOCK = { job_loss: 'you lose your job at some point', high_unexpected_expenses: 'you face many unexpected expenses' };
const num = v => (Math.round(v * 10) / 10).toString().replace('-', '−');
// one driver value in words; units that read badly twice (months, standard deviations) go once at the end of the sentence
const val = (v, u) => u === 'CHF' ? fmt(v) : u === 'share' ? pc(v) : u === 'fraction/year' ? (Math.round(v * 1000) / 10) + '% a year' : num(v);
const unit = u => ['CHF', 'share', 'fraction/year'].includes(u) ? '' : ' ' + u;
const gap = x => Math.abs(x.worst_10_mean - x.other_90_mean) / (Math.max(Math.abs(x.worst_10_mean), Math.abs(x.other_90_mean)) || 1);
// shocks, and the one driver that clearly sets the worst 10% apart (a gap under 20% is noise, not a driver)
function wrong(b) { const sp = b.shock_splits || [],
  dr = (b.worst_decile_drivers || []).filter(x => gap(x) > .2).sort((x, y) => gap(y) - gap(x)).slice(0, 1);
 if (!sp.length && !dr.length) return '';
 return `<h4>What could go wrong</h4>
  ${sp.map(x => `<p class="para">In <b>${pc(x.share_of_paths)}</b> of futures ${SHOCK[x.shock] || x.label.toLowerCase()}. Then you typically end with <b>${fmt(x.net_worth_end_median_with)}</b> instead of ${fmt(x.net_worth_end_median_without)}.</p>`).join('')}
  ${dr.map(x => `<p class="para">The worst 10% of futures have in common: ${x.label} (${val(x.worst_10_mean, x.unit)} against ${val(x.other_90_mean, x.unit)}${unit(x.unit)} in the others).</p>`).join('')}
  ${sp.some(x => x.shock === 'job_loss') ? '<p class="note">The job-loss risk is an upper bound: it counts every new registration at the unemployment office.</p>' : ''}` }

// cash stress: "ever below zero" says nothing when (almost) every future starts in overdraft, so it is shown only when it varies
function cash(b, res) { const s = b.summary, pe = s.p_cash_negative_ever, n = Math.round(s.median_months_cash_negative),
  limit = (res.warnings || []).find(w => w.branch_id === b.branch_id && w.code === 'CREDIT_LIMIT_REACHED');
 const ever = pe > .01 && pe < .99 ? `In <b>${pc(pe)}</b> of futures your account goes below zero at some point${n > 0 ? `, typically for ${n} month${n === 1 ? '' : 's'}` : ''}. ` : '';
 return `<h4>Cash stress</h4>
  <p class="para">${ever}In a bad case (1 in 20) it dips to <b>${fmt(s.cash_low_p5)}</b>. By the end it is still below zero in ${pc(s.p_cash_negative_end)} of futures.</p>
  ${limit ? `<p class="plain">${say(limit)}</p>` : ''}` }
