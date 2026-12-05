// API layer. The portal only talks to NS.api. mock mode = localStorage + template data.
// http mode = the REST contract documented in docs/API.md (backend TODO).
window.NS = window.NS || {};
(() => {
  const U = NS.util;

  // ---------- HTTP adapter (backend hooks) ----------
  async function http(method, path, body, opts = {}) {
    const r = await fetch(NS.config.apiBase + path, {
      method, credentials: 'include',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined
    });
    if (r.status === 401 && !opts.noRedirect) {      // the gateway sign-in service's address comes with the 401 (loginUrl); otherwise our own login page
      let to = ''; try { to = (await r.json()).loginUrl || ''; } catch (e) {}
      location.href = to || (NS.config.loginUrl + '?next=' + encodeURIComponent(location.pathname)); throw new Error('Not signed in');
    }
    if (!r.ok) { const t = await r.text(); let m = t; try { const j = JSON.parse(t); m = j.error + (j.details ? ': ' + j.details.slice(0, 5).join('; ') : ''); } catch (e) {} throw new Error(m || r.statusText); }
    return r.status === 204 ? null : r.json();
  }
  const httpApi = {
    getSession: () => http('GET', '/session', null, { noRedirect: true }).catch(() => null),
    listLoginUsers: () => http('GET', '/auth/users'),
    login: email => http('POST', '/auth/login', { email }),
    logout: () => http('POST', '/auth/logout'),                  // gateway mode answers with { redirect } when the sign-in service has a sign-out address
    sessionStatus: async () => { const r = await fetch(NS.config.apiBase + '/session', { credentials: 'include' }); let body = {}; try { body = await r.json(); } catch (e) {} return { status: r.status, body }; },
    getConfig: () => http('GET', '/config'),
    getStructure: () => http('GET', '/structure'),
    listEntries: ({ zoneId, from, to }) => http('GET', `/zones/${zoneId}/entries?from=${from}&to=${to}`),
    createEntry: e => http('POST', `/zones/${e.zoneId}/entries`, e),
    saveEntry: e => http('PUT', `/entries/${encodeURIComponent(e.id)}`, e),
    deleteEntry: id => http('DELETE', `/entries/${encodeURIComponent(id)}`),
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
      if (cur && p.area === 'Demo Area A3') continue;   // comes from the raw payload below
      const date = U.addDays(wk, 3), mk = U.monthKey(date), metrics = {};
      for (const m of NS.config.metrics) {
        const [g, lo, hi] = spec[m.key], wa = lo + Math.floor(r() * (hi - lo + 1));
        const k = `${p.area}|${p.ward}|${m.key}|${mk}`, t = run[k] = run[k] || { a: 0, g: 0 };
        t.a += wa; t.g += g;
        metrics[m.key] = { wa: String(wa), wg: String(g), ma: String(m.snapshot ? wa : t.a), mg: String(m.snapshot ? g : t.g) };
      }
      entries.push({ id: U.id ? U.id() : U.uid(), zoneId: zone.id, area: p.area, ward: p.ward, date, source: 'form', responseId: 'seed-' + entries.length,
        status: cur ? 'pending' : 'submitted', submittedBy: cur ? null : me(), submittedAt: cur ? null : wk + 'T20:00:00Z', notes: '', metrics });
    }
    // History for the payload area (past weeks, submitted)
    for (const wk of weeks.slice(0, -1)) {
      const date = U.addDays(wk, 3), mk = U.monthKey(date), metrics = {};
      for (const m of NS.config.metrics) {
        const [g, lo, hi] = spec[m.key], wa = lo + Math.floor(r() * (hi - lo + 1));
        const k = `Demo Area A3|Demo Ward 4|${m.key}|${mk}`, t = run[k] = run[k] || { a: 0, g: 0 };
        t.a += wa; t.g += g;
        metrics[m.key] = { wa: String(wa), wg: String(g), ma: String(m.snapshot ? wa : t.a), mg: String(m.snapshot ? g : t.g) };
      }
      entries.push({ id: U.uid(), zoneId: zone.id, area: 'Demo Area A3', ward: 'Demo Ward 4', date, source: 'form', responseId: 'seed-h' + wk,
        status: 'submitted', submittedBy: me(), submittedAt: wk + 'T20:00:00Z', notes: '', metrics });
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

  // template logins in the browser mock: a master + one zone leader per zone
  const me = () => { try { return localStorage.getItem('ns_mock_user') || ''; } catch (e) { return ''; } };
  const mockUsers = () => [{ email: 'master@example.invalid', name: 'Master (all zones)', master: true, zones: NS.mock.structure.zones.map(z => z.name) },
    ...NS.mock.structure.zones.map(z => ({ email: `${z.id}@example.invalid`, name: `${z.name} zone leader`, master: false, zones: [z.name] }))];
  const mockSession = () => { const u = mockUsers().find(x => x.email === me()); if (!u) return null;
    return { email: u.email, name: u.name, master: u.master, zones: NS.mock.structure.zones.filter(z => u.zones.includes(z.name)).map(z => z.id) }; };

  const mockApi = {
    getSession: () => delay(mockSession()),
    listLoginUsers: () => delay(mockUsers()),
    login: async email => { try { localStorage.setItem('ns_mock_user', email); } catch (e) {} return { ok: true, email }; },
    logout: async () => { try { localStorage.removeItem('ns_mock_user'); } catch (e) {} return { ok: true }; },
    sessionStatus: async () => { const u = mockSession(); return u ? { status: 200, body: u } : { status: 401, body: { error: 'Not signed in' } }; },
    getStructure: () => { const u = mockSession(); const st = NS.mock.structure; return delay({ zones: st.zones.filter(z => u && u.zones.includes(z.id)), stakes: st.stakes }); },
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
        e.status = 'submitted'; e.submittedBy = me(); e.submittedAt = new Date().toISOString(); } });
      save(d); return delay({ ok: true });
    },
    unlockWeek: ({ zoneId, weekStart }) => {
      const d = load(), end = U.addDays(weekStart, 6);
      d.entries.forEach(e => { if (e.zoneId === zoneId && e.date >= weekStart && e.date <= end) { e.status = 'pending'; e.submittedAt = null; } });
      save(d); return delay({ ok: true });
    },
    resetDemo: async () => { localStorage.removeItem(KEY()); }
  };

  // Pick the backend automatically: if /api/config answers we use the server, otherwise the browser-only mock
  // (force the mock with ?mock=1). Every call waits for this decision.
  let active = mockApi;
  NS.ready = (async () => {
    if (new URLSearchParams(location.search).get('mock') !== '1') {
      try {
        const r = await fetch(NS.config.apiBase + '/config', { credentials: 'include' });
        if (r.ok) {
          NS.server = await r.json(); NS.config.mode = 'http'; active = httpApi;
          if (NS.server.metrics) NS.config.metrics = NS.server.metrics;            // the server's metric definitions win
          if (NS.server.formQuestions) NS.config.formQuestions = NS.server.formQuestions;
        }
      } catch (e) { /* no backend: stay in mock mode */ }
    }
    if (NS.config.mode !== 'http') NS.config.mode = 'mock';
    if (NS.server?.timeZone) NS.config.timeZone = NS.server.timeZone;
    if (NS.server?.weekStartsOn != null) NS.config.weekStartsOn = NS.server.weekStartsOn;
    document.querySelectorAll('[data-site]').forEach(el => { const v = NS.server?.[el.dataset.site]; if (v) el.textContent = v; });
  })();
  NS.api = new Proxy({}, { get: (_, k) => async (...a) => { await NS.ready; return active[k](...a); } });
})();
