window.NS = window.NS || {};
NS.util = (() => {
  const pad = n => String(n).padStart(2, '0');
  const iso = d => `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}`;
  const parse = s => { const [y, m, d] = s.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)); };
  const addDays = (s, n) => { const d = parse(s); d.setUTCDate(d.getUTCDate() + n); return iso(d); };
  const weekStart = (s, startsOn = NS.config.weekStartsOn) => { const d = parse(s); const diff = (d.getUTCDay() - startsOn + 7) % 7; return addDays(s, -diff); };
  const todayLocal = () => new Intl.DateTimeFormat('en-CA', { timeZone: NS.config.timeZone }).format(new Date());
  const monthKey = s => s.slice(0, 7);
  const isDate = s => /^\d{4}-\d{2}-\d{2}$/.test(s || '') && iso(parse(s)) === s;
  const fmt = s => parse(s).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric', timeZone: 'UTC' });
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const uid = () => 'e' + Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
  const isNonNegInt = v => /^\d+$/.test(String(v).trim());
  return { iso, parse, addDays, weekStart, todayLocal, monthKey, isDate, fmt, esc, uid, isNonNegInt };
})();
