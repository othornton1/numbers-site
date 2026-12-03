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
      const [wa, wg] = this.splitAB(byTitle[this.norm(m.formTitle)]);
      metrics[m.key] = { wa, wg, ma: '', mg: '' };
    }
    return { zoneName: String(byTitle[this.norm(q.zone)] ?? '').trim(), area: String(byTitle[this.norm(q.area)] ?? '').trim(), metrics };
  },
  // submittedAt: optional ISO string/Date from the database column (preferred over payload.submitted_at)
  payloadToEntry(p, structure, submittedAt) {
    const { zoneName, area, metrics } = this.parse(p);
    const zone = structure.zones.find(z => this.norm(z.name) === this.norm(zoneName));
    const areaDef = zone?.areas.find(a => this.norm(a.name) === this.norm(area));
    const when = new Date(submittedAt || p.submitted_at);
    const date = new Intl.DateTimeFormat('en-CA', { timeZone: NS.config.timeZone }).format(when);
    const ward = areaDef?.wards.length === 1 ? areaDef.wards[0] : '';
    const areaName = areaDef ? areaDef.name : area;
    return {
      id: p.response_id || NS.util.uid(), responseId: p.response_id || '', source: 'form', status: 'pending',
      zoneId: zone?.id || '', zoneName, area: areaName, ward, date, metrics, notes: '', rawSubmittedAt: when.toISOString(),
      original: { area: areaName, ward, date, metrics: JSON.parse(JSON.stringify(metrics)) }
    };
  }
};
