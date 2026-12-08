#!/usr/bin/env node
// DEV TOOL (needs Node, not needed in production). The browser rules in public/js/*.js are the reference; this script
// runs them on a deterministic set of cases and writes:
//   shared/metrics.json        metric list + form question titles (the Python app reads this)
//   shared/demo_structure.json fake zones/areas/wards for fake-data mode
//   tests/golden/golden.json   inputs + expected outputs; the Python tests must reproduce them exactly
// Usage: node tools/gen_golden.cjs          (rewrite files)    node tools/gen_golden.cjs --check   (fail if out of date)
const vm = require('vm'), fs = require('fs'), path = require('path');
const root = path.resolve(__dirname, '..');
const ctx = { console, Intl, Date, Math, JSON, String, Number, Object, Array, RegExp, Map, Set }; ctx.window = ctx; vm.createContext(ctx);
for (const f of ['config', 'util', 'transform', 'validation', 'mock-data']) vm.runInContext(fs.readFileSync(path.join(root, 'public/js', f + '.js'), 'utf8'), ctx, { filename: f });
const NS = ctx.NS, U = NS.util, M = NS.config.metrics, S = NS.mock.structure;
NS.config.timeZone = 'America/Los_Angeles'; NS.config.weekStartsOn = 1;
const J = o => JSON.parse(JSON.stringify(o));

let seed = 12345; const rnd = () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296; const pick = a => a[Math.floor(rnd() * a.length)];

// ---- util ----
const dates = ['2026-11-23', '2026-11-26', '2026-11-29', '2026-11-30', '2026-12-01', '2027-01-01', '2024-02-29', '2026-03-08', '2026-10-31', '2026-01-01'];
const util = { weekStart: [], addDays: [], isDate: [], monthKey: [] };
for (const d of dates) for (const s of [0, 1, 6]) util.weekStart.push({ date: d, startsOn: s, out: U.weekStart(d, s) });
for (const d of dates) for (const n of [-91, -7, -1, 0, 3, 6, 40]) util.addDays.push({ date: d, n, out: U.addDays(d, n) });
for (const s of ['2026-11-26', '2026-02-30', '2026-13-01', '2026-1-1', '', null, 'abc', '2026-11-26 ', '0050-01-01', '2024-02-29', '2023-02-29', '2026-00-10', '2026-11-00', '10000-01-01'])
  util.isDate.push({ in: s, out: U.isDate(s) });
for (const s of ['2026-11-26', '2026-01-02', '']) util.monthKey.push({ in: s, out: U.monthKey(s) });

// ---- transform ----
const base = J(NS.mock.samplePayload);
const withAnswers = (mut) => { const p = J(base); mut(p.answers); return p; };
const setVal = (title, v) => a => { for (const k of Object.keys(a)) if (a[k].title.trim() === title) a[k].value = v; };
const delTitle = title => a => { for (const k of Object.keys(a)) if (a[k].title.trim() === title) delete a[k]; };
const W = 'Pick your Ward / Branch', A = 'Pick your current Teaching Area', K = 'Which stake?';
const payloads = [
  base,
  withAnswers(a => { setVal(A, 'demo area a1')(a); }),                                                              // area in other case; ward 4 is not in it
  withAnswers(a => { setVal(A, 'Demo Area A2')(a); }),
  withAnswers(a => { setVal(A, 'Nowhere')(a); }),                                                                   // unknown area: the ward still places it
  withAnswers(a => { setVal('NPBT Weekly', ' 2 / 3 ')(a); setVal('On-date Weekly', '4')(a); setVal('B+C Weekly', '')(a); setVal('RCAS Weekly', 'abc')(a); setVal('NPBT Monthly', '7')(a); }),
  withAnswers(a => { delTitle('NPBT Weekly')(a); a.zz = { title: '  npbt   WEEKLY ', value: '5/9' }; }),                    // title matching ignores case and spacing
  withAnswers(a => { delTitle(A)(a); setVal(W, 'Demo Ward 1')(a); }),                                               // ward only: one area covers it
  withAnswers(a => { delTitle(A)(a); setVal(W, 'demo ward 3')(a); }),                                               // two areas, same zone: zone known, area not
  withAnswers(a => { delTitle(A)(a); setVal(W, 'Demo Ward 8')(a); }),                                               // two zones, nothing to decide: no zone
  withAnswers(a => { setVal(A, 'Demo Area B1')(a); setVal(W, 'Demo Ward 8')(a); }),                                 // area picks the zone
  withAnswers(a => { setVal(A, 'Demo Area A1')(a); setVal(W, 'Demo Ward 9')(a); }),                                 // ward not in that area
  withAnswers(a => { setVal(A, 'Demo Area A2')(a); setVal(W, 'Nowhere Ward')(a); }),                                // unknown ward
  withAnswers(a => { delTitle(W)(a); setVal(A, 'Demo Area A2')(a); }),                                              // two wards of one stake, none named: left for the zone leader
  withAnswers(a => { delTitle(W)(a); setVal(A, 'Demo Area A4')(a); }),                                              // one ward: assumed
  withAnswers(a => { delTitle(W)(a); setVal(A, 'Demo Area A7')(a); setVal(K, 'Demo Stake 2')(a); }),                // two stakes: the stake picks Ward 7
  withAnswers(a => { delTitle(W)(a); setVal(A, 'Demo Area A7')(a); setVal(K, 'demo stake 1')(a); }),                // ... or Ward 4
  withAnswers(a => { delTitle(W)(a); delTitle(K)(a); setVal(A, 'Demo Area A7')(a); }),                              // no stake answer: left blank
  withAnswers(a => { setVal(A, 'Demo Area A5')(a); delTitle(W)(a); delTitle(K)(a); }),
  { ...J(base), email: '  Someone.Else@Example.invalid ' },                                                         // submitter address is trimmed, kept as typed
  { form_id: 'x', response_id: 'r-empty', submitted_at: '2026-11-27T04:01:37.398Z' }
];
const stamps = ['2026-11-27T04:01:37.398Z', '2026-11-27T07:59:59Z', '2026-11-27T08:00:00Z', '2026-03-08T09:59:59Z', '2026-03-08T10:00:00Z', '2026-11-01T08:59:59Z', '2026-11-01T09:00:00Z'];
const transform = [];
payloads.forEach((p, i) => { p.response_id = p.response_id || 'r' + i; if (p.response_id === 'EXAMPLE_RESPONSE_ID_0001') p.response_id = 'r' + i;
  const at = stamps[i % stamps.length];
  transform.push({ payload: p, submittedAt: at, parse: J(NS.transform.parse(p)), entry: J(NS.transform.payloadToEntry(p, S, at)) }); });
for (const at of stamps) { const p = J(base); p.response_id = 'rs-' + at; transform.push({ payload: p, submittedAt: at, parse: J(NS.transform.parse(p)), entry: J(NS.transform.payloadToEntry(p, S, at)) }); }

// ---- validation ----
const weekStart = '2026-11-23', weekEnd = '2026-11-29', zoneId = 'demo-zone-a';
const mkMetrics = (f) => Object.fromEntries(M.map(m => [m.key, f(m)]));
const hist = (area, ward, date, id, f = (m, i) => ({ wa: String(2 + i), wg: String(3 + i), ma: '0', mg: '0' })) => ({ id, area, ward, date, status: 'submitted', metrics: mkMetrics((m) => f(m, M.indexOf(m))) });
const history = [
  hist('Demo Area A2', 'Demo Ward 2', '2026-11-05', 'h1'), hist('Demo Area A2', 'Demo Ward 2', '2026-11-12', 'h2'), hist('Demo Area A2', 'Demo Ward 2', '2026-11-19', 'h3'),
  hist('Demo Area A2', 'Demo Ward 2', '2026-10-29', 'h4'), hist('Demo Area A2', 'Demo Ward 3', '2026-11-12', 'h5'), hist('Demo Area A1', 'Demo Ward 1', '2026-11-19', 'h6'),
  { id: 'h7', area: 'Demo Area A2', ward: 'Demo Ward 2', date: '2026-11-25', status: 'submitted', metrics: { NPBT: { wa: 'x', wg: '', ma: '', mg: '' } } }   // same week as target + partial metrics
];
const clean = () => ({ id: 'e1', area: 'Demo Area A2', ward: 'Demo Ward 2', date: '2026-11-26', notes: '', source: 'form', status: 'pending', zoneId,
  metrics: mkMetrics(m => ({ wa: '3', wg: '4', ma: '0', mg: '0' })) });
const cleanWithMonthly = () => { const e = clean(); for (const m of M) { const b = NS.validation.breakdown(e, history, m.key); e.metrics[m.key].ma = String(b.ma); e.metrics[m.key].mg = String(b.mg); } return e; };
const sib = (area, ward) => ({ id: 'e2', area, ward, date: '2026-11-25', status: 'pending', metrics: clean().metrics });
const cases = [];
const add = (name, entry, siblings = [], hst = history, zid = zoneId, ws = weekStart, we = weekEnd) => cases.push({ name, entry: J(entry), ctx: { zoneId: zid, weekStart: ws, weekEnd: we, siblings: J(siblings), history: J(hst) } });
const mut = (name, fn, siblings) => { const e = cleanWithMonthly(); fn(e); add(name, e, siblings || []); };
add('clean', cleanWithMonthly());
add('blank monthly', clean());
mut('no area', e => { e.area = ''; }); mut('unknown area', e => { e.area = 'Nowhere'; }); mut('no ward', e => { e.ward = ''; }); mut('ward of another area', e => { e.ward = 'Demo Ward 1'; });
mut('bad date', e => { e.date = '2026-02-30'; }); mut('date before week', e => { e.date = '2026-11-22'; }); mut('date after week', e => { e.date = '2026-11-30'; }); mut('blank date', e => { e.date = ''; });
mut('duplicate sibling', e => {}, [sib('Demo Area A2', 'Demo Ward 2')]); mut('non-duplicate sibling', e => {}, [sib('Demo Area A2', 'Demo Ward 3')]);
add('other zone id', cleanWithMonthly(), [], history, 'nope');
for (const m of M) {
  for (const [label, v] of [['blank', ''], ['negative', '-2'], ['letters', 'abc'], ['decimal', '1.5'], ['huge', '999'], ['soft high', String(m.softMax + 1)], ['zero', '0'], ['spaces', ' 7 ']])
    for (const f of ['wa', 'wg', 'ma', 'mg']) mut(`${m.key} ${f} ${label}`, e => { e.metrics[m.key][f] = v; });
  mut(`${m.key} monthly below weekly`, e => { e.metrics[m.key].wa = '5'; e.metrics[m.key].ma = '2'; });
  mut(`${m.key} goal 0 actual >0`, e => { e.metrics[m.key].wg = '0'; e.metrics[m.key].wa = '2'; });
  mut(`${m.key} monthly goal below weekly`, e => { e.metrics[m.key].wg = '9'; e.metrics[m.key].mg = '4'; });
}
// random combos
const fields = ['wa', 'wg', 'ma', 'mg'], vals = ['', '0', '1', '3', '5', '8', '12', '15', '22', '-2', 'abc', '1.5', ' 7 ', '999', '40', '41'];
for (let i = 0; i < 200; i++) {
  const e = cleanWithMonthly(), n = 1 + Math.floor(rnd() * 5);
  for (let j = 0; j < n; j++) e.metrics[pick(M).key][pick(fields)] = pick(vals);
  if (rnd() < .15) e.ward = pick(['', 'Demo Ward 2', 'Demo Ward 3', 'Demo Ward 9']);
  if (rnd() < .1) e.date = pick(['2026-11-23', '2026-11-29', '2026-11-30', 'bad', '2026-12-01']);
  if (rnd() < .1) e.area = pick(['Demo Area A1', 'Demo Area A2', 'Zzz', '']);
  add('random ' + i, e, rnd() < .2 ? [sib(e.area, e.ward)] : []);
}
const sharedHist = JSON.stringify(history);
const validation = cases.map(c => ({ ...c, ctx: { ...c.ctx, history: JSON.stringify(c.ctx.history) === sharedHist ? null : c.ctx.history }, issues: J(NS.validation.validate(c.entry, { structure: S, ...c.ctx })),
  breakdown: Object.fromEntries(M.map(m => [m.key, J(NS.validation.breakdown(c.entry, c.ctx.history, m.key))])) }));

const metricsFile = { metrics: J(M), formQuestions: J(NS.config.formQuestions) };
const golden = { timeZone: NS.config.timeZone, weekStartsOn: 1, structure: J(S), history: J(history), metrics: metricsFile.metrics, formQuestions: metricsFile.formQuestions, util, transform, validation };
const out = { 'shared/demo_structure.json': JSON.stringify(J(S), null, 2) + '\n', 'shared/metrics.json': JSON.stringify(metricsFile, null, 2) + '\n', 'tests/golden/golden.json': JSON.stringify(golden) + '\n' };
if (process.argv.includes('--check')) {
  let bad = false;
  for (const [f, s] of Object.entries(out)) { const cur = fs.existsSync(path.join(root, f)) ? fs.readFileSync(path.join(root, f), 'utf8') : ''; if (cur !== s) { console.error(`${f} is out of date: run node tools/gen_golden.cjs`); bad = true; } }
  process.exit(bad ? 1 : 0);
}
for (const [f, s] of Object.entries(out)) { fs.mkdirSync(path.dirname(path.join(root, f)), { recursive: true }); fs.writeFileSync(path.join(root, f), s); }
const issues = validation.reduce((n, c) => n + c.issues.length, 0);
console.log(`wrote ${Object.keys(out).join(', ')}: ${validation.length} validation cases (${issues} issues), ${transform.length} transform cases`);
