// "Report a problem / request a feature": for now it only shows who to contact (CONTACT_EMAIL / CONTACT_PHONE in .env).
NS.contact = (() => {
  const esc = s => NS.util.esc(String(s ?? ''));
  function open() {
    const c = (NS.server && NS.server.contact) || NS.config.contact || {};
    let d = document.getElementById('contactDlg');
    if (!d) { d = document.createElement('dialog'); d.id = 'contactDlg'; d.className = 'metro narrow'; document.body.appendChild(d); d.addEventListener('click', e => { if (e.target === d) d.close(); }); }
    const rows = [];
    if (c.email) rows.push(`<div class="row"><span class="ic" data-icon="mail"></span><a href="mailto:${esc(c.email)}?subject=${encodeURIComponent((NS.server?.siteName || 'Key indicators') + ': ')}">${esc(c.email)}</a></div>`);
    if (c.phone) rows.push(`<div class="row"><span class="ic" data-icon="phone"></span><a href="tel:${esc(String(c.phone).replace(/[^+\d]/g, ''))}">${esc(c.phone)}</a></div>`);
    d.innerHTML = `<div class="in"><h3>Report a problem or request a feature</h3><button class="x" aria-label="Close" onclick="this.closest('dialog').close()">✕</button>
      <div class="cbody"><p>Something not working, or an idea that would make this better? Get in touch:</p>${rows.join('') || '<p class="t-mute">Contact details have not been set up yet.</p>'}</div></div>`;
    if (NS.icons) NS.icons.hydrate(d);
    d.showModal();
  }
  return { open };
})();
