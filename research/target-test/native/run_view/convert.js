'use strict';
// DTM → Lua conversion page. The server analyses uploads and runs conversion
// jobs (lua_convert.py); this page only collects the request and shows state.

const Core = (() => {
  // The result screen shows 99*subframes//59 hundredths (gm_1601.c), so only
  // these 60 values of the 100 can be a real completion time.
  const SHOWN = new Set(Array.from({ length: 60 }, (_, sf) => Math.floor((99 * sf) / 59)));

  function parseTime(text) {
    const value = String(text ?? '').trim();
    if (!value) return { ok: false, reason: '' };
    if (!/^\d{1,3}(\.\d{1,2})?$/.test(value)) return { ok: false, reason: 'Enter seconds like 9.63' };
    const [whole, frac = ''] = value.split('.');
    const cs = Number(whole) * 100 + Number((frac + '00').slice(0, 2));
    if (cs <= 0) return { ok: false, reason: 'The time must be positive' };
    if (!SHOWN.has(cs % 100)) return { ok: false, reason: `The game timer cannot show .${String(cs % 100).padStart(2, '0')}; check the time` };
    return { ok: true, cs, text: `${Math.floor(cs / 100)}.${String(cs % 100).padStart(2, '0')}` };
  }

  // A choice made on this page wins, then what the movie shows (C-stick use),
  // then what this browser chose last time, then the registry default.
  function defaultExtras(extras, analysis, remembered = {}, explicit = {}) {
    const out = {};
    for (const extra of extras) {
      if (explicit[extra.id] !== undefined) out[extra.id] = explicit[extra.id];
      else if (extra.id === 'cstick' && analysis) out[extra.id] = cstickCount(analysis) > 0;
      else if (remembered[extra.id] !== undefined) out[extra.id] = remembered[extra.id];
      else out[extra.id] = Boolean(extra.default);
    }
    return out;
  }

  function cstickCount(analysis) {
    const groups = analysis && analysis.cstick_groups;
    return Array.isArray(groups) ? groups.length : Number(groups || 0);
  }

  function centiseconds(endpoint) {
    return endpoint.timer_seconds * 100 + Math.floor((99 * endpoint.timer_subframes) / 59);
  }

  function describe(endpoint) {
    if (!endpoint) return '';
    if (endpoint.outcome === 6 && endpoint.remaining_slots.length === 0) {
      const cs = centiseconds(endpoint);
      return `completed at ${Math.floor(cs / 100)}.${String(cs % 100).padStart(2, '0')}`;
    }
    return `${10 - endpoint.remaining_slots.length} targets by tick ${endpoint.scene_ticks}`;
  }

  function stateClass(state) {
    return { ready: 'ok', blocked: 'bad', interrupted: 'warn' }[state] || 'info';
  }

  return { parseTime, defaultExtras, cstickCount, centiseconds, describe, stateClass };
})();

if (typeof module !== 'undefined') module.exports = Core;

if (typeof document !== 'undefined') (() => {
  const $ = (id) => document.getElementById(id);
  const el = (tag, attrs = {}, ...children) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === 'class') node.className = v;
      else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
      else if (v === true) node.setAttribute(k, '');
      else if (v !== false && v != null) node.setAttribute(k, v);
    }
    for (const c of children.flat()) if (c != null) node.append(c instanceof Node ? c : String(c));
    return node;
  };
  const fill = (node, ...kids) => node.replaceChildren(...kids.flat().filter((k) => k != null));
  const store = {
    get(k) { try { return localStorage.getItem('run-view:' + k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem('run-view:' + k, v); } catch (e) { /* private window */ } },
  };
  const ACTIVE = new Set(['queued', 'preparing', 'extracting', 'verifying']);
  const THEMES = ['auto', 'light', 'dark'];
  const S = { options: null, upload: null, explicit: {}, current: null, timer: null, rows: [] };

  async function api(path, init) {
    const response = await fetch(path, init);
    const value = await response.json().catch(() => ({ error: response.statusText }));
    if (!response.ok || value.error) throw new Error(value.error || response.statusText);
    return value;
  }

  function setStatus(text, error = false) {
    $('status').textContent = text;
    $('status').className = error ? 'error' : 'muted';
  }

  function remembered() {
    try { return JSON.parse(store.get('convert:extras') || '{}'); } catch (e) { return {}; }
  }

  // ---- form ---------------------------------------------------------------

  function fillPairings() {
    const pairings = S.options.pairings;
    const fighters = [...new Set(pairings.map((p) => p.fighter))];
    const fighter = $('fighter').value || store.get('convert:fighter') || fighters[0];
    fill($('fighter'), fighters.map((f) => el('option', { value: f, selected: f === fighter }, f)));
    fillCourses();
  }

  function fillCourses() {
    const fighter = $('fighter').value;
    const courses = S.options.pairings.filter((p) => p.fighter === fighter).map((p) => p.course);
    const wanted = $('course').value || store.get('convert:course');
    const course = courses.includes(wanted) ? wanted : (courses.includes(`${fighter}-targets`) ? `${fighter}-targets` : courses[0]);
    fill($('course'), courses.map((c) => el('option', { value: c, selected: c === course }, c)));
  }

  function renderExtras() {
    const chosen = Core.defaultExtras(S.options.extras, S.upload && S.upload.analysis, remembered(), S.explicit);
    fill($('extras'), S.options.extras.map((extra) => el('label', {},
      el('input', { type: 'checkbox', checked: chosen[extra.id], 'data-extra': extra.id,
        onchange: (e) => { S.explicit[extra.id] = e.target.checked; } }),
      extra.name,
      extra.id === 'cstick' && S.upload && Core.cstickCount(S.upload.analysis) > 0
        ? el('span', { class: 'badge info' }, 'used in movie') : null)));
  }

  function selectedExtras() {
    return [...document.querySelectorAll('#extras input[data-extra]')].filter((i) => i.checked).map((i) => i.dataset.extra);
  }

  function checkTime() {
    const parsed = Core.parseTime($('time').value);
    $('time').classList.toggle('invalid', !parsed.ok && Boolean(parsed.reason));
    $('time-note').textContent = parsed.reason || '';
    updateSubmit();
    return parsed;
  }

  function updateSubmit() {
    const ready = S.upload && Core.parseTime($('time').value).ok && $('fighter').value && $('course').value;
    $('submit').disabled = !ready;
    $('submit-note').textContent = S.upload ? '' : 'Upload a movie first';
  }

  function integer(id) {
    const text = $(id).value.trim();
    if (!text) return null;
    if (!/^\d+$/.test(text)) throw new Error(`${$(id).getAttribute('aria-label') || id} must be a whole number`);
    return Number(text);
  }

  function overrides() {
    const out = {};
    for (const key of ['port', 'rate']) if ($(key).value) out[key] = Number($(key).value);
    const start = integer('start');
    if (start !== null) out.start = start;
    const lo = integer('window-lo'), hi = integer('window-hi');
    if ((lo === null) !== (hi === null)) throw new Error('Enter both ends of the start window');
    if (lo !== null) out.start_window = [lo, hi];
    if ($('origin').value.trim()) out.origin = $('origin').value.trim();
    return out;
  }

  // ---- upload -------------------------------------------------------------

  async function onFile() {
    const file = $('file').files[0];
    S.upload = null;
    fill($('analysis'));
    renderExtras();
    updateSubmit();
    if (!file) return;
    if (file.size > S.options.max_upload_bytes) {
      fill($('analysis'), el('p', { class: 'error' }, `This file is ${file.size} bytes; the limit is ${S.options.max_upload_bytes}.`));
      return;
    }
    setStatus('Uploading and analysing…');
    try {
      const value = await api('/api/dtm', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
      S.upload = { ...value, name: file.name };
      renderAnalysis();
      renderExtras();
      setStatus('');
    } catch (error) {
      fill($('analysis'), el('p', { class: 'error' }, error.message));
      setStatus('Upload failed', true);
    }
    updateSubmit();
  }

  function renderAnalysis() {
    const a = S.upload.analysis;
    const origin = a.origin_neutral ? 'neutral'
      : `stick ${a.origin[3]},${a.origin[4]} · C ${a.origin[5]},${a.origin[6]} · triggers ${a.origin[1]},${a.origin[2]} (inputs re-centred)`;
    const rows = [
      ['Movie', `${S.upload.name} · ${a.groups} poll groups`],
      ['Player port', a.needs_port ? `unclear (activity ${JSON.stringify(a.activity)}): choose it under Overrides` : `${a.port}`],
      ['Polls per frame', `${a.rate}`],
      ['Controller origin', origin],
      ['Character select', a.start_anchor === null ? 'no Start press found: enter the gameplay start' : `last Start at poll group ${a.start_anchor}`],
      ['First input', a.first_input === null ? 'none' : `poll group ${a.first_input}`],
      ['C-stick', Core.cstickCount(a) ? `used on ${Core.cstickCount(a)} poll groups` : 'not used'],
    ];
    fill($('analysis'),
      el('h3', {}, 'Detected'),
      el('dl', { class: 'kv' }, rows.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)])),
      a.warnings.length ? el('ul', { class: 'warnings' }, a.warnings.map((w) => el('li', {}, w))) : null);
  }

  async function submit(retry = false, request = null) {
    try {
      const time = checkTime();
      const body = request ? { request, retry } : {
        request: { dtm: S.upload.sha256, fighter: $('fighter').value, course: $('course').value, time: time.text,
          extras: selectedExtras(), overrides: overrides() },
        label: S.upload.name.slice(0, 80), retry,
      };
      if (!request) {
        store.set('convert:fighter', body.request.fighter);
        store.set('convert:course', body.request.course);
        store.set('convert:extras', JSON.stringify(Object.fromEntries(S.options.extras.map((x) => [x.id, body.request.extras.includes(x.id)]))));
      }
      setStatus('Submitting…');
      const value = await api('/api/conversions', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      setStatus('');
      open(value.id);
      loadList();
    } catch (error) {
      setStatus(error.message, true);
    }
  }

  // ---- jobs ---------------------------------------------------------------

  async function open(id) {
    clearTimeout(S.timer);
    S.current = id;
    history.replaceState(null, '', '#id=' + id);
    markCurrent();
    try {
      const value = await api('/api/conversions?id=' + encodeURIComponent(id));
      if (S.current !== id) return;
      renderJob(value);
      if (ACTIVE.has(value.state)) S.timer = setTimeout(() => open(id), 2000);
      else loadList();
    } catch (error) {
      fill($('job-body'), el('p', { class: 'error' }, error.message));
    }
  }

  function renderJob(v) {
    const request = v.request || {};
    const plan = v.plan || {};
    const candidates = v.candidates || [];
    const ready = v.state === 'ready' && v.outcome_verified;
    const codes = (request.extras || []).map((id) => (S.options.extras.find((x) => x.id === id) || { name: id }).name);
    fill($('job-body'),
      el('div', { class: 'state' }, el('span', { class: 'badge ' + Core.stateClass(v.state) }, v.state),
        el('span', { class: 'message' }, v.message)),
      ready ? el('p', {}, el('a', { class: 'download', href: '/api/conversions/download?id=' + v.id }, 'Download Lua'),
        el('span', { class: 'note' }, ' Verified in Dolphin against the claimed time (source playback and an independent replay). Not native or capture evidence.')) : null,
      ready && v.pre_frames ? el('p', {}, el('a', { class: 'download', href: '/api/conversions/input-runner?id=' + v.id }, 'Download input_runner.lua'),
        el('span', { class: 'note' }, ` The recording holds input in the ${v.pre_frames} tick${v.pre_frames === 1 ? '' : 's'} before run start; the table's pre field carries ${v.pre_frames === 1 ? 'it' : 'them'}. Only this patched input_runner.lua plays pre.`)) : null,
      ['blocked', 'interrupted'].includes(v.state) && request.dtm
        ? el('p', {}, el('button', { onclick: () => submit(true, request) }, 'Retry')) : null,
      el('dl', { class: 'kv' }, [
        ['Movie', v.label || request.dtm], ['Pairing', `${request.fighter || '?'} on ${request.course || '?'}`],
        ['Claimed time', request.time], ['Extra codes', codes.length ? codes.join(', ') : 'none'],
        ['Expected', plan.expected ? `${plan.expected.match_frames} frames, completion on scene tick ${plan.expected.scene_ticks}` : null],
        ['Gameplay start', v.start != null ? `poll group ${v.start} (port ${v.port}, ${v.rate} poll${v.rate === 1 ? '' : 's'} per frame)` : null],
        ['Overrides', request.overrides && Object.keys(request.overrides).length ? JSON.stringify(request.overrides) : null],
      ].filter(([, value]) => value != null).flatMap(([k, value]) => [el('dt', {}, k), el('dd', {}, value)])),
      (v.warnings || []).length ? el('ul', { class: 'warnings' }, v.warnings.map((w) => el('li', {}, w))) : null,
      candidates.length ? el('div', { class: 'panel' }, el('h3', {}, 'Starts tried'),
        el('table', { class: 'compact' }, el('thead', {}, el('tr', {}, el('th', {}, 'Start'), el('th', {}, 'Result'))),
          el('tbody', {}, candidates.map((row) => el('tr', {}, el('td', {}, row.start),
            el('td', {}, row.skipped ? `skipped: ${row.skipped}` : Core.describe(row.endpoint))))))) : null,
      (v.transforms || []).length ? el('div', { class: 'panel' }, el('h3', {}, 'Input changes'),
        el('ul', {}, v.transforms.map((t) => el('li', {}, `${t.kind.replaceAll('_', ' ')}: ticks ${t.first_tick}–${t.last_tick} (${t.ticks})`)))) : null,
      v.verification ? el('div', { class: 'panel' }, el('h3', {}, 'Verification'),
        el('dl', { class: 'kv' }, ['expected', 'source', 'replay'].flatMap((k) => [el('dt', {}, k), el('dd', {}, Core.describe(v.verification[k]))]))) : null);
  }

  async function loadList() {
    try {
      const value = await api('/api/conversions');
      S.rows = value.conversions;
      fill(document.querySelector('#conversions tbody'), S.rows.length ? S.rows.map((row) => {
        const request = row.request || {};
        return el('tr', { 'data-id': row.id, onclick: () => open(row.id) },
          el('td', { class: 'label', title: row.label || row.id }, row.label || (row.id || '').slice(0, 12)),
          el('td', {}, request.fighter ? `${request.fighter} / ${request.course}` : ''),
          el('td', { class: 'num' }, request.time || ''),
          el('td', {}, el('span', { class: 'badge ' + Core.stateClass(row.state) }, row.state)),
          el('td', { class: 'muted' }, row.created ? new Date(row.created * 1000).toLocaleString() : ''));
      }) : [el('tr', {}, el('td', { colspan: 5, class: 'muted' }, 'No conversions yet'))]);
      markCurrent();
    } catch (error) {
      setStatus(error.message, true);
    }
  }

  function markCurrent() {
    for (const row of document.querySelectorAll('#conversions tbody tr')) row.classList.toggle('current', row.dataset.id === S.current);
  }

  function setTheme(theme) {
    if (theme === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = theme;
    $('theme').textContent = theme;
    store.set('theme', theme);
  }

  async function init() {
    setTheme(store.get('theme') || 'auto');
    $('theme').addEventListener('click', () => setTheme(THEMES[(THEMES.indexOf($('theme').textContent) + 1) % THEMES.length]));
    try {
      S.options = await api('/api/conversions/options');
    } catch (error) {
      setStatus(error.message, true);
      return;
    }
    fillPairings();
    renderExtras();
    $('fighter').addEventListener('change', () => { fillCourses(); updateSubmit(); });
    $('course').addEventListener('change', updateSubmit);
    $('time').addEventListener('input', checkTime);
    $('file').addEventListener('change', onFile);
    $('submit').addEventListener('click', () => submit(false));
    $('refresh').addEventListener('click', loadList);
    updateSubmit();
    await loadList();
    const match = location.hash.match(/^#id=([0-9a-f]{64})$/);
    if (match) open(match[1]);
  }

  init();
})();
