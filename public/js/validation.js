// Pure validation. Returns [{level:'error'|'warning', field:'<metric>.<col>'|'date'|'ward'|'area', msg}].
// The backend must re-run equivalent checks on submit (never trust the browser) - see TODO.md.
window.NS = window.NS || {};
NS.validation = (() => {
  const U = () => NS.util;
  const num = v => (String(v ?? '').trim() === '' ? null : Number(v));
  const val = v => (/^\d+$/.test(String(v ?? '').trim()) ? Number(String(v).trim()) : 0);
  const NAME = { wa: 'weekly actual', wg: 'weekly goal', ma: 'monthly actual', mg: 'monthly goal' };

  // How the calculated monthly figure is derived.
  //  - normal stats: sum of the same ward's submitted weeks earlier this month + this week
  //  - snapshot stats (OD = on date): the value at the end of the period, i.e. this week's value. No addition.
  // the same team/ward? By id when both have ids (survives renames), else by names
  function samePlace(h, e) {
    if (h.wardId && e.wardId && h.areaId && e.areaId) return h.wardId === e.wardId && h.areaId === e.areaId;
    return h.area === e.area && h.ward === e.ward;
  }
  function breakdown(entry, history, key) {
    const m = NS.config.metrics.find(x => x.key === key);
    const cell = entry.metrics[key];
    const thisWk = { date: entry.date, wa: val(cell.wa), wg: val(cell.wg) };
    let parts = [];
    if (U().isDate(entry.date)) {
      const mk = U().monthKey(entry.date), ws = U().weekStart(entry.date);
      parts = history.filter(h => samePlace(h, entry) && U().monthKey(h.date) === mk && h.date < ws && h.id !== entry.id)
        .sort((a, b) => a.date.localeCompare(b.date))
        .map(h => ({ date: h.date, wa: val(h.metrics[key]?.wa), wg: val(h.metrics[key]?.wg) }));
    }
    if (m.snapshot) return { snapshot: true, parts: [], thisWk, ma: thisWk.wa, mg: thisWk.wg };
    return { snapshot: false, parts, thisWk,
      ma: parts.reduce((s, p) => s + p.wa, 0) + thisWk.wa, mg: parts.reduce((s, p) => s + p.wg, 0) + thisWk.wg };
  }
  const computedMonthly = (entry, history, key) => { const b = breakdown(entry, history, key); return { ma: b.ma, mg: b.mg }; };

  function validate(entry, ctx) {
    const out = [], add = (level, field, msg) => out.push({ level, field, msg });
    const { structure, zoneId, weekStart, weekEnd, siblings = [], history = [] } = ctx;
    const zone = structure.zones.find(z => z.id === zoneId);

    if (!entry.area.trim()) add('error', 'area', 'Area is required.');
    const areaDef = zone?.areas.find(a => a.name === entry.area);
    if (entry.area.trim() && !areaDef) add('error', 'area', `"${entry.area}" is not an area in this zone.`);
    if (!entry.ward) add('error', 'ward', 'Ward is required.');
    else if (areaDef && !areaDef.wards.includes(entry.ward)) add('error', 'ward', `${entry.ward} is not one of ${areaDef.name}'s wards.`);

    if (!U().isDate(entry.date)) add('error', 'date', 'A valid date is required.');
    else if (entry.date < weekStart || entry.date > weekEnd) add('error', 'date', `Date is outside this week (${weekStart} to ${weekEnd}).`);

    if (entry.area && entry.ward && siblings.some(s => s.id !== entry.id && s.area === entry.area && s.ward === entry.ward))
      add('error', 'ward', `Duplicate entry for ${entry.area} / ${entry.ward} this week.`);

    if (entry.formEmailCheck === 'mismatch') add('warning', 'email', `Submitted from ${entry.formEmail || ''}, which is not this area's email or a missionary assigned to it.`);

    for (const m of NS.config.metrics) {
      const v = entry.metrics[m.key], k = m.key;
      for (const f of ['wa', 'wg', 'ma', 'mg']) {
        const raw = String(v[f] ?? '').trim();
        if (raw === '') add('error', `${k}.${f}`, `${m.label}: ${NAME[f]} is blank (enter 0 if none).`);
        else if (!U().isNonNegInt(raw)) add('error', `${k}.${f}`, `${m.label}: "${raw}" must be a whole number, 0 or more.`);
      }
      const wa = num(v.wa), wg = num(v.wg), ma = num(v.ma), mg = num(v.mg);
      const ok = f => U().isNonNegInt(v[f]);
      if (ok('wa')) {
        if (wa > m.hardMax) add('error', `${k}.wa`, `${m.label}: weekly actual ${wa} is above the plausible maximum (${m.hardMax}).`);
        else if (wa > m.softMax) add('warning', `${k}.wa`, `${m.label}: weekly actual ${wa} is unusually high (>${m.softMax}). Confirm with the area.`);
        if (!m.snapshot && ok('ma') && ma < wa) add('error', `${k}.ma`, `${m.label}: monthly actual (${ma}) cannot be less than weekly actual (${wa}).`);
        if (ok('wg') && wg === 0 && wa > 0) add('warning', `${k}.wg`, `${m.label}: weekly goal is 0 but actual is ${wa}.`);
      }
      if (!m.snapshot && ok('wg') && ok('mg') && mg < wg) add('error', `${k}.mg`, `${m.label}: monthly goal (${mg}) is less than weekly goal (${wg}).`);
      if (entry.area && entry.ward && U().isDate(entry.date) && ok('wa')) {
        const c = breakdown(entry, history, k);
        const what = m.snapshot ? `should equal this week's value (${c.ma}); ${m.label} is a snapshot, not a total` : `does not match calculated ${c.ma} (submitted weeks this month + this week)`;
        if (ok('ma') && ma !== c.ma) add('warning', `${k}.ma`, `${m.label}: monthly actual ${ma} ${what}.`);
        if (ok('mg') && mg !== c.mg) add('warning', `${k}.mg`, `${m.label}: monthly goal ${mg} ${m.snapshot ? `should equal this week's goal (${c.mg})` : `does not match calculated ${c.mg}`}.`);
      }
    }
    return out;
  }
  return { validate, computedMonthly, breakdown, samePlace };
})();
