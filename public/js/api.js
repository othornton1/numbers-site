// API layer. The portal only talks to NS.api. mock mode = localStorage + template data.
// http mode = the REST contract documented in docs/API.md (backend TODO).
window.NS = window.NS || {};
(() => {
  const U = NS.util;

  // ---------- HTTP adapter (backend hooks) ----------
  async function http(method, path, body) {
    const r = await fetch(NS.config.apiBase + path, {
      method, credentials: 'include',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined
    });
    if (r.status === 401) { location.href = NS.config.loginUrl + '?next=' + encodeURIComponent(location.pathname); throw new Error('Not signed in'); }
    if (!r.ok) throw new Error((await r.text()) || r.statusText);
    return r.status === 204 ? null : r.json();
  }
  const httpApi = {
    getSession: () => http('GET', '/session').catch(() => null),
    getStructure: () => http('GET', '/structure'),
    listEntries: ({ zoneId, from, to }) => http('GET', `/zones/${zoneId}/entries?from=${from}&to=${to}`),
    createEntry: e => http('POST', `/zones/${e.zoneId}/entries`, e),
    saveEntry: e => http('PUT', `/entries/${e.id}`, e),
    deleteEntry: id => http('DELETE', `/entries/${id}`),
    submitWeek: ({ zoneId, weekStart, ids }) => http('POST', `/zones/${zoneId}/weeks/${weekStart}/submit`, { ids }),
    unlockWeek: ({ zoneId, weekStart, reason }) => http('POST', `/zones/${zoneId}/weeks/${weekStart}/unlock`, { reason }),
    resetDemo: async () => {}
  };

  // ---------- Mock adapter ----------
  const curWeek = () => U.weekStart(U.todayLocal());
  const KEY = () => 'ns_mock_v2_' + curWeek();
  const rnd = seed => () => (seed = (seed * 1664525 + 1013904223) % 4294967296) / 4294967296;

  function seed() {
    const S = NS.mock.structure, zone = S.zones[0], r = rnd(42), cw = curWeek();
    const weeks = [-4, -3, -2, -1, 0].map(n => U.addDays(cw, 7 * n));
    const spec = { NPBT: [6, 2, 8], 'PM@S': [3, 0, 4], 'RC@S': [2, 0, 3], MPLs: [8, 3, 10], OD: [1, 0, 2], 'B/C': [1, 0, 2] };
    const pairs = [];
    zone.areas.forEach(a => a.wards.forEach(w => pairs.push({ area: a.name, ward: w })));
    const entries = [], run = {};
    for (const wk of weeks) for (const p of pairs) {
      const cur = wk === cw;
      if (cur && p.area === 'Sac 10th Central') continue;   // comes from the raw payload below
      const date = U.addDays(wk, 3), mk = U.monthKey(date), metrics = {};
      for (const m of NS.config.metrics) {
        const [g, lo, hi] = spec[m.key], wa = lo + Math.floor(r() * (hi - lo + 1));
        const k = `${p.area}|${p.ward}|${m.key}|${mk}`, t = run[k] = run[k] || { a: 0, g: 0 };
        t.a += wa; t.g += g;
        metrics[m.key] = { wa: String(wa), wg: String(g), ma: String(m.snapshot ? wa : t.a), mg: String(m.snapshot ? g : t.g) };
      }
      entries.push({ id: U.id ? U.id() : U.uid(), zoneId: zone.id, area: p.area, ward: p.ward, date, source: 'form', responseId: 'seed-' + entries.length,
        status: cur ? 'pending' : 'submitted', submittedBy: cur ? null : NS.mock.user.email, submittedAt: cur ? null : wk + 'T20:00:00Z', notes: '', metrics });
    }
    // History for the payload area (past weeks, submitted)
    for (const wk of weeks.slice(0, -1)) {
      const date = U.addDays(wk, 3), mk = U.monthKey(date), metrics = {};
      for (const m of NS.config.metrics) {
        const [g, lo, hi] = spec[m.key], wa = lo + Math.floor(r() * (hi - lo + 1));
        const k = `Sac 10th Central|Sac 10th Ward|${m.key}|${mk}`, t = run[k] = run[k] || { a: 0, g: 0 };
        t.a += wa; t.g += g;
        metrics[m.key] = { wa: String(wa), wg: String(g), ma: String(m.snapshot ? wa : t.a), mg: String(m.snapshot ? g : t.g) };
      }
      entries.push({ id: U.uid(), zoneId: zone.id, area: 'Sac 10th Central', ward: 'Sac 10th Ward', date, source: 'form', responseId: 'seed-h' + wk,
        status: 'submitted', submittedBy: NS.mock.user.email, submittedAt: wk + 'T20:00:00Z', notes: '', metrics });
    }
    // Deliberate problems in this week's data so the validation UI has something to show
    const now = entries.filter(e => e.status === 'pending');
    now[1].metrics.NPBT.ma = String(+now[1].metrics.NPBT.ma + 3);          // monthly mismatch (warning)
    now[2].metrics.MPLs.ma = '1';                                           // monthly < weekly (error)
    now[3].metrics.OD.wa = '-2';                                            // invalid value (error)
    now[4].metrics['RC@S'].wa = '14';                                       // unusually high (warning)
    now[5].ward = '';                                                       // missing ward (error)
    now[6].metrics.OD.ma = String(+now[6].metrics.OD.wa + 2);              // OD snapshot mismatch (warning)
    // The raw Google Form payload, imported with the same transform the backend will use
    const p = JSON.parse(JSON.stringify(NS.mock.samplePayload));
    p.submitted_at = U.addDays(cw, 3) + 'T04:01:37.398Z';
    const imp = NS.transform.payloadToEntry(p, S); imp.date = U.addDays(cw, 3);
    entries.push(imp);
    return { entries };
  }

  const load = () => {
    for (const k of Object.keys(localStorage)) if (k.startsWith('ns_mock_v2_') && k !== KEY()) localStorage.removeItem(k);
    try { const s = localStorage.getItem(KEY()); if (s) return JSON.parse(s); } catch (e) {}
    const d = seed(); save(d); return d;
  };
  const save = d => { try { localStorage.setItem(KEY(), JSON.stringify(d)); } catch (e) {} };
  const clone = o => JSON.parse(JSON.stringify(o));
  const delay = v => new Promise(r => setTimeout(() => r(clone(v)), 60));

  const mockApi = {
    getSession: () => delay(NS.mock.user),
    getStructure: () => delay(NS.mock.structure),
    listEntries: ({ zoneId, from, to }) => delay(load().entries.filter(e => e.zoneId === zoneId && e.date >= from && e.date <= to)),
    createEntry: e => { const d = load(); d.entries.push(e); save(d); return delay(e); },
    saveEntry: e => {
      const d = load(), i = d.entries.findIndex(x => x.id === e.id);
      if (i < 0) return Promise.reject(new Error('Entry not found'));
      if (d.entries[i].status === 'submitted' && e.status === 'submitted') return Promise.reject(new Error('Entry is submitted and locked'));
      d.entries[i] = e; save(d); return delay(e);
    },
    deleteEntry: id => { const d = load(); d.entries = d.entries.filter(e => e.id !== id); save(d); return delay(null); },
    submitWeek: ({ zoneId, weekStart, ids }) => {
      const d = load(), end = U.addDays(weekStart, 6);
      d.entries.forEach(e => { if (ids.includes(e.id) && e.zoneId === zoneId && e.date >= weekStart && e.date <= end) {
        e.status = 'submitted'; e.submittedBy = NS.mock.user.email; e.submittedAt = new Date().toISOString(); } });
      save(d); return delay({ ok: true });
    },
    unlockWeek: ({ zoneId, weekStart }) => {
      const d = load(), end = U.addDays(weekStart, 6);
      d.entries.forEach(e => { if (e.zoneId === zoneId && e.date >= weekStart && e.date <= end) { e.status = 'pending'; e.submittedAt = null; } });
      save(d); return delay({ ok: true });
    },
    resetDemo: async () => { localStorage.removeItem(KEY()); }
  };

  NS.api = NS.config.mode === 'http' ? httpApi : mockApi;
})();
