// The right-hand side of the header, identical on every page: the account (name; click for details), the "report a problem" button, sign out.
NS.nav = (() => {
  const esc = s => NS.util.esc(String(s ?? ''));
  const row = (k, v) => v ? `<div class="r"><span>${k}</span><b>${esc(v)}</b></div>` : '';
  function mount(user) {
    const box = document.getElementById('navr'); if (!box) return;
    const help = `<button class="navq" id="helpBtn" title="Report a problem / request a feature" aria-label="Report a problem or request a feature">?</button>`;
    if (!user) {
      box.innerHTML = `<a class="btn btn-so" href="${NS.config.loginUrl}">Sign in</a>${help}`;
    } else {
      const role = user.master ? 'Administrator (all zones)' : 'Zone leader';
      box.innerHTML = `<div class="acct"><button class="acctbtn" id="acctBtn" aria-haspopup="true" aria-expanded="false"><span class="ic" data-icon="user"></span><span>${esc(user.name || user.email)}</span><span class="car">▾</span></button>
        <div class="acctmenu" id="acctMenu" hidden>${row('Name', user.name)}${row('Email', user.email && !String(user.email).startsWith('missionary-') ? user.email : '')}${row('Missionary id', user.missionaryId)}${row('Role', role)}
          ${user.master ? '' : row(user.zoneNames && user.zoneNames.length > 1 ? 'Zones' : 'Zone', (user.zoneNames || []).join(', '))}
          ${user.unmatchedZones && user.unmatchedZones.length ? row('Not found', user.unmatchedZones.join(', ')) : ''}</div></div>${help}<a class="btn btn-so" id="logout" href="#">Sign out</a>`;
      const btn = document.getElementById('acctBtn'), menu = document.getElementById('acctMenu');
      const close = () => { menu.hidden = true; btn.setAttribute('aria-expanded', 'false'); };
      btn.onclick = ev => { ev.stopPropagation(); menu.hidden = !menu.hidden; btn.setAttribute('aria-expanded', String(!menu.hidden)); };
      document.addEventListener('click', ev => { if (!menu.contains(ev.target)) close(); });
      document.addEventListener('keydown', ev => { if (ev.key === 'Escape') close(); });
      document.getElementById('logout').onclick = async ev => { ev.preventDefault(); const r = await NS.api.logout(); location.href = (r && r.redirect) || NS.config.loginUrl; };
    }
    document.getElementById('helpBtn').onclick = () => NS.contact.open();
    if (NS.icons) NS.icons.hydrate(box);
  }
  return { mount };
})();
