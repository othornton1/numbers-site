// Form payload -> portal entry. Used by the mock data in the browser AND by the server (server/shared.js loads this file).
window.NS = window.NS || {};
NS.transform = {
  norm: s => String(s ?? '').replace(/\s+/g, ' ').trim().toLowerCase(),
  splitAB(v) {
    const m = String(v ?? '').trim().match(/^(\d+)\s*\/\s*(\d+)$/);
    return m ? [m[1], m[2]] : [String(v ?? '').trim(), ''];
  },
  // Pull the fields we care about out of a payload, matching answers by question title.
  parse(p) {
    const byTitle = {};
    for (const a of Object.values(p?.answers || {})) byTitle[this.norm(a?.title)] = a?.value;
    const q = NS.config.formQuestions, metrics = {};
    for (const m of NS.config.metrics) {
      const [wa, wg] = this.splitAB(byTitle[this.norm(m.formTitleWeekly)]), [ma, mg] = this.splitAB(byTitle[this.norm(m.formTitleMonthly)]);
      metrics[m.key] = { wa, wg, ma, mg };
    }
    const txt = t => String(byTitle[this.norm(t)] ?? '').trim();
    return { zoneName: q.zone ? txt(q.zone) : '', area: txt(q.area), ward: txt(q.ward), stake: q.stake ? txt(q.stake) : '',
      email: String(p?.email ?? '').trim(), metrics };
  },
  // Where an entry belongs. The ward and the area do the work; the zone follows from the area (same rules as forms.locate in Python):
  //   area named and known -> that area | only the ward -> the one area covering it (several: the zone only if they share one) | else the zone answer
  locate(structure, p) {
    const n = s => this.norm(s), zones = new Map(), areas = new Map(), wards = new Map(), wardAreas = new Map();
    for (const z of structure.zones) {
      for (const k of [z.name, z.id]) if (!zones.has(n(k))) zones.set(n(k), z);
      for (const a of z.areas) {
        for (const k of [a.name, a.id]) if (k && !areas.has(n(k))) areas.set(n(k), [z, a]);
        for (const w of a.wards) { if (!wards.has(n(w))) wards.set(n(w), w); if (!wardAreas.has(n(w))) wardAreas.set(n(w), []); wardAreas.get(n(w)).push([z, a]); }
      }
    }
    for (const k of structure.stakes || []) for (const w of k.wards) if (!wards.has(n(w))) wards.set(n(w), w);
    const ward = n(p.ward) ? wards.get(n(p.ward)) : undefined;
    let zone, areaDef;
    const hit = n(p.area) ? areas.get(n(p.area)) : undefined;
    if (hit) [zone, areaDef] = hit;
    else if (ward) {
      const c = wardAreas.get(n(ward)) || [];
      if (c.length === 1) [zone, areaDef] = c[0];
      else if (c.length > 1 && new Set(c.map(x => x[0].id)).size === 1) zone = c[0][0];
    }
    if (!zone && n(p.zoneName)) zone = zones.get(n(p.zoneName));
    let w = ward || p.ward;
    if (!ward && !n(p.ward) && areaDef) {                                   // no ward asked (the area has only one): assume it; if several, the stake narrows them
      let ws = areaDef.wards;
      const st = n(p.stake) ? (structure.stakes || []).find(k => n(k.name) === n(p.stake)) : null;
      if (ws.length > 1 && st) ws = ws.filter(x => st.wards.includes(x));
      if (ws.length === 1) w = ws[0];
    }
    return { zone, areaDef, ward: w };
  },
  // submittedAt: optional ISO string/Date from the database column (preferred over payload.submitted_at)
  payloadToEntry(p, structure, submittedAt) {
    const parsed = this.parse(p), { metrics } = parsed;
    const { zone, areaDef, ward } = this.locate(structure, parsed);
    const when = new Date(submittedAt || p.submitted_at);
    const date = new Intl.DateTimeFormat('en-CA', { timeZone: NS.config.timeZone }).format(when);
    const areaName = areaDef ? areaDef.name : parsed.area;
    return {
      id: p.response_id || NS.util.uid(), responseId: p.response_id || '', source: 'form', formEmail: parsed.email, status: 'pending',
      zoneId: zone?.id || '', zoneName: zone ? zone.name : parsed.zoneName, area: areaName, ward, date, metrics, notes: '', rawSubmittedAt: when.toISOString(),
      original: { area: areaName, ward, date, metrics: JSON.parse(JSON.stringify(metrics)) }
    };
  }
};
