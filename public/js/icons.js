// Inline SVG icons (24x24, stroke = currentColor, square caps). No emoji anywhere in the UI.
window.NS = window.NS || {};
NS.icons = (() => {
  const P = {
    mail: '<rect x="3" y="5" width="18" height="14"/><path d="M3.5 6l8.5 7 8.5-7"/>',
    phone: '<path d="M6 3h4l1.5 5-2.5 1.5a11 11 0 0 0 5.5 5.5L16 12.5l5 1.5v4a2 2 0 0 1-2 2A16 16 0 0 1 4 5a2 2 0 0 1 2-2z"/>',
    back: '<circle cx="12" cy="12" r="10.5"/><path d="M13.5 7.5 9 12l4.5 4.5M9 12h7.5"/>',
    chevL: '<path d="M14.5 5 7.5 12l7 7"/>',
    chevR: '<path d="M9.5 5l7 7-7 7"/>',
    plus: '<path d="M12 4v16M4 12h16"/>',
    trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14M10 11v6M14 11v6"/>',
    check: '<path d="M4 12.5l5 5L20 6.5"/>',
    warn: '<path d="M12 3 22 20H2zM12 10v5M12 17.5v.5"/>',
    error: '<rect x="3" y="3" width="18" height="18"/><path d="M8 8l8 8M16 8l-8 8"/>',
    lock: '<rect x="5" y="11" width="14" height="10"/><path d="M8 11V6h8v5"/>',
    unlock: '<rect x="5" y="11" width="14" height="10"/><path d="M8 11V6h8v2"/>',
    history: '<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 3"/>',
    calc: '<rect x="5" y="3" width="14" height="18"/><path d="M8 7h8M8 11h3M13 11h3M8 15h3M13 15h3"/>',
    fill: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    clear: '<path d="M6 6l12 12M18 6 6 18"/>',
    close: '<path d="M5 5l14 14M19 5 5 19"/>',
    reset: '<path d="M20 12a8 8 0 1 1-2.5-5.8M20 4v5h-5"/>',
    user: '<circle cx="12" cy="8" r="4"/><path d="M4 21v-3h16v3"/>',
    grid: '<rect x="3" y="3" width="18" height="18"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
    chart: '<path d="M4 20V4M4 20h16M8 16v-5M12 16V8M16 16v-8"/>',
    doc: '<path d="M6 3h9l4 4v14H6zM15 3v4h4M9 12h7M9 16h7"/>',
    gear: '<circle cx="12" cy="12" r="3.5"/><path d="M12 2v4M12 18v4M2 12h4M18 12h4M5 5l3 3M16 16l3 3M19 5l-3 3M8 16l-3 3"/>',
    sheet: '<rect x="3" y="3" width="18" height="18"/><path d="M3 8h18M8 3v18"/>'
  };
  const svg = n => `<svg viewBox="0 0 24 24" aria-hidden="true">${P[n] || ''}</svg>`;
  const hydrate = (root = document) => root.querySelectorAll('[data-icon]').forEach(el => { el.innerHTML = svg(el.dataset.icon); });
  const html = (n, cls = '') => `<span class="ic ${cls}">${svg(n)}</span>`;
  return { svg, hydrate, html };
})();
