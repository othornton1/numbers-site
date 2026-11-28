// Turns a raw form payload (PostgreSQL row) into a portal entry. The backend importer should do the
// same thing server-side (see TODO.md); this copy lets the template data exercise the same shape.
window.NS = window.NS || {};
NS.transform = {
  splitAB(v) {
    const m = String(v ?? '').trim().match(/^(\d+)\s*\/\s*(\d+)$/);
    return m ? [m[1], m[2]] : [String(v ?? '').trim(), ''];
  },
  payloadToEntry(p, structure) {
    const A = p.answers, q = NS.config.formQuestions;
    const area = (A[q.area]?.value || '').trim();
    const zoneName = (A[q.zone]?.value || '').trim();
    const zone = structure.zones.find(z => z.name === zoneName);
    const areaDef = zone?.areas.find(a => a.name === area);
    const metrics = {};
    for (const m of NS.config.metrics) {
      const [wa, wg] = this.splitAB(A[m.formQuestionId]?.value);
      metrics[m.key] = { wa, wg, ma: '', mg: '' };
    }
    const date = new Intl.DateTimeFormat('en-CA', { timeZone: NS.config.timeZone }).format(new Date(p.submitted_at));
    return {
      id: NS.util.uid(), responseId: p.response_id, source: 'form', status: 'pending',
      zoneId: zone?.id || '', area, ward: areaDef?.wards.length === 1 ? areaDef.wards[0] : '',
      date, metrics, notes: '', rawSubmittedAt: p.submitted_at
    };
  }
};
