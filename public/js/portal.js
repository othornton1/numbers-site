(() => {
  const U = NS.util, esc = U.esc, $ = id => document.getElementById(id), M = NS.config.metrics;
  const S = { user: null, structure: null, zoneId: null, week: null, entries: [], history: [], sel: null, results: {} };
  const curWeek = () => U.weekStart(U.todayLocal());
  const weekEnd = () => U.addDays(S.week, 6);
  const zone = () => S.structure.zones.find(z => z.id === S.zoneId);
  const locked = e => e.status === 'submitted';

  function confirmDlg(msg, ok = 'OK', danger = false) {
    return new Promise(res => {
      $('dlgMsg').innerHTML = msg; $('dlgYes').textContent = ok; $('dlgYes').className = 'btn' + (danger ? ' danger' : '');
      const d = $('dlg'), done = v => { d.close(); res(v); };
      $('dlgYes').onclick = () => done(true); $('dlgNo').onclick = () => done(false); d.oncancel = () => res(false);
      d.showModal();
    });
  }

  async function init() {
    S.user = await NS.api.getSession();
    if (!S.user) { $('main').innerHTML = `<div class="box">You are not signed in. <a style="color:#7aa7ff" href="${esc(NS.config.loginUrl)}">Sign in with your church account</a></div>`; return; }
    $('who').textContent = S.user.email;
    S.structure = await NS.api.getStructure();
    S.zoneId = S.user.zones[0]; S.week = curWeek();
    $('zoneSel').innerHTML = S.user.zones.map(id => `<option value="${id}">${esc(S.structure.zones.find(z => z.id === id)?.name || id)}</option>`).join('');
    $('zoneSel').style.display = S.user.zones.length > 1 ? '' : 'none';
    $('areas').innerHTML = zone().areas.map(a => `<option value="${esc(a.name)}">`).join('');
    bind(); await loadWeek();
  }

  async function loadWeek() {
    const monthStart = S.week.slice(0, 7) + '-01';
    const [wk, hist] = await Promise.all([
      NS.api.listEntries({ zoneId: S.zoneId, from: S.week, to: weekEnd() }),
      NS.api.listEntries({ zoneId: S.zoneId, from: monthStart, to: U.addDays(S.week, -1) })
    ]);
    S.entries = wk.sort((a, b) => (a.area + a.ward).localeCompare(b.area + b.ward));
    S.history = hist.filter(h => h.status === 'submitted');
    if (!S.entries.find(e => e.id === S.sel)) S.sel = S.entries[0]?.id || null;
    renderAll();
  }

  function validateAll() {
    const ctx = { structure: S.structure, zoneId: S.zoneId, weekStart: S.week, weekEnd: weekEnd(), siblings: S.entries, history: S.history };
    S.results = {}; S.entries.forEach(e => S.results[e.id] = locked(e) ? [] : NS.validation.validate(e, ctx));
  }

  function renderAll() { validateAll(); renderToolbar(); renderSide(); renderMain(); }

  function renderToolbar() {
    const cw = curWeek(), opts = [];
    for (let w = cw; opts.length < 26; w = U.addDays(w, -7)) opts.push(w);
    if (!opts.includes(S.week)) opts.push(S.week);
    $('weekSel').innerHTML = opts.map(w => `<option value="${w}" ${w === S.week ? 'selected' : ''}>Week of ${U.fmt(w)}${w === cw ? ' (current)' : ''}</option>`).join('');
    $('nextWk').disabled = S.week >= cw;
    const n = S.entries.length, sub = S.entries.filter(locked).length;
    const b = $('wkBadge');
    if (!n) { b.textContent = 'No entries'; b.className = 'badge'; }
    else if (sub === n) { b.textContent = 'Submitted'; b.className = 'badge locked'; }
    else if (sub) { b.textContent = `Partially submitted (${sub}/${n})`; b.className = 'badge open'; }
    else { b.textContent = 'Open'; b.className = 'badge open'; }
    $('unlockBtn').style.display = sub ? '' : 'none';
    $('resetDemo').style.display = NS.config.mode === 'mock' ? '' : 'none';
    const pend = S.entries.filter(e => !locked(e));
    const errs = pend.reduce((s, e) => s + S.results[e.id].filter(i => i.level === 'error').length, 0);
    $('submitBtn').disabled = !pend.length || errs > 0;
    $('submitBtn').textContent = errs ? `Fix ${errs} error${errs > 1 ? 's' : ''} to submit` : `Submit week (${pend.length})`;
  }

  const level = e => { const r = S.results[e.id] || []; return locked(e) ? 'lock' : r.some(i => i.level === 'error') ? 'err' : r.length ? 'warn' : ''; };

  function renderSide() {
    const n = S.entries.length, done = S.entries.filter(locked).length;
    $('zoneTitle').textContent = `Zone Leader View`;
    $('zoneMeta').textContent = `${zone().name} · ${n} entr${n === 1 ? 'y' : 'ies'} · ${done} submitted`;
    $('list').innerHTML = S.entries.map(e => `<button class="box item ${e.id === S.sel ? 'sel' : ''}" data-id="${e.id}"><span class="dot ${level(e)}"></span><span>${esc(e.area || '—')} - ${esc(e.ward || '—')}</span></button>`).join('')
      || '<div class="hint">No entries for this week.</div>';
    $('addBtn').disabled = S.week !== curWeek() ? false : false;
  }

  function renderIssues() {
    const e = S.entries.find(x => x.id === S.sel); if (!e) return;
    const r = S.results[e.id] || [];
    $('issues').innerHTML = locked(e) ? `<div class="issue ok">Submitted by ${esc(e.submittedBy || '?')} on ${esc((e.submittedAt || '').slice(0, 10))}. Locked.</div>`
      : r.length ? r.map(i => `<div class="issue ${i.level}">${i.level === 'error' ? '✖' : '⚠'} ${esc(i.msg)}</div>`).join('')
      : '<div class="issue ok">✔ No problems found.</div>';
    document.querySelectorAll('[data-mark]').forEach(el => {
      const lv = r.filter(i => i.field === el.dataset.mark); el.classList.remove('err', 'warn');
      if (lv.some(i => i.level === 'error')) el.classList.add('err'); else if (lv.length) el.classList.add('warn');
    });
  }

  function renderMain() {
    const e = S.entries.find(x => x.id === S.sel);
    if (!e) { $('main').innerHTML = '<div class="box">Nothing to show. Use “+ Add entry” to create one.</div>'; return; }
    const lk = locked(e) ? 'disabled' : '', areaDef = zone().areas.find(a => a.name === e.area);
    const wards = areaDef ? areaDef.wards : [];
    const wardOpts = ['<option value="">Ward (dropdown menu)</option>'].concat((e.ward && !wards.includes(e.ward) ? [e.ward] : []).concat(wards)
      .map(w => `<option ${w === e.ward ? 'selected' : ''}>${esc(w)}</option>`)).join('');
    $('main').innerHTML = `
      <div class="hdr">
        <div class="cell" data-mark="date"><label>Date</label><input type="date" data-h="date" value="${esc(e.date)}" ${lk}></div>
        <div class="cell" data-mark="ward"><label>Ward</label><select data-h="ward" ${lk}>${wardOpts}</select></div>
        <div class="cell" data-mark="area"><label>Area Name (editable)</label><input list="areas" data-h="area" value="${esc(e.area)}" ${lk}></div>
        <div class="cell trash" id="delBtn" title="Delete entry" ${lk ? 'style="opacity:.4;pointer-events:none"' : ''}>🗑</div>
      </div>
      <table class="tbl"><thead><tr><th style="border:0;background:none"></th><th>Weekly Actual</th><th>Weekly Goal</th><th>Monthly Actual</th><th>Monthly Goal</th></tr></thead><tbody>
      ${M.map(m => `<tr><td class="k box" style="border-radius:8px">${esc(m.label)}</td>${['wa', 'wg', 'ma', 'mg'].map(f =>
        `<td data-mark="${m.key}.${f}"><input inputmode="numeric" data-m="${m.key}" data-f="${f}" value="${esc(e.metrics[m.key][f])}" ${lk}></td>`).join('')}</tr>`).join('')}
      </tbody></table>
      <div class="issues" id="issues"></div>
      <div class="footer">
        <input class="box" style="flex:1;min-width:200px" data-h="notes" placeholder="Notes (e.g. confirmed with area on call)" value="${esc(e.notes || '')}" ${lk}>
        <button class="btn ghost" id="fillMonthly" ${lk}>Fill monthly from history</button>
      </div>
      <div class="hint" style="margin-top:8px">Source: ${e.source === 'form' ? 'Google Form' : 'manual'}${e.responseId ? ' · ' + esc(e.responseId.slice(0, 18)) + '…' : ''}</div>`;
    renderIssues();
  }

  function refresh() { validateAll(); renderToolbar(); renderSide(); renderIssues(); }
  const cur = () => S.entries.find(x => x.id === S.sel);
  const persist = async e => { try { await NS.api.saveEntry(e); } catch (err) { alert('Save failed: ' + err.message); } };

  function bind() {
    $('list').onclick = ev => { const b = ev.target.closest('.item'); if (b) { S.sel = b.dataset.id; renderSide(); renderMain(); } };
    $('main').addEventListener('input', ev => {
      const e = cur(), t = ev.target; if (!e) return;
      if (t.dataset.m) e.metrics[t.dataset.m][t.dataset.f] = t.value;
      else if (t.dataset.h === 'notes') e.notes = t.value;
      else if (t.dataset.h === 'date') e.date = t.value;
      else if (t.dataset.h === 'area') e.area = t.value;
      else return;
      refresh();
    });
    $('main').addEventListener('change', ev => {
      const e = cur(), t = ev.target; if (!e) return;
      if (t.dataset.h === 'ward') { e.ward = t.value; refresh(); }
      if (t.dataset.h === 'area') {                       // area changed -> re-render so ward list matches
        const a = zone().areas.find(x => x.name === e.area);
        if (a && !a.wards.includes(e.ward)) e.ward = a.wards.length === 1 ? a.wards[0] : '';
        validateAll(); renderToolbar(); renderSide(); renderMain();
      }
      persist(e);
    });
    $('main').addEventListener('click', async ev => {
      const e = cur(); if (!e) return;
      if (ev.target.closest('#delBtn')) {
        if (await confirmDlg(`Delete the entry for <b>${esc(e.area || '—')} - ${esc(e.ward || '—')}</b>? This cannot be undone.`, 'Delete', true)) {
          await NS.api.deleteEntry(e.id); S.sel = null; await loadWeek();
        }
      }
      if (ev.target.id === 'fillMonthly') {
        for (const m of M) { const c = NS.validation.computedMonthly(e, S.history, m.key); e.metrics[m.key].ma = String(c.ma); e.metrics[m.key].mg = String(c.mg); }
        await persist(e); renderAll();
      }
    });
    $('addBtn').onclick = async () => {
      const t = U.todayLocal(), date = t >= S.week && t <= weekEnd() ? t : S.week;
      const e = { id: U.uid(), zoneId: S.zoneId, area: '', ward: '', date, source: 'manual', status: 'pending', notes: '',
        metrics: Object.fromEntries(M.map(m => [m.key, { wa: '', wg: '', ma: '', mg: '' }])) };
      await NS.api.createEntry(e); S.sel = e.id; await loadWeek();
    };
    $('weekSel').onchange = async ev => { S.week = ev.target.value; S.sel = null; await loadWeek(); };
    $('prevWk').onclick = async () => { S.week = U.addDays(S.week, -7); S.sel = null; await loadWeek(); };
    $('nextWk').onclick = async () => { S.week = U.addDays(S.week, 7); S.sel = null; await loadWeek(); };
    $('zoneSel').onchange = async ev => { S.zoneId = ev.target.value; S.sel = null; await loadWeek(); };
    $('logout').onclick = ev => { ev.preventDefault(); if (NS.config.mode === 'http') location.href = NS.config.logoutUrl; else location.href = '../'; };
    $('resetDemo').onclick = async () => { await NS.api.resetDemo(); S.sel = null; await loadWeek(); };
    $('submitBtn').onclick = async () => {
      const pend = S.entries.filter(e => !locked(e));
      const warns = pend.flatMap(e => S.results[e.id].filter(i => i.level === 'warning').map(i => `<li>${esc(e.area)} - ${esc(e.ward)}: ${esc(i.msg)}</li>`));
      const msg = `Submit <b>${pend.length}</b> entr${pend.length === 1 ? 'y' : 'ies'} for the week of ${U.fmt(S.week)}? They will be locked.` +
        (warns.length ? `<p>${warns.length} warning(s) will be submitted as-is:</p><ul style="max-height:200px;overflow:auto;padding-left:18px">${warns.join('')}</ul>` : '');
      if (!(await confirmDlg(msg, 'Submit'))) return;
      try { await NS.api.submitWeek({ zoneId: S.zoneId, weekStart: S.week, ids: pend.map(e => e.id) }); await loadWeek(); }
      catch (err) { alert('Submit failed: ' + err.message); }
    };
    $('unlockBtn').onclick = async () => {
      if (!(await confirmDlg('Unlock this week for editing? Submitted numbers will become editable again. (Backend should require a reason and log this.)', 'Unlock', true))) return;
      await NS.api.unlockWeek({ zoneId: S.zoneId, weekStart: S.week, reason: '' }); await loadWeek();
    };
  }
  init();
})();
