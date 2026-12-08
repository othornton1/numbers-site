(() => {
  const U = NS.util, V = NS.validation, esc = U.esc, $ = id => document.getElementById(id), M = NS.config.metrics;
  const ic = (n, c = '') => NS.icons.html(n, c);
  // weeks are named by the day they END (the last day of the reporting week), not the day they start
  const wkEnd = d => U.fmt(U.addDays(U.weekStart(d), 6));
  const FIELDS = [['wa', 'Weekly Actual'], ['wg', 'Weekly Goal'], ['ma', 'Monthly Actual'], ['mg', 'Monthly Goal']];
  const COLS = 'BCDE';
  const S = { user: null, structure: null, zoneId: null, week: null, entries: [], history: [], sel: null, results: {}, cell: null, prop: null };
  const curWeek = () => U.weekStart(U.todayLocal());
  const weekEnd = () => U.addDays(S.week, 6);
  const zone = () => S.structure.zones.find(z => z.id === S.zoneId);
  const locked = e => e.status === 'submitted';
  const cur = () => S.entries.find(x => x.id === S.sel);
  const mDef = k => M.find(m => m.key === k);
  const fLabel = f => FIELDS.find(x => x[0] === f)[1];
  const label = e => `${e.area || '—'} - ${e.ward || '—'}`;

  /* ---------- dialogs ---------- */
  function confirmDlg(title, msg, ok = 'OK', danger = false) {
    return new Promise(res => {
      $('dlgTitle').textContent = title; $('dlgMsg').innerHTML = msg; $('dlgYes').textContent = ok; $('dlgYes').className = 'btn ' + (danger ? 'btn-danger' : 'btn-primary');
      const d = $('dlg'), done = v => { d.close(); res(v); };
      $('dlgYes').onclick = () => done(true); $('dlgNo').onclick = () => done(false); d.oncancel = () => res(false); d.showModal();
    });
  }

  /* ---------- load ---------- */
  async function init() {
    NS.icons.hydrate();
    $('helpBtn').onclick = () => NS.contact.open();
    $('logout').onclick = async ev => { ev.preventDefault(); const r = await NS.api.logout(); location.href = r?.redirect || NS.config.loginUrl; };
    S.user = await NS.api.getSession();
    if (!S.user) { setTimeout(() => { location.href = `${NS.config.loginUrl}?next=${encodeURIComponent(location.pathname)}`; }, 50); $('grid').innerHTML = `<div class="hintline">You are not signed in. <a href="${esc(NS.config.loginUrl)}?next=${encodeURIComponent(location.pathname)}">Sign in</a></div>`; return; }
    $('who').textContent = S.user.email + (S.user.master ? ' (master)' : '');
    const mb = $('modeBadge'); mb.hidden = false;
    mb.textContent = NS.server ? `${NS.server.debug ? 'Debug · ' : ''}${NS.server.dataSource} data · ${NS.server.authMode} auth` : 'Browser mock data';
    S.structure = await NS.api.getStructure();
    if (!S.user.zones.length) {          // signed in and allowed, but none of the person's zones exists in the portal's structure
      const names = (S.user.unmatchedZones || []).join(', ');
      $('grid').innerHTML = `<div class="hintline" style="border:0;font-size:14px">You are signed in as ${esc(S.user.email)}, but no zone in the portal matches your zone${names ? ` (${esc(names)})` : ''}. It appears once that zone has submissions or is added to the structure.</div>`;
      $('props').innerHTML = ''; $('panel').innerHTML = ''; return;
    }
    S.zoneId = S.user.zones[0]; S.week = curWeek();
    $('zoneSel').innerHTML = S.user.zones.map(id => `<option value="${id}">${esc(S.structure.zones.find(z => z.id === id)?.name || id)}</option>`).join('');
    $('zoneSel').style.display = S.user.zones.length > 1 ? '' : 'none';
    bind(); await loadWeek();
  }

  async function loadWeek() {
    const [wk, hist] = await Promise.all([
      NS.api.listEntries({ zoneId: S.zoneId, from: S.week, to: weekEnd() }),
      NS.api.listEntries({ zoneId: S.zoneId, from: U.addDays(S.week, -91), to: U.addDays(S.week, -1) })
    ]);
    S.entries = wk.sort((a, b) => (a.area + a.ward).localeCompare(b.area + b.ward));
    S.history = hist.filter(h => h.status === 'submitted');
    if (!cur()) S.sel = S.entries[0]?.id || null;
    S.cell = null; S.prop = null;
    renderAll();
  }

  function validateAll() {
    const ctx = { structure: S.structure, zoneId: S.zoneId, weekStart: S.week, weekEnd: weekEnd(), siblings: S.entries, history: S.history };
    S.results = {}; S.muted = {};
    S.entries.forEach(e => {
      const all = locked(e) ? [] : V.validate(e, ctx);
      S.results[e.id] = all.filter(i => !dismissed(e, i)); S.muted[e.id] = all.filter(i => dismissed(e, i));      // dismissed warnings drop out of counts, flags and the submit list
    });
  }
  // A warning can be dismissed; that lasts until the browser session ends (sessionStorage). The key includes the message, so a changed value raises it again.
  const dkey = (e, i) => `${e.id}|${i.field}|${i.msg}`;
  const loadDismissed = () => { try { return new Set(JSON.parse(sessionStorage.getItem('ki.dismissed') || '[]')); } catch (x) { return new Set(); } };
  const saveDismissed = () => { try { sessionStorage.setItem('ki.dismissed', JSON.stringify([...S.dismissedKeys])); } catch (x) { /* storage unavailable: dismissals last until reload */ } };
  const dismissed = (e, i) => i.level === 'warning' && (S.dismissedKeys || (S.dismissedKeys = loadDismissed())).has(dkey(e, i));
  const lvl = e => { const r = S.results[e.id] || []; return locked(e) ? 'lock' : r.some(i => i.level === 'error') ? 'err' : r.length ? 'warn' : 'ok'; };
  const count = (e, l) => (S.results[e.id] || []).filter(i => i.level === l).length;

  /* ---------- render ---------- */
  function renderAll() { validateAll(); renderToolbar(); renderTabs(); renderProps(); renderGrid(); renderPanel(); applyMarks(); updateFormula(); }
  function refresh() { validateAll(); renderToolbar(); renderTabs(); renderPanel(); applyMarks(); updateFormula(); }

  function renderToolbar() {
    const cw = curWeek(), opts = [];
    for (let w = cw; opts.length < 26; w = U.addDays(w, -7)) opts.push(w);
    if (!opts.includes(S.week)) opts.push(S.week);
    $('weekSel').innerHTML = opts.map(w => `<option value="${w}" ${w === S.week ? 'selected' : ''}>Week of ${wkEnd(w)}${w === cw ? ' (current)' : ''}</option>`).join('');
    $('nextWk').disabled = S.week >= cw;
    const n = S.entries.length, sub = S.entries.filter(locked).length, b = $('wkBadge');
    if (!n) { b.className = 'pill none'; b.textContent = 'No entries'; }
    else if (sub === n) { b.className = 'pill'; b.innerHTML = ic('lock') + 'Submitted'; }
    else if (sub) { b.className = 'pill part'; b.textContent = `Partially submitted ${sub}/${n}`; }
    else { b.className = 'pill open'; b.textContent = 'Open'; }
    $('unlockBtn').style.display = sub ? '' : 'none';
    $('resetDemo').style.display = NS.config.mode === 'mock' ? '' : 'none';
    const e = cur(); $('delBtn').disabled = !e || locked(e);
    const pend = S.entries.filter(x => !locked(x)), errs = pend.reduce((s, x) => s + count(x, 'error'), 0);
    $('submitBtn').disabled = !pend.length || errs > 0;
    $('submitTxt').textContent = errs ? `Fix ${errs} error${errs > 1 ? 's' : ''} to submit` : `Submit week (${pend.length})`;
  }

  function renderTabs() {
    $('zoneName').textContent = zone().name;
    $('list').innerHTML = S.entries.map(e => {
      const l = lvl(e), icon = { lock: 'lock', err: 'error', warn: 'warn', ok: 'check' }[l];
      return `<button class="item ${e.id === S.sel ? 'sel' : ''}" data-id="${e.id}" title="${esc(label(e))}"><span class="nm"><b>${esc(e.area || 'No area')}</b><span class="w">${esc(e.ward || 'No ward')}</span></span>${ic(icon, l)}</button>`;
    }).join('') || '<div class="hintline" style="border:0">No entries this week.</div>';
    const errs = S.entries.reduce((s, e) => s + count(e, 'error'), 0), warns = S.entries.reduce((s, e) => s + count(e, 'warning'), 0);
    $('stat').textContent = `${S.entries.length} entries · ${S.entries.filter(locked).length} submitted · ${errs} errors · ${warns} warnings`;
    const t = $('list').querySelector('.item.sel'); if (t) t.scrollIntoView({ block: 'nearest' });
  }

  // ---- ward <-> area: both lists show everything in the zone (from the organisation graph); whatever does not fit the other is greyed out ----
  const zoneWards = z => [...new Set(z.areas.flatMap(a => a.wards))].sort((x, y) => x.localeCompare(y));
  const areaByName = n => zone().areas.find(x => x.name === n);
  const stakeOf = w => (S.structure.stakes || []).find(k => k.wards.includes(w));
  // the ward was changed: keep the area if it covers the ward, else the covering area that overlaps most with the old one
  function fixAreaForWard(e) {
    const covering = zone().areas.filter(a => a.wards.includes(e.ward)), old = areaByName(e.area);
    if (!e.ward || !covering.length || (old && old.wards.includes(e.ward))) return;
    const overlap = a => old ? a.wards.filter(w => old.wards.includes(w)).length : 0;
    e.area = covering.reduce((best, a) => (overlap(a) > overlap(best) ? a : best), covering[0]).name;
  }
  // the area was changed: keep the ward if the area covers it, else the only ward, else a ward of the same stake, else none
  function fixWardForArea(e) {
    const a = areaByName(e.area); if (!a || a.wards.includes(e.ward)) return;
    const st = stakeOf(e.ward), same = st ? a.wards.filter(w => st.wards.includes(w)) : [];
    e.ward = a.wards.length === 1 ? a.wards[0] : same.length ? same[0] : '';
  }

  // who the form was submitted from; a warning when that is not the area's email or one of its missionaries
  function submitter(e) {
    if (e.source !== 'form' || !e.formEmail) return '';
    const bad = e.formEmailCheck === 'mismatch', note = {
      area: "This is the area's email.", missionary: 'This is a missionary assigned to the area.', unknown: 'Nothing on file to compare this with.',
      mismatch: "Not the area's email or any missionary assigned to this area."
    }[e.formEmailCheck] || '';
    return `<label class="${bad ? 'bad' : ''}">Submitted by<input class="stake" value="${esc(e.formEmail)}" disabled title="${esc(note)}"></label>`
      + (note ? `<div class="mailnote ${bad ? 'bad' : ''}">${bad ? ic('warn', 'ic') : ''}<span>${esc(note)}</span></div>` : '');
  }

  function renderProps() {
    const e = cur(); if (!e) { $('props').innerHTML = ''; return; }
    const lk = locked(e) ? 'disabled' : '', z = zone(), selArea = areaByName(e.area);
    // options that do not fit the other dropdown are greyed but still selectable: picking one adjusts the other (fixAreaForWard / fixWardForArea)
    const option = (value, selected, ok) => `<option value="${esc(value)}" class="${ok ? '' : 'off'}" ${selected ? 'selected' : ''}>${esc(value)}</option>`;
    const wards = zoneWards(z), areas = z.areas.map(a => a.name);
    const wOpts = ['<option value="">Select ward…</option>'].concat((e.ward && !wards.includes(e.ward) ? [option(e.ward, true, true)] : [])
      .concat(wards.map(w => option(w, w === e.ward, !selArea || selArea.wards.includes(w))))).join('');
    const aOpts = ['<option value="">Select area…</option>'].concat((e.area && !areas.includes(e.area) ? [option(e.area, true, true)] : [])
      .concat(z.areas.map(a => option(a.name, a.name === e.area, !e.ward || a.wards.includes(e.ward))))).join('');
    $('props').innerHTML = `
      <label>Date<input type="date" data-h="date" value="${esc(e.date)}" ${lk}></label>
      <label>Ward<select data-h="ward" ${lk}>${wOpts}</select></label>
      <label>Area<select data-h="area" ${lk}>${aOpts}</select></label>
      <label>Stake<input class="stake" value="${esc(e.stake)}" disabled></label>
      ${submitter(e)}`;
  }

  function renderGrid() {
    const e = cur();
    if (!e) { $('grid').innerHTML = '<div class="hintline" style="border:0">No entries for this week. Use “Add entry”.</div>'; return; }
    const lk = locked(e) ? 'disabled' : '';
    let h = `<div class="sheet"><div class="c rn"></div><div class="c ch">A</div>${[...COLS].map(c => `<div class="c ch">${c}</div>`).join('')}
      <div class="c rn">1</div><div class="c lab">Stat</div>${FIELDS.map(([, t]) => `<div class="c hd">${t}</div>`).join('')}`;
    M.forEach((m, i) => {
      h += `<div class="c rn">${i + 2}</div><div class="c lab${i % 2 ? ' z' : ''}">${esc(m.label)}</div>` + FIELDS.map(([f]) =>
        `<div class="c v${i % 2 ? ' z' : ''}" data-mark="${m.key}.${f}"><input type="text" inputmode="numeric" autocomplete="off" data-m="${m.key}" data-f="${f}" value="${esc(e.metrics[m.key][f])}" ${lk}></div>`).join('');
    });
    $('grid').innerHTML = h + `</div><div class="hintline">Right-click a cell (or press Shift+F10) for the calculated monthly, history and fill options. Arrow keys and Enter move between cells.</div>`;
  }

  function renderPanel() {
    const e = cur(); if (!e) { $('panel').innerHTML = ''; return; }
    if (locked(e)) { $('panel').innerHTML = `<div class="hd">Problems</div><div class="prob lock static">${ic('lock')}<span>Submitted by ${esc(e.submittedBy || '?')} on ${esc((e.submittedAt || '').slice(0, 10))}. Locked.</span></div>`; return; }
    const r = S.results[e.id], ne = count(e, 'error'), nw = count(e, 'warning');
    $('panel').innerHTML = `<div class="hd">Problems ${ne ? `<span class="cnt">${ne}</span>` : ''}${nw ? `<span class="cnt w">${nw}</span>` : ''}${!r.length ? '<span class="cnt z">0</span>' : ''}</div>` +
      (r.length ? r.map(i => `<button class="prob ${i.level}" data-field="${esc(i.field)}">${ic(i.level === 'error' ? 'error' : 'warn')}<span>${esc(i.msg)}</span>${i.level === 'warning' ? `<span class="dis" data-dis="${esc(dkey(e, i))}" title="Hide this warning until you sign out or close the browser">Dismiss</span>` : ''}</button>`).join('')
        : `<div class="prob ok static">${ic('check')}<span>${(S.muted[e.id] || []).length ? 'No open problems.' : 'No problems found.'}</span></div>`)
      + ((S.muted[e.id] || []).length ? `<div class="dismissed">${S.muted[e.id].length} dismissed</div>` + S.muted[e.id].map(i => `<div class="prob dim">${ic('warn')}<span>${esc(i.msg)}</span><span class="dis" data-undis="${esc(dkey(e, i))}">Restore</span></div>`).join('') : '');
  }

  function applyMarks() {
    const e = cur(); if (!e) return; const r = S.results[e.id] || [];
    document.querySelectorAll('#grid [data-mark]').forEach(el => {
      const hit = r.filter(i => i.field === el.dataset.mark); el.classList.remove('err', 'warn');
      if (hit.some(i => i.level === 'error')) el.classList.add('err'); else if (hit.length) el.classList.add('warn');
    });
    document.querySelectorAll('#props [data-h]').forEach(el => {
      const hit = r.filter(i => i.field === el.dataset.h); el.classList.remove('bad', 'badw');
      if (hit.some(i => i.level === 'error')) el.classList.add('bad'); else if (hit.length) el.classList.add('badw');
    });
  }

  function updateFormula() {
    const e = cur(), ref = $('ref'), t = $('ftxt');
    if (!e) { ref.innerHTML = ''; t.innerHTML = ''; return; }
    const r = S.results[e.id] || [];
    if (S.cell) {
      const { m, f } = S.cell, md = mDef(m), a1 = COLS[FIELDS.findIndex(x => x[0] === f)] + (M.indexOf(md) + 2);
      ref.innerHTML = `<b>${a1}</b><span>${esc(md.label)} · ${fLabel(f)}</span>`;
      const issue = r.find(i => i.field === `${m}.${f}`);
      if (f === 'mg') {
        t.innerHTML = `<span class="t-mute">Monthly goal: as reported by the area. It is not calculated from the weekly goals.</span>`;
      } else if (f === 'ma') {
        const bd = V.breakdown(e, S.history, m), entered = e.metrics[m][f], calc = bd[f], same = String(entered).trim() === String(calc);
        t.innerHTML = `${same ? ic('check', 't-ok') : ic('warn', 't-warn')}<span class="${same ? 't-ok' : 't-warn'}">Entered ${entered === '' ? 'blank' : esc(entered)} · Calculated ${calc}</span>` +
          `<span class="t-mute">${bd.snapshot ? 'snapshot: equals this week’s value' : `${bd.parts.length} earlier submitted week${bd.parts.length === 1 ? '' : 's'} + this week`} · right-click for details</span>`;
      } else if (issue) t.innerHTML = `${ic(issue.level === 'error' ? 'error' : 'warn', issue.level === 'error' ? 't-err' : 't-warn')}<span class="${issue.level === 'error' ? 't-err' : 't-warn'}">${esc(issue.msg)}</span>`;
      else t.innerHTML = '<span class="t-mute">Right-click for history of this stat for this ward.</span>';
    } else if (S.prop) {
      ref.innerHTML = `<b>Entry</b><span>${esc({ date: 'Date', ward: 'Ward', area: 'Area' }[S.prop])}</span>`;
      const issue = r.find(i => i.field === S.prop);
      t.innerHTML = issue ? `<span class="${issue.level === 'error' ? 't-err' : 't-warn'}">${esc(issue.msg)}</span>` : '';
    } else { ref.innerHTML = `<b>—</b><span>${esc(label(e))}</span>`; t.innerHTML = '<span class="t-mute">Select a cell. Right-click it for the calculated monthly, history and fill options.</span>'; }
  }

  /* ---------- cell helpers ---------- */
  const cellInput = (m, f) => document.querySelector(`#grid input[data-m="${CSS.escape(m)}"][data-f="${f}"]`);
  function focusCell(r, c) {
    r = Math.max(0, Math.min(M.length - 1, r)); c = Math.max(0, Math.min(3, c));
    const i = cellInput(M[r].key, FIELDS[c][0]); if (i && !i.disabled) { i.focus(); i.select(); } else if (i) i.focus();
  }
  const persist = async e => { try { await NS.api.saveEntry(e); } catch (err) { alert('Save failed: ' + err.message); } };
  async function changeAndKeep(fn) {
    const e = cur(); if (!e || locked(e)) return; const keep = S.cell; fn(e); await persist(e);
    validateAll(); renderToolbar(); renderTabs(); renderGrid(); renderPanel(); applyMarks();
    if (keep) { const i = cellInput(keep.m, keep.f); if (i) i.focus(); } updateFormula();
  }

  /* ---------- context menu ---------- */
  function openCtx(x, y, input) {
    const e = cur(); if (!e) return; const m = input.dataset.m, f = input.dataset.f, md = mDef(m), lk = locked(e), isM = f === 'ma' || f === 'mg';
    S.cell = { m, f }; updateFormula(); const bd = V.breakdown(e, S.history, m);
    const items = [
      { id: 'calc', icon: 'calc', label: `Show monthly actual calculation for ${md.label}…` },
      { id: 'hist', icon: 'history', label: `Show ${md.label} history for this ward…` }, '-',
      { id: 'use', icon: 'fill', label: f === 'ma' ? `Use calculated value (${bd.ma})` : 'Use calculated value', dis: lk || f !== 'ma' },
      { id: 'useRow', icon: 'fill', label: `Use calculated monthly actual for ${md.label}`, dis: lk },
      { id: 'useAll', icon: 'fill', label: 'Fill all monthly actuals from calculated', dis: lk }, '-',
      { id: 'clear', icon: 'clear', label: 'Clear cell', dis: lk }
    ];
    const c = $('ctx');
    c.innerHTML = items.map(i => i === '-' ? '<hr>' : `<button data-act="${i.id}" ${i.dis ? 'disabled' : ''}>${ic(i.icon)}<span>${esc(i.label)}</span></button>`).join('');
    c.hidden = false; c.style.left = Math.min(x, innerWidth - c.offsetWidth - 6) + 'px'; c.style.top = Math.min(y, innerHeight - c.offsetHeight - 6) + 'px';
  }
  const closeCtx = () => { $('ctx').hidden = true; };

  async function ctxAct(act) {
    closeCtx(); const e = cur(), c = S.cell; if (!e || !c) return;
    if (act === 'calc' || act === 'hist') return openInsight(c.m, act);
    if (act === 'use') await changeAndKeep(x => { x.metrics[c.m][c.f] = String(V.breakdown(x, S.history, c.m)[c.f]); });
    if (act === 'useRow') await changeAndKeep(x => { const b = V.breakdown(x, S.history, c.m); x.metrics[c.m].ma = String(b.ma); });
    if (act === 'useAll') await changeAndKeep(x => M.forEach(m => { const b = V.breakdown(x, S.history, m.key); x.metrics[m.key].ma = String(b.ma); }));
    if (act === 'clear') await changeAndKeep(x => { x.metrics[c.m][c.f] = ''; });
  }

  /* ---------- calculated / history popup ---------- */
  function openInsight(key, pivot) {
    const e = cur(), md = mDef(key); if (!e) return;
    $('inTitle').textContent = `${md.label}${md.snapshot ? ' (snapshot)' : ''} · ${e.ward || 'no ward selected'}`;
    $('inSub').textContent = `${e.area || 'no area'} · week of ${wkEnd(S.week)}`;
    const show = p => {
      document.querySelectorAll('#inPivot button').forEach(b => b.classList.toggle('on', b.dataset.p === p));
      $('inBody').innerHTML = p === 'calc' ? calcHtml(e, md) : histHtml(e, md);
    };
    $('inPivot').onclick = ev => { const b = ev.target.closest('button'); if (b) show(b.dataset.p); };
    show(pivot); if (!$('insight').open) $('insight').showModal();
  }

  function calcHtml(e, md) {
    const bd = V.breakdown(e, S.history, md.key), ev = e.metrics[md.key];
    const entered = f => { const same = String(ev[f]).trim() === String(bd[f]); return `${ev[f] === '' ? '—' : esc(ev[f])}${f === 'mg' ? '' : ic(same ? 'check' : 'error', same ? 't-ok' : 't-err')}`; };
    let h = '';
    if (bd.snapshot) h += `<div class="note snap"><b>${esc(md.label)} is a snapshot.</b> The monthly figure is the number at the end of the period, so it equals the latest weekly value. Nothing is added up.</div>`;
    h += `<table class="mini"><tr><th></th><th>Actual</th><th>Weekly goal</th></tr>`;
    if (!bd.snapshot) h += bd.parts.map(p => `<tr><td>Week of ${wkEnd(p.date)}</td><td>${p.wa}</td><td>${p.wg}</td></tr>`).join('');
    h += `<tr class="me"><td>This week (${U.isDate(e.date) ? wkEnd(e.date) : '?'})</td><td>${bd.thisWk.wa}</td><td>${bd.thisWk.wg}</td></tr>`;
    h += `<tr class="tot"><td>${bd.snapshot ? 'Calculated monthly actual' : 'Calculated monthly actual (sum)'}</td><td>${bd.ma}</td><td>—</td></tr>`;
    h += `<tr class="ent"><td>Entered monthly (goal as reported)</td><td>${entered('ma')}</td><td>${entered('mg')}</td></tr></table>`;
    if (!bd.snapshot) h += `<p class="note">${bd.parts.length} earlier submitted week${bd.parts.length === 1 ? '' : 's'} found this month for ${esc(e.ward || 'this ward')}.</p>`;
    if (!locked(e)) h += `<menu><button class="btn btn-primary" onclick="NS._useRow('${esc(md.key)}')">Use calculated values</button></menu>`;
    return h;
  }
  NS._useRow = async key => { S.cell = { m: key, f: 'ma' }; $('insight').close(); await ctxAct('useRow'); };

  function histHtml(e, md) {
    const k = md.key, rows = S.history.filter(h => NS.validation.samePlace(h, e)).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 12);
    const pts = rows.slice().reverse().map(h => ({ d: h.date, a: +h.metrics[k].wa || 0, g: +h.metrics[k].wg || 0 }));
    pts.push({ d: e.date, a: +e.metrics[k].wa || 0, g: +e.metrics[k].wg || 0, now: true });
    const mx = Math.max(1, ...pts.map(p => Math.max(p.a, p.g))), W = 600, H = 100, bw = W / pts.length;
    const bars = pts.map((p, i) => { const h = p.a / mx * (H - 14), x = i * bw + 5, w = bw - 10, gy = H - p.g / mx * (H - 14);
      return `<rect class="b${p.now ? ' now' : ''}" x="${x}" y="${H - h}" width="${w}" height="${h}"/><rect class="g" x="${x - 2}" y="${gy - 1.5}" width="${w + 4}" height="3"/>`; }).join('');
    let h = `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><line class="base" x1="0" y1="${H}" x2="${W}" y2="${H}"/>${bars}</svg>
      <div class="t-mute" style="font-size:12px;margin-bottom:8px">Bars: weekly actual (teal = this week). Amber ticks: weekly goal.</div>
      <table class="mini"><tr><th>Week of</th><th>Weekly A</th><th>Weekly G</th><th>Monthly A</th><th>Monthly G</th></tr>
      <tr class="me"><td>This week</td><td>${esc(e.metrics[k].wa) || '—'}</td><td>${esc(e.metrics[k].wg) || '—'}</td><td>${esc(e.metrics[k].ma) || '—'}</td><td>${esc(e.metrics[k].mg) || '—'}</td></tr>`;
    h += rows.map(r => `<tr><td>${wkEnd(r.date)}</td><td>${esc(r.metrics[k].wa)}</td><td>${esc(r.metrics[k].wg)}</td><td>${esc(r.metrics[k].ma)}</td><td>${esc(r.metrics[k].mg)}</td></tr>`).join('');
    return h + '</table>' + (rows.length ? '' : '<p class="note">No submitted history found for this ward in the last 13 weeks.</p>');
  }

  /* ---------- events ---------- */
  function bind() {
    $('list').onclick = ev => { const b = ev.target.closest('.item'); if (b) { S.sel = b.dataset.id; S.cell = null; S.prop = null; renderAll(); } };
    $('panel').onclick = ev => {
      const d = ev.target.closest('[data-dis],[data-undis]');
      if (d) { S.dismissedKeys = S.dismissedKeys || loadDismissed(); if (d.dataset.dis) S.dismissedKeys.add(d.dataset.dis); else S.dismissedKeys.delete(d.dataset.undis); saveDismissed(); refresh(); return; }
      const b = ev.target.closest('.prob[data-field]'); if (!b) return; const f = b.dataset.field;
      const el = f.includes('.') ? cellInput(...f.split('.')) : document.querySelector(`#props [data-h="${f}"]`);
      if (el) { el.focus(); if (el.select) el.select(); }
    };
    const onEdit = ev => {
      const e = cur(), t = ev.target; if (!e || locked(e)) return;
      if (t.dataset.m) e.metrics[t.dataset.m][t.dataset.f] = t.value;
      else if (t.dataset.h === 'date') e.date = t.value;
      else return;
      refresh();
    };
    const onChange = ev => {
      const e = cur(), t = ev.target; if (!e || locked(e)) return;
      if (t.dataset.h === 'ward') { e.ward = t.value; fixAreaForWard(e); e.areaId = e.wardId = ''; e.stake = (stakeOf(e.ward) || {}).name || ''; refresh(); renderProps(); }
      if (t.dataset.h === 'area') { e.area = t.value; fixWardForArea(e); e.areaId = e.wardId = ''; e.stake = (stakeOf(e.ward) || {}).name || ''; refresh(); renderProps(); }
      if (t.dataset.m || t.dataset.h) persist(e);
    };
    for (const id of ['grid', 'props']) { $(id).addEventListener('input', onEdit); $(id).addEventListener('change', onChange); }
    $('grid').addEventListener('focusin', ev => { const t = ev.target; if (t.dataset.m) { S.cell = { m: t.dataset.m, f: t.dataset.f }; S.prop = null; updateFormula(); } });
    $('props').addEventListener('focusin', ev => { S.cell = null; S.prop = ev.target.dataset.h || null; updateFormula(); });
    $('grid').addEventListener('keydown', ev => {
      const t = ev.target; if (!t.dataset.m) return;
      const r = M.findIndex(x => x.key === t.dataset.m), c = FIELDS.findIndex(x => x[0] === t.dataset.f); let nr = r, nc = c;
      if (ev.key === 'ContextMenu' || (ev.shiftKey && ev.key === 'F10')) { ev.preventDefault(); const b = t.getBoundingClientRect(); openCtx(b.left + 30, b.bottom - 4, t); return; }
      if (ev.key === 'ArrowDown' || (ev.key === 'Enter' && !ev.shiftKey)) nr++;
      else if (ev.key === 'ArrowUp' || (ev.key === 'Enter' && ev.shiftKey)) nr--;
      else if (ev.key === 'ArrowLeft' && t.selectionStart === 0 && t.selectionEnd === 0) nc--;
      else if (ev.key === 'ArrowRight' && t.selectionStart === t.value.length && t.selectionEnd === t.value.length) nc++;
      else return;
      ev.preventDefault(); focusCell(nr, nc);
    });
    $('grid').addEventListener('contextmenu', ev => { const i = ev.target.closest('.c.v')?.querySelector('input'); if (!i) return; ev.preventDefault(); i.focus(); openCtx(ev.clientX, ev.clientY, i); });
    $('ctx').onclick = ev => { const b = ev.target.closest('button[data-act]'); if (b && !b.disabled) ctxAct(b.dataset.act); };
    document.addEventListener('mousedown', ev => { if (!ev.target.closest('#ctx')) closeCtx(); });
    document.addEventListener('keydown', ev => { if (ev.key === 'Escape') closeCtx(); });
    addEventListener('resize', closeCtx); $('grid').addEventListener('scroll', closeCtx);
    $('inX').onclick = () => $('insight').close();

    const add = async () => {
      const t = U.todayLocal(), date = t >= S.week && t <= weekEnd() ? t : S.week;
      const e = { id: U.uid(), zoneId: S.zoneId, area: '', ward: '', date, source: 'manual', status: 'pending', notes: '',
        metrics: Object.fromEntries(M.map(m => [m.key, { wa: '', wg: '', ma: '', mg: '' }])) };
      await NS.api.createEntry(e); S.sel = e.id; await loadWeek();
    };
    $('addBtn').onclick = add;
    $('delBtn').onclick = async () => {
      const e = cur(); if (!e) return;
      if (await confirmDlg('Delete entry', `Delete the entry for <b>${esc(label(e))}</b>? This cannot be undone.`, 'Delete', true)) { await NS.api.deleteEntry(e.id); S.sel = null; await loadWeek(); }
    };
    const go = async w => { S.week = w; S.sel = null; await loadWeek(); };
    $('weekSel').onchange = ev => go(ev.target.value); $('prevWk').onclick = () => go(U.addDays(S.week, -7)); $('nextWk').onclick = () => go(U.addDays(S.week, 7));
    $('zoneSel').onchange = ev => { S.zoneId = ev.target.value; S.sel = null; loadWeek(); };
    $('resetDemo').onclick = async () => { await NS.api.resetDemo(); S.sel = null; await loadWeek(); };
    $('submitBtn').onclick = async () => {
      const pend = S.entries.filter(e => !locked(e));
      const warns = pend.flatMap(e => S.results[e.id].filter(i => i.level === 'warning').map(i => `<li>${esc(label(e))}: ${esc(i.msg)}</li>`));
      const msg = `Submit <b>${pend.length}</b> entr${pend.length === 1 ? 'y' : 'ies'} for the week of ${wkEnd(S.week)}? They will be locked.` +
        (warns.length ? `<p>${warns.length} warning(s) will be submitted as they are:</p><ul style="max-height:200px;overflow:auto;padding-left:18px">${warns.join('')}</ul>` : '');
      if (!(await confirmDlg('Submit week', msg, 'Submit'))) return;
      try { await NS.api.submitWeek({ zoneId: S.zoneId, weekStart: S.week, ids: pend.map(e => e.id) }); await loadWeek(); }
      catch (err) { alert('Submit failed: ' + err.message); }
    };
    $('unlockBtn').onclick = async () => {
      if (!(await confirmDlg('Unlock week', 'Make this week’s submitted key indicators editable again? (The backend should require a reason and write an audit log.)', 'Unlock', true))) return;
      await NS.api.unlockWeek({ zoneId: S.zoneId, weekStart: S.week, reason: '' }); await loadWeek();
    };
  }
  init();
})();
