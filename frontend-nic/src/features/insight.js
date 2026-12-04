// The Range view: what drives the spread of net worth, what would make it clearer, what could go wrong, and the goals.
// One answer per question, each number once, the rest under a fold (plan 11 R3, R5, R7). The cards no longer carry
// blocks of this feature; the goal readings come from readings.js.
import './insight.css';
import { hooks, runDetailed, evOf, fmt, pc, kf, lab, mOf, say, WAIT, chart, mapBranch, N } from '../app.js';
import { esc, fold, bindFolds, goalsSection, catchUp } from './readings.js';

const ask = async (list, o) => { try { return await runDetailed(list, o) } catch (e) { console.warn('twin:', e); return null } };
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
// amounts at the precision of the simulation (contracts/guide/06 rule 4): round to the scale of the standard error
const chf = (v, se) => { const s = se > 0 ? Math.max(10, 10 ** Math.floor(Math.log10(se))) : 100, r = Math.round(v / s) * s;
 return (r < 0 ? 'CHF −' : 'CHF ') + Math.abs(r).toLocaleString('de-CH') };
const endOf = b => lab(mOf(b.series.months[b.series.months.length - 1]));
const none = '<p class="para">No answer from the twin.</p>';

/* ---------- net worth at the end: typical, 90% range, break-even ---------- */
function endTable(scn, d) {
 const rows = d.branches.map((b, i) => { const s = b.summary, q = s.net_worth_end, se = s.net_worth_end_mc_se || {};
  return `<tr><td><b>${esc(scn.labels[i])}</b></td><td><b>${chf(q.p50, se.p50)}</b><span class="dl">${kf(q.p5)} to ${kf(q.p95)}</span></td></tr>` }).join('');
 const ref = (scn.kind === 'choice' || scn.kind === 'set') && scn.on ? `your path ${scn.kind === 'set' ? 'without them' : 'without it'}` : 'your path as it is',
  be = scn.kind === 'now' ? '' : d.branches.slice(1).map((b, i) => catchUp(b, esc(scn.labels[i + 1]), ref, '')).filter(Boolean).map(t => `<p class="para">${t}</p>`).join('');
 const fig = scn.kind === 'now' ? '' : `<div class="legend"><span><i style="border-color:#9b9b9b;border-top-style:dashed"></i>${esc(scn.labels[0])}</span>${scn.labels.slice(1).map((l, i) => `<span><i style="border-color:${['#111', '#E60000', '#6b6b6b'][i] || '#111'}"></i>${esc(l)}</span>`).join('')}<span><i class="bd"></i>90% of futures</span></div>
  <div class="fig"><svg id="rgc" viewBox="0 0 330 150"></svg></div><div class="readout" id="rgr"></div>`;
 return `<h4>Net worth by ${endOf(d.branches[0])}</h4><table class="sb"><tr><th></th><th>Typical, and 90% of futures in between</th></tr>${rows}</table>${fig}${be}` }

// the typical path without (grey, dashed) and each choice with its 90% band, as the choice card used to show
function drawRange(el, scn, d) {
 const svg = el.querySelector('#rgc'); if (!svg) return;
 const q = d.branches.map(b => mapBranch(b, d.res));
 if (q.some(x => !x)) { svg.closest('.fig').remove(); return }
 const flat = x => ({ q10: x.q50, q25: x.q50, q50: x.q50, q75: x.q50, q90: x.q50 }),
  ser = [{ q: flat(q[0].nw), col: '#9b9b9b', dash: '4 3', name: scn.labels[0], thin: true }, ...q.slice(1).map((x, i) => ({ q: x.nw, col: ['#111', '#E60000', '#6b6b6b'][i] || '#111', name: scn.labels[i + 1] }))],
  marks = scn.kind === 'choice' ? [{ m: scn.c.start, label: 'Starts', s: 1, col: '#111' }] : scn.kind === 'set' ? scn.cs.map((c, i) => ({ m: c.start, label: c.title.length > 18 ? c.title.slice(0, 17) + '…' : c.title, col: '#111', row: i % 3 })) : [];
 chart(svg, ser, [], { band: true, ro: el.querySelector('#rgr'), roStart: N - 1, last: N - 1, marks }) }

/* ---------- what drives the spread ---------- */
function spread(b) { const on = ((b.uncertainty_breakdown || {}).sources || []).filter(x => x.share > 0).slice(0, 4);
 if (!on.length) return '';
 return `<h4>What drives the spread</h4>${on.map(x => `<div class="in-bar"><div class="in-bt"><span>${cap(x.label)}</span><b>${pc(x.share)}</b></div><div class="in-tr"><i style="width:${Math.max(1, Math.round(x.share * 100))}%"></i></div></div>`).join('')}` }

/* ---------- what would make it clearer ---------- */
function rangeLine(r, goal) {
 return `If your salary lands at the low end (${fmt(r.low_case_salary_chf)} gross a year), your chance for ${esc(goal)} is ${pc(r.low_case_probability)}; at the high end (${fmt(r.high_case_salary_chf)}), ${pc(r.high_case_probability)}.` }
function clearer(b) { const v = b.value_of_information || [], on = v.filter(x => x.sd_reduction_chf > 0), off = v.filter(x => !(x.sd_reduction_chf > 0));
 const names = Object.fromEntries(b.summary.goals.map(g => [g.goal_id, g.name])), shown = on.slice(0, 2), rest = on.slice(2),
  ranges = on.flatMap(x => (x.goal_probability_ranges || []).map(r => `<p class="para">${rangeLine(r, names[r.goal_id] || 'this goal')}</p>`)),
  more = ranges.join('') + rest.map(x => `<p class="para">${esc(x.label)}: about ${fmt(x.sd_reduction_chf)} less spread.</p>`).join('')
   + (off.length ? `<p class="note">${off.map(x => esc(x.label)).join('; ')}: no measurable change to the range.</p>` : '');
 return `<h4>What would make it clearer</h4>`
  + (shown.length ? shown.map(x => `<div class="outc"><b>${esc(x.label)}</b><span>about ${fmt(x.sd_reduction_chf)} less spread</span></div>`).join('') : '<p class="para">The twin sees nothing to learn that would measurably narrow the range.</p>')
  + `<div id="in-offer"></div>` + fold('More on what would help', more) }

/* ---------- what could go wrong ---------- */
const num = v => (Math.round(v * 10) / 10).toString().replace('-', '−');
// one driver value in words; units that read badly twice (months, standard deviations) go once at the end of the sentence
const val = (v, u) => u === 'CHF' ? fmt(v) : u === 'share' ? pc(v) : u === 'fraction/year' ? (Math.round(v * 1000) / 10) + '% a year' : num(v);
const unit = u => ['CHF', 'share', 'fraction/year'].includes(u) ? '' : ' ' + u;
const gap = x => Math.abs(x.worst_10_mean - x.other_90_mean) / (Math.max(Math.abs(x.worst_10_mean), Math.abs(x.other_90_mean)) || 1);
// shocks, and the one driver that clearly sets the worst 10% apart (a gap under 20% is noise, not a driver)
function wrong(b) { const sp = b.shock_splits || [], dr = (b.worst_decile_drivers || []).filter(x => gap(x) > .2).sort((x, y) => gap(y) - gap(x)).slice(0, 1);
 if (!sp.length && !dr.length) return '';
 const shock = x => `<div class="outc"><b>${esc(x.label)}</b><span>${pc(x.share_of_paths)} of futures</span><span class="in-wide">Typically ${fmt(x.net_worth_end_median_with)} instead of ${fmt(x.net_worth_end_median_without)}</span></div>`;
 return `<h4>What could go wrong</h4>${sp.map(shock).join('')}
  ${dr.map(x => `<p class="para">The worst 10% of futures have in common: ${esc(x.label.replace(/\s*\(.*?\)/, ''))} (${val(x.worst_10_mean, x.unit)} against ${val(x.other_90_mean, x.unit)}${unit(x.unit)} in the others).</p>`).join('')}
`}

// in today's money, and cash stress: "ever below zero" says nothing when (almost) every future starts in overdraft
function more(b, res) { const s = b.summary, r = s.net_worth_end_real, se = s.net_worth_end_mc_se || {}, pe = s.p_cash_negative_ever, n = Math.round(s.median_months_cash_negative),
  limit = (res.warnings || []).find(w => w.branch_id === b.branch_id && w.code === 'CREDIT_LIMIT_REACHED');
 const ever = pe > .01 && pe < .99 ? `In <b>${pc(pe)}</b> of futures your account goes below zero at some point${n > 0 ? `, typically for ${n} month${n === 1 ? '' : 's'}` : ''}. ` : '';
 return fold('More detail', `<p class="para">Typical net worth in today’s money: <b>${chf(r.p50, se.p50)}</b>.</p>
  <p class="para">${ever}In a bad case (1 in 20) cash dips to <b>${fmt(s.cash_low_p5)}</b>. By the end it is still below zero in ${pc(s.p_cash_negative_end)} of futures.</p>
  ${(b.shock_splits || []).some(x => x.shock === 'job_loss') ? '<p class="note">The job-loss risk is an upper bound: it counts every new registration at the unemployment office.</p>' : ''}
  ${limit ? `<p class="plain">${say(limit)}</p>` : ''}`) }

/* ---------- R7: a salary offer, the range before and after ---------- */
// the twin's job event takes the gross yearly salary of an offer (known_gross_annual_salary_chf, via the choice's "sal" field)
const bars = rows => { const lo = Math.min(...rows.map(r => r.q.p5)), hi = Math.max(...rows.map(r => r.q.p95)), x = v => ((v - lo) / (hi - lo || 1) * 100);
 return rows.map(r => `<div class="in-rg"><div class="in-bt"><span>${esc(r.name)}</span><b>${chf(r.q.p50, r.se.p50)}</b></div>
  <div class="in-tr in-rt"><i style="left:${x(r.q.p5).toFixed(1)}%;width:${(x(r.q.p95) - x(r.q.p5)).toFixed(1)}%"></i><u style="left:${x(r.q.p50).toFixed(1)}%"></u></div>
  <div class="in-re"><span>${kf(r.q.p5)}</span><span>${kf(r.q.p95)}</span></div></div>`).join('') };

function offerForm(el, scn) {
 const c = scn.c, box = el.querySelector('#in-offer');
 if (!box || scn.kind !== 'choice' || c.tpl !== 'job') return;
 box.innerHTML = `<div class="in-off"><label for="inSal">I have an offer</label><div class="in-row"><input id="inSal" type="number" min="0" step="1000" inputmode="numeric" placeholder="CHF a year" value="${c.f.sal || ''}"><button class="btn" id="inGo">Show the range</button></div><div id="inOut"></div></div>`;
 const out = box.querySelector('#inOut'), go = async () => {
  const sal = Math.round(parseFloat(box.querySelector('#inSal').value));
  if (!(sal > 0)) { out.innerHTML = '<p class="note">Enter the gross salary of the offer, per year.</p>'; return }
  out.innerHTML = WAIT;
  const mk = v => [...scn.lists[0], ...evOf({ ...c, f: { ...c.f, sal: v } })],
   d = await ask([mk(0), mk(sal)]);
  if (!el.isConnected) return;
  const [a, b] = d ? d.branches : [];
  if (!a || !b) { out.innerHTML = none; return }
  const row = (name, x) => ({ name, q: x.summary.net_worth_end, se: x.summary.net_worth_end_mc_se || {} }),
   A = row('Before: the twin’s typical pay', a), B = row(`After: your offer of ${fmt(sal)} a year`, b), w = r => r.q.p95 - r.q.p5, dw = w(B) - w(A);
  out.innerHTML = `<h4>Net worth by ${endOf(a)}, 90% of futures</h4>${bars([A, B])}
   <p class="para">With the offer known the range ${dw < 0 ? 'narrows' : 'widens'} by ${fmt(Math.abs(dw))} and the typical value moves ${fmt(Math.abs(B.q.p50 - A.q.p50))} ${B.q.p50 >= A.q.p50 ? 'up' : 'down'}.</p>` };
 box.querySelector('#inGo').onclick = go;
 box.querySelector('#inSal').onkeydown = e => { if (e.key === 'Enter') go() };
 if (c.f.sal > 0) go() }

/* ---------- the view ---------- */
hooks.views.range = { title: 'What drives the range', lead: 'Why net worth could end anywhere in a range.',
 async render(el, scn) {
  el.innerHTML = `<p class="para">${WAIT}</p>`;
  const two = scn.kind === 'compare' || scn.kind === 'each', alts = scn.alts || [scn.ca, scn.cb],
   [d, d2] = await Promise.all([ask(scn.lists), scn.kind === 'compare' ? ask(scn.lists, { compareTo: 1 }) : null]);
  if (!el.isConnected) return;
  if (!d || !d.branches.every(Boolean)) { el.innerHTML = none; return }
  let pick = scn.kind === 'now' ? 0 : 1;
  const goals = goalsSection(scn, d, d2),
   paint = () => { const b = d.branches[pick],
    sel = two ? `<p class="note in-for">The next sections are for:</p><div class="in-pick" aria-label="Which choice">${alts.map((c, k) => `<button data-k="${k + 1}" class="${pick === k + 1 ? 'on' : ''}">${esc(c.title)}</button>`).join('')}</div>` : '';
    el.innerHTML = endTable(scn, d) + sel + spread(b) + clearer(b) + wrong(b) + goals + more(b, d.res);
    el.querySelectorAll('.in-pick [data-k]').forEach(x => x.onclick = () => { pick = +x.dataset.k; paint() });
    drawRange(el, scn, d); bindFolds(el); offerForm(el, scn) };
  paint() } };
