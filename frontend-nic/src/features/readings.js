// Goal readings: what a choice does to your goals, in the twin's own terms (result 1.3.0, request 1.1.0).
// The goals part of the Range view (goalsSection), one sentence and a link in the choice, goal and compare sheets,
// and a flag on the road for choices that clash with a goal. Numbers and sentences come from the twin.
import './readings.css';
import { hooks, runDetailed, closeSheet, openView, baseEvs, evsWith, slot, C, N, lab, mOf, fmt, pc, kf } from '../app.js';

const sheet = () => document.getElementById('sheet');
export const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const live = el => sheet().contains(el);              // false once the sheet was closed or replaced: drop late answers
const ask = async (list, o) => { try { return await runDetailed(list, o) } catch (e) { console.warn('twin:', e); return null } };
const mon = s => lab(mOf(s));                          // the twin's 'YYYY-MM' as Daria writes months
export const andList = a => a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1];

// the twin calls the branches of a request 'Scenario 1', 'Scenario 2' … (empty list = 'Nothing changes'); in a
// sentence they read as the choice or path they are
export const labelsOf = list => { let k = 0; return list.map(evs => evs.length ? 'Scenario ' + (++k) : null) };
export const said = (s, pairs) => pairs.reduce((t, [l, name]) => l ? t.split(`'${l}'`).join(name) : t, esc(s));
const goalOf = (b, id) => ((b && b.summary.goals) || []).find(x => x.goal_id === id);

// a paired change in the chance of a goal: a change only when it is more than 2 standard errors and a whole point
function change(d) {
 const pts = Math.round(d.difference * 100), se = d.mc_standard_error || 0;
 return { pts, se: Math.max(1, Math.round(se * 100)), clear: pts !== 0 && Math.abs(d.difference) > 2 * se } }
const pts = c => `${Math.abs(c.pts)} point${Math.abs(c.pts) === 1 ? '' : 's'}`;
const move = c => `${c.pts > 0 ? '+' : '−'}${pts(c)} ± ${c.se}`;

// when the median of the paired net-worth difference is back at or above zero for good (summary.break_even)
export function catchUp(b, who, ref, never) {
 const be = b && b.summary.break_even;
 if (!be) return '';
 const first = ((b.series || {}).months || ['2027-01'])[0];
 if (be.month === null) return `${who} doesn’t catch up with ${ref} by ${lab(N - 1)}.`;
 if (be.month <= first) return never;
 return `${who} typically catches up with ${ref} in <b>${mon(be.month)}</b>.` }

// the clear changes in the chance of each goal, one row each (goals already named in a conflict line are left out)
function clearRows(to, skip) {
 const diffs = ((to.summary.delta_vs_reference || {}).goal_probability_differences) || [], rows = [], quiet = [];
 diffs.forEach(d => { const g = goalOf(to, d.goal_id);
  if (!g || g.probability == null) return;
  const c = change(d);
  if (!c.clear) { quiet.push(g.name); return }
  if (skip.some(l => l.includes(g.name))) return;
  rows.push({ g, c, id: d.goal_id }) });
 return { rows, quiet } }


/* ---------- a fold, as Daria folds the sources in "About these numbers" ---------- */
export const fold = (title, html) => html ? `<button class="opt rd-fold"><b>${title}</b><span>Show</span></button><div class="rd-fb" hidden>${html}</div>` : '';
export function bindFolds(el) {
 el.querySelectorAll('.rd-fold').forEach(b => b.onclick = () => { const d = b.nextElementSibling; d.hidden = !d.hidden; b.querySelector('span').textContent = d.hidden ? 'Show' : 'Hide' }) }

// the names that stand for the twin's 'Scenario k' in its own sentences
const pairsOf = scn => { const one = scn.kind === 'choice' || scn.kind === 'set', L = labelsOf(scn.lists), ref = one && scn.on ? 'your path without ' + (scn.kind === 'set' ? 'them' : 'it') : 'your path as it is';
 return one ? [[L[0], ref], [L[1], `<b>${esc(scn.c ? scn.c.title : scn.name)}</b>`]]
  : scn.kind === 'compare' ? [[L[0], ref], [L[1], `<b>${esc(scn.ca.title)}</b>`], [L[2], `<b>${esc(scn.cb.title)}</b>`]]
  : scn.kind === 'each' ? [[L[0], 'your path without them'], ...scn.alts.map((c, i) => [L[i + 1], `<b>${esc(c.title)}</b>`])] : [] };

// a typical future at the date of a goal, on one path: how far it is from the target, and when it gets there
const gapLine = (r, name) => {
 if (!r.in_horizon) return 'The date is after the simulated period.';
 const gap = r.median_gap_chf;
 return gap == null ? '' : `Typically ${gap > 0 ? `${fmt(gap)} short` : `${fmt(-gap)} to spare`} in ${mon(r.target_month)}.` };
const reachLine = r => !r.in_horizon ? '' : r.month_median_reaches_target ? `A typical future first gets there in ${mon(r.month_median_reaches_target)}.` : `A typical future doesn’t get there by ${lab(N - 1)}.`;

/* ---------- the goals part of the Range view ---------- */
// scn: the scenario of the view; d: runDetailed(scn.lists); d2: for two choices, the same compared with the first choice
export function goalsSection(scn, d, d2) {
 const head = '<h4>Your goals</h4>', br = d && d.branches;
 if (!br || !br.every(Boolean)) return `${head}<p class="para">No answer from the twin.</p>`;
 const goals = br[br.length - 1].summary.goals;
 if (!goals.length) return `${head}<p class="para">You have no goals yet.</p>`;
 if (scn.kind === 'now') {
  const row = g => `<div class="outc"><b>${esc(g.name)}</b><span>${g.in_horizon ? pc(g.probability) : 'later'}</span><span class="rd-w">${gapLine(g, g.name)}</span></div>`,
   more = g => g.in_horizon ? `<p class="para"><b>${esc(g.name)}</b>: ${fmt(g.target_chf)} by ${mon(g.target_month)}. ${g.liquid_at_target ? `Cash and investments then: typically ${fmt(g.liquid_at_target.p50)}, 90% of futures between ${fmt(g.liquid_at_target.p5)} and ${fmt(g.liquid_at_target.p95)}. ` : ''}${reachLine(g)}</p>` : '';
  return head + goals.map(row).join('') + fold('Goal by goal', goals.map(more).join('') + '<p class="note">Chances are shares of 1,000 simulated futures. The typical future is the median.</p>') }

 const pairs = pairsOf(scn);
 if (scn.kind === 'choice' || scn.kind === 'set') {
  const from = br[0], to = br[1], t = to.text || {}, cl = t.conflict_lines || [];
  if (!to.summary.delta_vs_reference) return `${head}<p class="para">No answer from the twin.</p>`;
  const { rows, quiet } = clearRows(to, cl),
   row = ({ g, c: x, id }) => { const a = goalOf(from, id);
    return `<div class="outc"><b>${esc(g.name)}</b><span>${pc(a && a.probability)} → ${pc(g.probability)}</span><span class="rd-w">${pts(x)} ${x.pts > 0 ? 'higher' : 'lower'}</span></div>` },
   diffs = Object.fromEntries(((to.summary.delta_vs_reference || {}).goal_probability_differences || []).map(x => [x.goal_id, x]));
  return head + cl.map(l => `<p class="plain rd-conf">${said(l, pairs)}</p>`).join('') + rows.map(row).join('')
   + (!cl.length && !rows.length ? `<p class="para">No clear change in the chance of ${quiet.length ? andList(quiet.map(esc)) : 'your goals'}.</p>` : '')
   + fold('Goal by goal', to.summary.goals.map(g => goalTable(g, goalOf(from, g.goal_id), diffs[g.goal_id])).join('')
    + (t.comparison_reference ? `<p class="para">${said(t.comparison_reference, pairs)}</p>` : '')
    + '<p class="note">A change in chance compares the same simulated futures with and without this choice. “±” is the simulation’s own precision; a change of less than twice that is not shown as a change.</p>') }

 // each on its own (plan 11 R13b): one column per choice, each against the same "without"
 if (scn.kind === 'each') {
  const col = ['#111', '#E60000', '#6b6b6b'], alts = scn.alts, cls = br.slice(1).flatMap(x => (x.text || {}).conflict_lines || []);
  const tab = `<table class="sb"><tr><th></th><th>${esc(scn.labels[0])}</th>${alts.map((c, i) => `<th style="color:${col[i]}">${esc(c.title)}</th>`).join('')}</tr>
   ${goals.map(g => `<tr><td><b>${esc(g.name)}</b></td><td>${pc((goalOf(br[0], g.goal_id) || {}).probability)}</td>${alts.map((c, i) => `<td style="color:${col[i]}"><b>${pc((goalOf(br[i + 1], g.goal_id) || {}).probability)}</b></td>`).join('')}</tr>`).join('')}</table>`;
  return head + cls.map(l => `<p class="plain rd-conf">${said(l, pairs)}</p>`).join('') + tab }

 // two choices, each against your path as it is; the second against the first from the second request
 const [, a, b] = br, cls = [a, b].map(x => (x.text || {}).conflict_lines || []);
 const tab = `<table class="sb"><tr><th></th><th>Now</th><th>${esc(scn.ca.title)}</th><th style="color:#E60000">${esc(scn.cb.title)}</th></tr>
  ${goals.map(g => `<tr><td><b>${esc(g.name)}</b></td><td>${pc(goalOf(br[0], g.goal_id).probability)}</td><td><b>${pc(goalOf(a, g.goal_id).probability)}</b></td><td style="color:#E60000"><b>${pc(goalOf(b, g.goal_id).probability)}</b></td></tr>`).join('')}</table>`;
 const to = d2 && d2.branches[2], dl = to && to.text || {}, L2 = labelsOf(scn.lists),
  p2 = [[L2[1], `<b>${esc(scn.ca.title)}</b>`], [L2[2], `<b style="color:#E60000">${esc(scn.cb.title)}</b>`], [L2[0], 'your path as it is']];
 return head + cls.flat().map(l => `<p class="plain rd-conf">${said(l, pairs)}</p>`).join('') + tab
  + fold('Choice against choice', to && dl.comparison_reference ? `<p class="para">${said(dl.comparison_reference, p2)}</p>` : '<p class="para">No answer from the twin.</p>') }

// one goal: chance, money at the date, how far the typical future is from the target, when it gets there
function goalTable(b, a, d) {
 const when = mon(b.target_month), c = d && change(d);
 if (!b.in_horizon) return `<h4>${esc(b.name)}</h4><p class="para">The date of this goal is after the simulated period, so the twin gives no chance for it.</p>`;
 const cell = (x, strong) => { const v = x && x.liquid_at_target; return v ? `${strong ? '<b>' : ''}${kf(v.p50)}${strong ? '</b>' : ''}<span class="dl">${kf(v.p5)} to ${kf(v.p95)}</span>` : '–' };
 const gap = x => x && x.median_gap_chf != null ? `${fmt(Math.abs(x.median_gap_chf))}<span class="dl">${x.median_gap_chf > 0 ? 'short' : 'to spare'}</span>` : '–';
 const reach = x => x ? (x.month_median_reaches_target ? mon(x.month_median_reaches_target) : `not by ${lab(N - 1)}`) : '–';
 return `<h4>${esc(b.name)}</h4><p class="note" style="margin:-2px 0 2px">${fmt(b.target_chf)} by ${when}</p>
  <table class="sb rd-t"><tr><th></th><th>Without</th><th>With</th></tr>
  <tr><td><b>Chance</b></td><td>${pc(a && a.probability)}</td><td><b>${pc(b.probability)}</b>${c && c.clear ? `<span class="dl">${move(c)}</span>` : ''}</td></tr>
  <tr><td><b>Cash and investments</b><span class="dl">typical, and 90% of futures in between</span></td><td>${cell(a, false)}</td><td>${cell(b, true)}</td></tr>
  <tr><td><b>Typical future against the target</b></td><td>${gap(a)}</td><td><b>${gap(b)}</b></td></tr>
  <tr><td><b>Typical future first reaches the target</b></td><td>${reach(a)}</td><td><b>${reach(b)}</b></td></tr></table>` }

/* ---------- the cards: one sentence, and a link to the Range view ---------- */
const toRange = id => e => { e.preventDefault(); closeSheet(); openView('range', id) };
const link = (el, id, text) => { const a = el.querySelector('.rd-link'); a.textContent = text; a.onclick = toRange(id) };

// a choice: only the goal clash, in red, if the twin finds one
hooks.choice.push((el, c, { without, with: w }) => {
 el.innerHTML = '';
 ask([without, w]).then(d => { if (!live(el)) return;
  const l = d && d.branches[1] && (d.branches[1].text || {}).conflict_lines;
  if (l && l.length) el.innerHTML = `<p class="plain rd-conf">${said(l[0], [[labelsOf([without, w])[0], 'your path without this choice'], [labelsOf([without, w])[1], `<b>${esc(c.title)}</b>`]])}</p>` }) });

// a goal: where a typical future stands at the date
hooks.goal.push((el, g) => {
 el.innerHTML = '';
 ask([baseEvs()]).then(d => { if (!live(el)) return;
  const r = d && goalOf(d.branches[0], g.gid);
  if (!r || !r.in_horizon || r.median_gap_chf == null) return;
  el.innerHTML = `<p class="para">In a typical future you are ${r.median_gap_chf > 0 ? `<b>${fmt(r.median_gap_chf)} short</b> of` : `<b>${fmt(-r.median_gap_chf)} above</b>`} ${fmt(r.target_chf)} in ${mon(r.target_month)}. <a href="#" class="rd-link"></a></p>`;
  link(el, 'now', 'Your goals in the Range view') }) });

// two choices: the clash if there is one, otherwise how the second compares with the first
hooks.compare.push((el, { now, a, b, ca, cb }) => {
 el.innerHTML = '';
 Promise.all([ask([now, a, b]), ask([now, a, b], { compareTo: 1 })]).then(([d, d2]) => { if (!live(el) || !d) return;
  const L = labelsOf([now, a, b]), pr = [[L[1], `<b>${esc(ca.title)}</b>`], [L[2], `<b>${esc(cb.title)}</b>`], [L[0], 'your path as it is']],
   cl = [1, 2].flatMap(i => (d.branches[i].text || {}).conflict_lines || []), t = d2 && d2.branches[2] && d2.branches[2].text || {},
   line = cl.length ? said(cl[0], pr) : t.comparison_reference ? said(t.comparison_reference, pr) : '';
  if (!line) return;
  el.innerHTML = `<p class="${cl.length ? 'plain rd-conf' : 'para'}">${line} <a href="#" class="rd-link"></a></p>`;
  link(el, 'cmp', 'More in the Range view') }) });

/* ---------- the road: a flag on a choice that clashes with a goal ---------- */
hooks.box.push((button, item) => {
 if (item.kind !== 'choice') return;
 const c = C(item.id);
 if (!c) return;
 ask([baseEvs(slot(c)), evsWith(c)]).then(d => {
  if (!document.contains(button)) return;            // the boxes are drawn again on every update
  const lines = d && d.branches[1] && (d.branches[1].text || {}).conflict_lines;
  if (!lines || !lines.length) return;
  const f = document.createElement('span');
  f.className = 'rd-flag';
  f.textContent = '!';
  f.title = lines.join(' ');
  button.appendChild(f);
  button.setAttribute('aria-label', `${c.title}. This choice clearly lowers the chance of a goal. ${lines.join(' ')}`) }) });
