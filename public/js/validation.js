// Pure validation. Returns [{level:'error'|'warning', field:'<metric>.<col>'|'date'|'ward'|'area', msg}].
// The backend must re-run equivalent checks on submit (never trust the browser) - see TODO.md.
window.NS = window.NS || {};
NS.validation = (() => {
  const U = () => NS.util;
  const num = v => (String(v ?? '').trim() === '' ? null : Number(v));

  // Monthly values implied by already-submitted weeks of the same area+ward in the same month, plus this week.
  function computedMonthly(entry, history, key) {
    const mk = U().monthKey(entry.date || '0000-00');
    const prior = history.filter(h => h.area === entry.area && h.ward === entry.ward &&
      U().monthKey(h.date) === mk && h.date < U().weekStart(entry.date) && h.id !== entry.id);
    const sum = f => prior.reduce((s, h) => s + (num(h.metrics[key]?.[f]) || 0), 0);
    return { ma: sum('wa') + (num(entry.metrics[key].wa) || 0), mg: sum('wg') + (num(entry.metrics[key].wg) || 0) };
  }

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

    for (const m of NS.config.metrics) {
      const v = entry.metrics[m.key], k = m.key;
      for (const f of ['wa', 'wg', 'ma', 'mg']) {
        const raw = String(v[f] ?? '').trim();
        if (raw === '') {
          if (f === 'wa') add('error', `${k}.wa`, `${m.label}: weekly actual is required (enter 0 if none).`);
          else if (f === 'wg') add('warning', `${k}.wg`, `${m.label}: weekly goal is blank.`);
          else add('warning', `${k}.${f}`, `${m.label}: monthly ${f === 'ma' ? 'actual' : 'goal'} is blank.`);
        } else if (!U().isNonNegInt(raw)) add('error', `${k}.${f}`, `${m.label}: "${raw}" must be a whole number, 0 or more.`);
      }
      const wa = num(v.wa), ma = num(v.ma), mg = num(v.mg);
      if (wa !== null && U().isNonNegInt(v.wa)) {
        if (wa > m.hardMax) add('error', `${k}.wa`, `${m.label}: weekly actual ${wa} is above the plausible maximum (${m.hardMax}).`);
        else if (wa > m.softMax) add('warning', `${k}.wa`, `${m.label}: weekly actual ${wa} is unusually high (>${m.softMax}). Confirm with the area.`);
        if (ma !== null && ma < wa) add('error', `${k}.ma`, `${m.label}: monthly actual (${ma}) cannot be less than weekly actual (${wa}).`);
        if (ma !== null && mg !== null && U().isNonNegInt(v.wg) && num(v.wg) > mg) add('error', `${k}.mg`, `${m.label}: monthly goal (${mg}) is less than weekly goal (${num(v.wg)}).`);
        if (num(v.wg) === 0 && wa > 0 && U().isNonNegInt(v.wg)) add('warning', `${k}.wg`, `${m.label}: weekly goal is 0 but actual is ${wa}.`);
      }
      if (entry.area && entry.ward && U().isDate(entry.date) && U().isNonNegInt(v.wa)) {
        const c = computedMonthly(entry, history, k);
        if (ma !== null && U().isNonNegInt(v.ma) && ma !== c.ma) add('warning', `${k}.ma`, `${m.label}: monthly actual ${ma} does not match calculated ${c.ma} (submitted weeks this month + this week).`);
        if (mg !== null && U().isNonNegInt(v.mg) && mg !== c.mg) add('warning', `${k}.mg`, `${m.label}: monthly goal ${mg} does not match calculated ${c.mg}.`);
      }
    }
    return out;
  }
  return { validate, computedMonthly };
})();
