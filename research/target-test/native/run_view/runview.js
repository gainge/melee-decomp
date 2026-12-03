'use strict';
// Run viewer. The playback document (run_view.py, btt.run-view.v1) carries
// the engine's own per-tick fighter state, items and collision lines; this
// page only draws them. Core is the part the tests run under node.

const Core = (() => {
  const FLOOR = 1, CEILING = 2, RIGHT_WALL = 4, LEFT_WALL = 8, MATO = 209;

  // The line set on a tick: the first tick's lines with every recorded
  // change up to that tick applied (run_view.compress_lines).
  function linesAt(compressed, tick) {
    const lines = compressed.initial.map((l) => l.slice());
    for (const [t, index, x0, y0, x1, y1, enabled] of compressed.changes) {
      if (t > tick) break;
      lines[index][0] = x0; lines[index][1] = y0; lines[index][2] = x1; lines[index][3] = y1; lines[index][6] = enabled;
    }
    return lines;
  }

  // The score's units from the match timer (route.RouteResult.centiseconds).
  const centiseconds = (seconds, subframes) => seconds * 100 + Math.floor(99 * subframes / 59);
  function clock(seconds, subframes) {
    const cs = centiseconds(seconds, subframes);
    return `${Math.floor(cs / 100)}.${String(cs % 100).padStart(2, '0')}`;
  }
  const clockOfCs = (cs) => (cs == null ? '' : `${Math.floor(cs / 100)}.${String(cs % 100).padStart(2, '0')}`);

  // The nearest break strictly after (dir > 0) or before (dir < 0) a tick.
  function nextBreak(breaks, tick, dir) {
    const ticks = breaks.map((b) => b[0]);
    if (dir > 0) return ticks.find((t) => t > tick) ?? null;
    const before = ticks.filter((t) => t < tick);
    return before.length ? before[before.length - 1] : null;
  }

  // A run's time as the page ranks it: the replay's, else the claim's.
  function timeOf(row) {
    const replay = row.replay && row.replay.centiseconds != null ? row.replay : null;
    if (replay) return { centiseconds: replay.centiseconds, frames: replay.match_frames, source: 'replay' };
    const claim = row.claimed;
    if (claim && claim.centiseconds != null) return { centiseconds: claim.centiseconds, frames: claim.match_frames, source: 'claim' };
    return null;
  }
  const pairing = (row) => `${row.fighter}/${row.course}`;

  // The fastest completed run of each pairing, by id.
  function bestPerPairing(rows) {
    const best = new Map();
    for (const row of rows) {
      const time = timeOf(row);
      if (!time || row.error || !row.fighter) continue;
      const key = pairing(row) + (row.ibg ? '/ibg' : '');
      if (!best.has(key) || time.centiseconds < timeOf(best.get(key)).centiseconds) best.set(key, row);
    }
    return new Set([...best.values()].map((r) => r.id));
  }

  // Evidence status as a badge class: matched (ok), captured (info), a
  // divergence (bad), prediction (dim).
  function evidenceKind(status) {
    if (!status) return 'dim';
    if (status.startsWith('matched')) return 'ok';
    if (status === 'captured') return 'info';
    if (status === 'prediction') return 'dim';
    return 'bad';
  }
  function motionLabel(names, id) {
    const name = names && names[String(id)];
    return name ? `${name} (${id})` : `motion ${id}`;
  }

  return { FLOOR, CEILING, RIGHT_WALL, LEFT_WALL, MATO, linesAt, centiseconds, clock, clockOfCs, nextBreak, timeOf, pairing,
    bestPerPairing, evidenceKind, motionLabel };
})();

if (typeof module === 'object' && module.exports) module.exports = Core;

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
  const fmt = (v, d = 2) => (typeof v === 'number' ? (Number.isInteger(v) ? String(v) : v.toFixed(d)) : String(v ?? ''));
  const store = {
    get(k) { try { return localStorage.getItem('run-view:' + k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem('run-view:' + k, v); } catch (e) { /* private window */ } },
  };
  const KIND_VAR = { 1: '--floor', 2: '--ceiling', 4: '--rwall', 8: '--lwall' };
  const LAYERS = [['trail', 'Trail', true], ['labels', 'Labels', true], ['hitareas', 'Hit areas', true],
    ['hazards', 'Hazards', true], ['frame', 'Blast zone', true], ['velocity', 'Velocity', false], ['grid', 'Grid', true]];

  const S = {
    index: null, rows: [], current: null, doc: null, tick: 0, playing: false, speed: 1, last: 0, carry: 0,
    view: { cx: 0, cy: 0, scale: 2 }, follow: false, dirty: true, colors: {}, lineCache: null, pollTimer: null,
    layers: Object.fromEntries(LAYERS.map(([k, , d]) => [k, d])),
    filters: { fighter: '', course: '', status: '', sort: 'time', text: '', registered: false, complete: false, dupes: false },
  };
  try { Object.assign(S.layers, JSON.parse(store.get('layers') || '{}')); } catch (e) { /* defaults */ }
  try { Object.assign(S.filters, JSON.parse(store.get('filters') || '{}')); } catch (e) { /* defaults */ }

  // ---- data ---------------------------------------------------------------

  async function api(path, params = {}) {
    const query = new URLSearchParams(params).toString();
    const response = await fetch(path + (query ? '?' + query : ''));
    const value = await response.json();
    if (!response.ok || value.error) throw new Error(value.error || response.statusText);
    return value;
  }

  function setStatus(text, error = false) {
    $('status').textContent = text;
    $('status').className = error ? 'error' : 'muted';
  }

  let indexLoading = false;
  async function loadIndex() {
    if (indexLoading) return;
    indexLoading = true;
    clearTimeout(S.pollTimer);
    $('refresh-runs').disabled = true;
    $('refresh-runs').textContent = 'Refreshing…';
    try {
      const index = await api('/api/runs');
      S.index = index;
      S.rows = index.runs;
      renderFilters();
      renderRows();
      const discovered = index.runs.filter((row) => !row.registered && !row.duplicate).length;
      $('scan-status').textContent = `${discovered} discovered runs · refreshed ${new Date().toLocaleTimeString()}`;
      $('scan-status').title = 'Scanned: ' + index.scan_roots.map((root) => root.path).join(', ');
      if (index.pending > 0 || index.filling > 0) {
        clearTimeout(S.pollTimer);
        S.pollTimer = setTimeout(loadIndex, 2500);
        setStatus(`replaying ${index.pending} run(s) for the table...`);
      } else if (!S.doc) setStatus(index.replay ? '' : 'no native build: runs list but cannot be played', !index.replay);
      else setStatus('');
    } catch (e) {
      setStatus(`Could not refresh runs: ${e.message}`, true);
      $('scan-status').textContent = 'Refresh failed; showing the previous list. Try Refresh runs again.';
    } finally {
      indexLoading = false;
      $('refresh-runs').disabled = false;
      $('refresh-runs').textContent = 'Refresh runs';
    }
  }

  let loadSerial = 0;
  async function openRow(row, tick = 0) {
    if (!row || row.error) return;
    S.current = row;
    loadExport(row);
    renderRows();
    renderMeta();
    setStatus(`replaying ${row.name}...`);
    const mine = ++loadSerial;
    try {
      const doc = await api('/api/run', { path: row.route_path, ...(row.searchSnapshot ? {search: '1', job: row.searchJob || ''} : {}) });
      if (mine !== loadSerial) return;
      S.doc = doc;
      S.lineCache = null;
      S.tick = Math.max(0, Math.min(doc.replay.ticks, tick));
      $('empty').hidden = true;
      $('run-title').textContent = row.name;
      fill($('run-badges'), badge(row.fighter, 'info'), badge(row.course, 'info'),
        badge(row.evidence ? row.evidence.status : 'prediction', Core.evidenceKind(row.evidence && row.evidence.status)),
        badge(row.ibg ? 'IBG' : 'Standard', 'info'), badge(row.searchSnapshot ? 'native replay · ' + doc.build.build_dir.split('/').slice(-2).join('/') : 'native replay', 'dim'));
      fit();
      updateTimeline();
      renderMeta();
      renderBreaks();
      setStatus('');
      if (!row.searchSnapshot && row.replay == null) loadIndex();
      history.replaceState(null, '', `#path=${encodeURIComponent(row.route_path)}${row.searchSnapshot ? '&search=1&job='+encodeURIComponent(row.searchJob || '') : ''}&t=${S.tick}`);
    } catch (e) { if (mine === loadSerial) setStatus(e.message, true); }
  }

  const badge = (text, kind) => el('span', { class: `badge ${kind}` }, text);

  let exportTimer;
  async function loadExport(row, identifier) {
    clearTimeout(exportTimer);
    fill($('lua-export'), el('span', { class: 'muted' }, 'Checking Lua export…'));
    try {
      const value = await api('/api/lua-export', identifier ? { id: identifier } : { path: row.route_path });
      if (S.current !== row) return;
      renderExport(row, value);
      if (['queued', 'preparing', 'extracting', 'verifying'].includes(value.state)) {
        exportTimer = setTimeout(() => loadExport(row, value.id), 2000);
      }
    } catch (error) {
      if (S.current === row) renderExport(row, { state: 'blocked', message: error.message });
    }
  }

  function renderExport(row, value) {
    const active = ['queued', 'preparing', 'extracting', 'verifying'].includes(value.state);
    const button = el('button', { disabled: active, onclick: async () => {
      button.disabled = true;
      try {
        const response = await fetch('/api/lua-export', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ path: row.route_path, retry: ['blocked', 'interrupted'].includes(value.state) }) });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || response.statusText);
        if (S.current === row) loadExport(row, result.id);
      } catch (error) {
        if (S.current === row) renderExport(row, { state: 'blocked', message: error.message });
      }
    } }, active ? 'Preparing Lua export…' : 'Prepare Lua export');
    const actions = el('div', { class: 'lua-export-actions' }, button);
    if (value.state === 'ready' && value.outcome_verified) {
      const href = `/api/lua-export/download?id=${encodeURIComponent(value.id)}`;
      actions.append(badge('Lua outcome verified', 'ok'),
        el('button', { 'aria-haspopup': 'dialog', onclick: () => showLuaPreview(href) }, 'View Lua'),
        el('a', { href, download: '' }, 'Download Lua'));
    }
    fill($('lua-export'), actions, value.state !== 'ready' ? el('p', { class: 'note muted' }, value.message) : null);
  }

  async function showLuaPreview(href) {
    const dialog = $('lua-preview');
    const status = $('lua-preview-status');
    const source = $('lua-preview-source');
    const code = source.firstElementChild;
    const copy = $('copy-lua');
    const request = new AbortController();
    copy.disabled = true;
    status.className = 'muted';
    status.textContent = 'Loading Lua…';
    source.hidden = true;
    code.textContent = '';
    dialog.showModal();
    dialog.addEventListener('close', () => request.abort(), { once: true });

    try {
      const response = await fetch(href, { signal: request.signal });
      if (!response.ok) {
        const value = await response.json().catch(() => ({}));
        throw new Error(value.error || response.statusText || `HTTP ${response.status}`);
      }
      const text = await response.text();
      if (request.signal.aborted || !dialog.open) return;
      code.textContent = text;
      status.textContent = '';
      source.hidden = false;
      source.scrollTo(0, 0);
      copy.addEventListener('click', async () => {
        let copied = false;
        try {
          await writeLuaClipboard(text, dialog, copy);
          copied = true;
        } catch (error) { /* The browser can deny copying. */ }
        if (request.signal.aborted || !dialog.open) return;
        status.className = copied ? 'muted' : 'error';
        status.textContent = copied ? 'Lua copied to clipboard.' : 'Could not copy Lua. Select the source and copy it manually.';
      }, { signal: request.signal });
      copy.disabled = false;
    } catch (error) {
      if (request.signal.aborted || !dialog.open) return;
      status.className = 'error';
      status.textContent = `Could not load Lua: ${error.message}`;
    }
  }

  async function writeLuaClipboard(text, dialog, button) {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return;
    }

    // The viewer is also served over HTTP on the LAN, where Clipboard API is unavailable.
    const selection = el('textarea', { class: 'clipboard-selection', readonly: true, tabindex: '-1' });
    selection.value = text;
    dialog.append(selection);
    try {
      selection.focus({ preventScroll: true });
      selection.select();
      if (!document.execCommand('copy')) throw new Error('Clipboard unavailable');
    } finally {
      selection.remove();
      button.focus({ preventScroll: true });
    }
  }

  // ---- browse --------------------------------------------------------------

  function renderFilters() {
    const present = (key) => [...new Set(S.rows.map((r) => r[key]).filter(Boolean))].sort();
    for (const [id, key] of [['f-fighter', 'fighter'], ['f-course', 'course']]) {
      const select = $(id);
      const keep = S.filters[key];
      fill(select, el('option', { value: '' }, `any ${key}`), present(key).map((v) => el('option', { value: v }, v)));
      select.value = present(key).includes(keep) ? keep : '';
      S.filters[key] = select.value;
    }
    $('f-status').value = S.filters.status; $('f-sort').value = S.filters.sort; $('f-text').value = S.filters.text;
    $('f-registered').checked = S.filters.registered; $('f-complete').checked = S.filters.complete; $('f-dupes').checked = S.filters.dupes;
  }

  function filtered() {
    const f = S.filters, text = f.text.trim().toLowerCase();
    const rows = S.rows.filter((r) => {
      if (f.fighter && r.fighter !== f.fighter) return false;
      if (f.course && r.course !== f.course) return false;
      if (f.registered && !r.registered) return false;
      if (!f.dupes && r.duplicate) return false;
      const status = (r.evidence && r.evidence.status) || 'prediction';
      if (f.status === 'matched' && !status.startsWith('matched')) return false;
      if (f.status === 'captured' && !(status === 'captured' || status.startsWith('matched'))) return false;
      if (f.status === 'prediction' && status !== 'prediction') return false;
      if (f.complete) { const t = Core.timeOf(r); if (!t) return false; }
      if (text) {
        const hay = [r.name, r.fighter, r.course, r.notes, ...(r.tags || []), r.scan, r.origin].join(' ').toLowerCase();
        if (!hay.includes(text)) return false;
      }
      return true;
    });
    const time = (r) => { const t = Core.timeOf(r); return t ? t.centiseconds : Infinity; };
    const frames = (r) => { const t = Core.timeOf(r); return t ? t.frames : Infinity; };
    const sorters = {
      time: (a, b) => time(a) - time(b) || a.name.localeCompare(b.name),
      frames: (a, b) => frames(a) - frames(b) || a.name.localeCompare(b.name),
      created: (a, b) => String(b.created || '').localeCompare(String(a.created || '')) || a.name.localeCompare(b.name),
      name: (a, b) => a.name.localeCompare(b.name),
    };
    return rows.sort(sorters[f.sort] || sorters.time);
  }

  function renderRows() {
    const rows = filtered();
    const best = Core.bestPerPairing(S.rows);
    const records = (S.index && S.index.records) || {};
    const ibgRecords = (S.index && S.index.ibg_records) || {};
    const body = $('run-rows');
    fill(body, rows.map((r) => {
      const time = Core.timeOf(r);
      const record = (r.ibg ? ibgRecords : records)[Core.pairing(r)];
      const delta = time && record ? time.centiseconds - record.centiseconds : null;
      const status = r.error ? 'error' : (r.evidence && r.evidence.status) || 'prediction';
      const replayNote = r.replay && r.replay.error ? el('span', { class: 'sub error' }, 'replay failed') :
        time && time.source === 'claim' ? el('span', { class: 'sub' }, S.index && S.index.replay ? ' claim, replay pending' : ' claim') : null;
      const pairingText = r.fighter ? `${r.fighter} on ${r.course}${r.ibg ? " · IBG" : ""}` : null;
      const origin = r.registered ? (r.tags || []).join(', ') || 'registered' : `scan: ${r.scan}`;
      const tr = el('tr', { class: `${S.current && S.current.id === r.id ? 'current ' : ''}${r.duplicate ? 'dup' : ''}`,
        title: r.error || r.notes || r.id, onclick: () => openRow(r) },
      el('td', {}, el('div', { class: 'name' }, best.has(r.id) ? el('span', { class: 'best', title: 'fastest of its pairing' }, '★ ') : null, r.name),
        el('div', { class: 'sub' }, pairingText || el('span', { class: 'error' }, 'unresolved pairing'), ` · ${origin}`)),
      el('td', { class: 'num' }, time ? el('div', { class: 'time' }, Core.clockOfCs(time.centiseconds)) :
        r.replay && r.replay.error ? el('span', { class: 'error' }, 'replay failed') : el('span', { class: 'sub' }, r.claimed ? 'incomplete' : '…'),
      replayNote,
      delta != null ? el('span', { class: 'delta' }, `${delta >= 0 ? '+' : ''}${(delta / 100).toFixed(2)} vs ${Core.clockOfCs(record.centiseconds)}`) : null,
      el('div', {}, badge(status, Core.evidenceKind(r.error ? 'error' : status)))));
      return tr;
    }));
    $('count').textContent = `${rows.length} of ${S.rows.length} runs`;
  }

  // ---- geometry helpers ------------------------------------------------------

  function linesAt(tick) {
    if (!S.lineCache || S.lineCache.tick !== tick) S.lineCache = { tick, lines: Core.linesAt(S.doc.replay.lines, tick) };
    return S.lineCache.lines;
  }
  const F = () => S.doc.replay.fighter;
  const hurtRadius = () => (S.doc.stage && S.doc.stage.target_hurt ? S.doc.stage.target_hurt.radius : 0);

  // ---- view ------------------------------------------------------------------

  const canvas = () => $('canvas');
  function size() { const n = $('stage'); return { w: n.clientWidth || 1, h: n.clientHeight || 1 }; }
  function toScreen(x, y) { const { w, h } = size(); return [(x - S.view.cx) * S.view.scale + w / 2, h / 2 - (y - S.view.cy) * S.view.scale]; }
  function toWorld(sx, sy) { const { w, h } = size(); return [(sx - w / 2) / S.view.scale + S.view.cx, (h / 2 - sy) / S.view.scale + S.view.cy]; }
  function fit() {
    if (!S.doc) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const add = (x, y) => { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); };
    for (const l of S.doc.replay.lines.initial) { add(l[0], l[1]); add(l[2], l[3]); }
    for (const c of S.doc.replay.lines.changes) { add(c[2], c[3]); add(c[4], c[5]); }
    for (const row of S.doc.replay.items) for (const it of row) add(it[2], it[3]);
    const f = F();
    for (let i = 0; i < f.x.length; i++) add(f.x[i], f.y[i]);
    const { w, h } = size();
    S.view = { cx: (x0 + x1) / 2, cy: (y0 + y1) / 2, scale: Math.min(w / Math.max(x1 - x0, 10), h / Math.max(y1 - y0, 10)) * 0.9 };
    invalidate();
  }

  function readColors() {
    const style = getComputedStyle(document.documentElement);
    for (const name of ['--canvas', '--fg', '--muted', '--grid', '--axis', '--floor', '--ceiling', '--rwall', '--lwall', '--hazard',
      '--target', '--spawn', '--item', '--camera', '--blast', '--trail', '--fighter', '--fighter-fill', '--hit', '--hurt', '--accent']) {
      S.colors[name] = style.getPropertyValue(name).trim();
    }
  }
  const col = (name) => S.colors[name];
  function invalidate() { S.dirty = true; }

  function frameLoop(now) {
    if (S.playing && S.doc) {
      const elapsed = S.last ? (now - S.last) / 1000 : 0;
      S.carry += elapsed * 60 * S.speed;
      const steps = Math.floor(S.carry);
      if (steps > 0) {
        S.carry -= steps;
        const top = S.doc.replay.ticks;
        if (S.tick + steps >= top) { S.tick = top; setPlaying(false); } else S.tick += steps;
        syncTick();
      }
    }
    S.last = now;
    if (S.dirty) { S.dirty = false; draw(); }
    requestAnimationFrame(frameLoop);
  }

  // ---- drawing -----------------------------------------------------------------

  function draw() {
    const c = canvas(), ctx = c.getContext('2d');
    const dpr = window.devicePixelRatio || 1;
    const { w, h } = size();
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = col('--canvas'); ctx.fillRect(0, 0, w, h);
    if (!S.doc) return;
    if (S.follow) { S.view.cx = F().x[S.tick]; S.view.cy = F().y[S.tick] + 10; }
    const T = toScreen;
    if (S.layers.grid) drawGrid(ctx, w, h);
    if (S.layers.frame) drawFrame(ctx, T);
    drawLines(ctx, linesAt(S.tick), T);
    drawSpawn(ctx, T);
    drawItems(ctx, T);
    if (S.layers.trail) drawTrail(ctx, T);
    drawFighter(ctx, T);
    drawHud(ctx, w, h);
  }

  function drawGrid(ctx, w, h) {
    const steps = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000];
    const step = steps.find((s) => s * S.view.scale >= 36) || 1000;
    const [x0, y1] = toWorld(0, 0), [x1, y0] = toWorld(w, h);
    ctx.lineWidth = 1; ctx.font = '10px ui-monospace, monospace'; ctx.fillStyle = col('--muted');
    for (let x = Math.ceil(x0 / step) * step; x <= x1; x += step) {
      const [sx] = toScreen(x, 0);
      ctx.strokeStyle = x === 0 ? col('--axis') : col('--grid');
      ctx.beginPath(); ctx.moveTo(Math.round(sx) + 0.5, 0); ctx.lineTo(Math.round(sx) + 0.5, h); ctx.stroke();
      ctx.textAlign = 'left'; ctx.fillText(fmt(x), sx + 2, h - 4);
    }
    for (let y = Math.ceil(y0 / step) * step; y <= y1; y += step) {
      const [, sy] = toScreen(0, y);
      ctx.strokeStyle = y === 0 ? col('--axis') : col('--grid');
      ctx.beginPath(); ctx.moveTo(0, Math.round(sy) + 0.5); ctx.lineTo(w, Math.round(sy) + 0.5); ctx.stroke();
      ctx.fillText(fmt(y), 3, sy - 2);
    }
  }

  function box(ctx, a, b, T, color, dash) {
    const [ax, ay] = T(a[0], a[1]), [bx, by] = T(b[0], b[1]);
    ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.setLineDash(dash);
    ctx.strokeRect(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay));
    ctx.setLineDash([]);
  }
  function drawFrame(ctx, T) {
    const frame = S.doc.stage && S.doc.stage.frame;
    if (!frame) return;
    if (frame['149'] && frame['150']) box(ctx, frame['149'], frame['150'], T, col('--camera'), [3, 4]);
    if (frame['151'] && frame['152']) box(ctx, frame['151'], frame['152'], T, col('--blast'), [6, 4]);
  }

  function drawLines(ctx, lines, T) {
    const stage = S.doc.stage;
    const hazards = S.layers.hazards && stage && stage.lines && stage.lines.length === lines.length ? stage.lines : null;
    ctx.lineCap = 'round';
    if (hazards) {
      ctx.strokeStyle = col('--hazard'); ctx.globalAlpha = 0.35; ctx.lineWidth = 8;
      lines.forEach((l, i) => {
        if (hazards[i][5] < 0 || !l[6]) return;
        const [ax, ay] = T(l[0], l[1]), [bx, by] = T(l[2], l[3]);
        ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
      });
      ctx.globalAlpha = 1;
    }
    for (const l of lines) {
      const [ax, ay] = T(l[0], l[1]), [bx, by] = T(l[2], l[3]);
      ctx.strokeStyle = col(KIND_VAR[l[4]] || '--muted');
      ctx.lineWidth = l[6] ? 2 : 1.25; ctx.globalAlpha = l[6] ? 1 : 0.3;
      ctx.setLineDash(l[5] ? [7, 4] : l[6] ? [] : [2, 3]);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    }
    ctx.setLineDash([]); ctx.globalAlpha = 1;
  }

  function drawSpawn(ctx, T) {
    const spawn = S.doc.stage && S.doc.stage.spawn;
    if (!spawn) return;
    const [sx, sy] = T(spawn[0], spawn[1]);
    ctx.fillStyle = col('--spawn'); ctx.globalAlpha = 0.5;
    ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx - 5, sy - 9); ctx.lineTo(sx + 5, sy - 9); ctx.closePath(); ctx.fill();
    ctx.globalAlpha = 1;
  }

  function drawItems(ctx, T) {
    const items = S.doc.replay.items[S.tick] || [];
    const r = hurtRadius();
    const radius = S.layers.hitareas && r > 0 ? r * S.view.scale : 6;
    ctx.font = '600 11px system-ui'; ctx.textAlign = 'left';
    for (const [kind, serial, x, y, facing, own, , , hits] of items) {
      const [sx, sy] = T(x, y);
      if (kind === Core.MATO) {
        ctx.strokeStyle = col('--target'); ctx.fillStyle = col('--target'); ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.arc(sx, sy, radius, 0, Math.PI * 2);
        ctx.globalAlpha = 0.25; ctx.fill(); ctx.globalAlpha = 1; ctx.stroke();
        ctx.beginPath(); ctx.arc(sx, sy, 1.5, 0, Math.PI * 2); ctx.fill();
        if (S.layers.labels) { ctx.fillStyle = col('--fg'); ctx.fillText(String(serial), sx + radius * 0.7 + 3, sy - radius * 0.7 - 3); }
      } else {
        ctx.fillStyle = col('--item'); ctx.strokeStyle = col('--item'); ctx.lineWidth = 1.5;
        ctx.beginPath(); ctx.moveTo(sx, sy - 6); ctx.lineTo(sx + 5, sy); ctx.lineTo(sx, sy + 6); ctx.lineTo(sx - 5, sy); ctx.closePath();
        if (hits) ctx.fill(); else ctx.stroke();
        if (S.layers.labels) { ctx.fillStyle = col('--muted'); ctx.font = '10px system-ui'; ctx.fillText(`${own ? '' : 'item '}${kind}${facing < 0 ? ' ◀' : facing > 0 ? ' ▶' : ''}`, sx + 7, sy - 4); ctx.font = '600 11px system-ui'; }
      }
    }
  }

  function drawTrail(ctx, T) {
    const f = F(), n = 90, start = Math.max(0, S.tick - n);
    ctx.lineWidth = 1.5; ctx.strokeStyle = col('--trail');
    for (let i = start; i < S.tick; i++) {
      ctx.globalAlpha = 0.15 + 0.75 * (i - start) / Math.max(1, S.tick - start);
      const [ax, ay] = T(f.x[i], f.y[i]), [bx, by] = T(f.x[i + 1], f.y[i + 1]);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    }
    ctx.globalAlpha = 1;
  }

  // A capsule between two world points with a world radius.
  function capsule(ctx, T, ax, ay, bx, by, r) {
    const [sax, say] = T(ax, ay), [sbx, sby] = T(bx, by), sr = Math.max(r * S.view.scale, 1.5);
    const angle = Math.atan2(sby - say, sbx - sax);
    ctx.beginPath();
    ctx.arc(sax, say, sr, angle + Math.PI / 2, angle - Math.PI / 2);
    ctx.arc(sbx, sby, sr, angle - Math.PI / 2, angle + Math.PI / 2);
    ctx.closePath();
  }

  // The engine's silhouette when the build emits it (hurt capsules, the ECB
  // diamond and active hitboxes); otherwise a placeholder capsule on the
  // fighter's position (its feet). A wedge marks facing, the motion sits above.
  function drawFighter(ctx, T) {
    const f = F(), t = S.tick;
    const x = f.x[t], y = f.y[t], facing = f.facing[t];
    const width = 8, height = 15;
    const [sx, sy] = T(x, y), scale = S.view.scale;
    const hw = (width / 2) * scale;
    let hh = height * scale;
    const figure = S.doc.replay.silhouette && S.doc.replay.silhouette[t];
    if (figure) {
      const [tx, ty, bx, by, rx, ry, lx, ly] = figure.ecb;
      hh = Math.max(ty * scale, 4);
      ctx.fillStyle = col('--fighter-fill'); ctx.strokeStyle = col('--hurt'); ctx.lineWidth = 1.5;
      for (const [ax, ay, bx2, by2, r] of figure.hurt) { capsule(ctx, T, ax, ay, bx2, by2, r); ctx.fill(); ctx.stroke(); }
      ctx.strokeStyle = col('--fighter'); ctx.lineWidth = 1.5; ctx.setLineDash([3, 3]);
      const d = [[x + tx, y + ty], [x + rx, y + ry], [x + bx, y + by], [x + lx, y + ly]].map(([px, py]) => T(px, py));
      ctx.beginPath(); ctx.moveTo(d[0][0], d[0][1]); for (const [px, py] of d.slice(1)) ctx.lineTo(px, py); ctx.closePath(); ctx.stroke();
      ctx.setLineDash([]);
      if (S.layers.hitareas) {
        ctx.strokeStyle = col('--hit'); ctx.fillStyle = col('--hit'); ctx.lineWidth = 2;
        for (const [ax, ay, bx2, by2, r] of figure.hit) { capsule(ctx, T, ax, ay, bx2, by2, r); ctx.globalAlpha = 0.25; ctx.fill(); ctx.globalAlpha = 1; ctx.stroke(); }
      }
    } else {
      const rr = Math.min(hw, hh / 2);
      ctx.fillStyle = col('--fighter-fill'); ctx.strokeStyle = col('--fighter'); ctx.lineWidth = 2;
      ctx.beginPath(); ctx.roundRect(sx - hw, sy - hh, 2 * hw, hh, rr); ctx.fill(); ctx.stroke();
    }
    ctx.fillStyle = col('--fighter');
    const fx = sx + facing * hw, fy = sy - hh * 0.72;
    ctx.beginPath(); ctx.moveTo(fx, fy - 4 * Math.min(1, scale / 2)); ctx.lineTo(fx + facing * 6, fy); ctx.lineTo(fx, fy + 4 * Math.min(1, scale / 2)); ctx.closePath(); ctx.fill();
    if (S.layers.velocity) {
      const [vx, vy] = [f.vx[t], f.vy[t]];
      const [ex, ey] = T(x + vx * 6, y + vy * 6);
      ctx.strokeStyle = col('--accent'); ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.moveTo(sx, sy - hh / 2); ctx.lineTo(ex, ey - hh / 2); ctx.stroke();
    }
    if (f.ground_or_air[t] !== 0) {
      ctx.strokeStyle = col('--fighter'); ctx.globalAlpha = 0.5; ctx.setLineDash([2, 3]);
      ctx.beginPath(); ctx.moveTo(sx - hw, sy); ctx.lineTo(sx + hw, sy); ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1;
    }
    if (S.layers.labels) {
      ctx.font = '600 11px system-ui'; ctx.textAlign = 'center'; ctx.fillStyle = col('--fg');
      ctx.fillText(Core.motionLabel(S.doc.motion_names, f.motion_id[t]), sx, sy - hh - 6);
      ctx.textAlign = 'left';
    }
  }

  function drawHud(ctx, w, h) {
    const f = F(), t = S.tick;
    ctx.font = '600 13px ui-monospace, monospace'; ctx.textAlign = 'left'; ctx.fillStyle = col('--fg');
    const text = `tick ${t}  frame ${f.match_frames[t]}  ${Core.clock(f.timer_seconds[t], f.timer_subframes[t])}  targets ${f.remaining_targets[t]}`;
    const width = ctx.measureText(text).width + 12;
    ctx.fillStyle = col('--canvas'); ctx.globalAlpha = 0.85; ctx.fillRect(8, 8, width, 22); ctx.globalAlpha = 1;
    ctx.fillStyle = col('--fg'); ctx.fillText(text, 14, 24);
    if (f.terminal[t]) {
      const end = f.outcome[t] === 6 ? 'COMPLETE' : 'FAILED';
      ctx.fillStyle = f.outcome[t] === 6 ? col('--accent') : col('--hazard'); ctx.font = '700 16px system-ui'; ctx.textAlign = 'right';
      ctx.fillText(end, w - 14, 28); ctx.textAlign = 'left';
    }
    if (f.input_disabled[t]) { ctx.fillStyle = col('--muted'); ctx.font = '11px system-ui'; ctx.fillText('input disabled (load period)', 14, 44); }
  }

  // ---- inputs ----------------------------------------------------------------------

  function renderInputs() {
    const node = $('inputs');
    if (!S.doc) { fill(node); return; }
    const inputs = S.doc.replay.inputs[Math.max(0, S.tick - 1)];
    if (!inputs || S.tick === 0) { fill(node, el('div', { class: 'note' }, S.tick === 0 ? 'start state (no pad yet)' : '')); return; }
    const pad = el('canvas', { width: 64, height: 64 });
    const ctx = pad.getContext('2d');
    const dpr = window.devicePixelRatio || 1;
    pad.width = 64 * dpr; pad.height = 64 * dpr; pad.style.width = '64px'; pad.style.height = '64px'; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.strokeStyle = col('--muted'); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.arc(32, 32, 28, 0, Math.PI * 2); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(32, 4); ctx.lineTo(32, 60); ctx.moveTo(4, 32); ctx.lineTo(60, 32); ctx.stroke();
    const dot = (v, color, r) => { ctx.fillStyle = color; ctx.beginPath(); ctx.arc(32 + v[0] * 28 / 80, 32 - v[1] * 28 / 80, r, 0, Math.PI * 2); ctx.fill(); };
    dot(inputs.cstick, col('--item'), 3);
    dot(inputs.stick, col('--accent'), 5);
    const pills = el('div', { class: 'pills' }, ['A', 'B', 'X', 'Y', 'Z', 'L', 'R'].map((b) =>
      el('span', { class: `pill ${inputs.buttons.includes(b) ? 'on' : ''}` }, b)));
    const sticks = el('div', { class: 'mono muted' }, `stick ${inputs.stick[0]}, ${inputs.stick[1]} · c ${inputs.cstick[0]}, ${inputs.cstick[1]} · L ${inputs.triggers[0]} R ${inputs.triggers[1]}`);
    fill(node, el('div', { class: 'pad' }, pad, el('div', {}, pills, sticks)));
  }

  // ---- details -------------------------------------------------------------------

  const kv = (pairs) => pairs.flatMap(([k, v, mono]) => (v == null || v === '' ? [] : [el('dt', {}, k), el('dd', { class: mono ? 'mono' : '' }, v)]));

  function renderState() {
    if (!S.doc) { fill($('state')); return; }
    const f = F(), t = S.tick;
    fill($('state'), kv([
      ['motion', Core.motionLabel(S.doc.motion_names, f.motion_id[t])],
      ['anim frame', fmt(f.anim_frame[t])],
      ['position', `${fmt(f.x[t], 3)}, ${fmt(f.y[t], 3)}`, true],
      ['velocity', `${fmt(f.vx[t], 3)}, ${fmt(f.vy[t], 3)}`, true],
      ['facing', f.facing[t] > 0 ? 'right' : 'left'],
      ['contact', f.ground_or_air[t] === 0 ? (f.on_platform[t] ? 'platform' : 'ground') : f.wall[t] ? 'air (wall)' : 'air'],
      ['damage', `${fmt(f.percent[t])}%`],
      ['jumps used', fmt(f.jumps_used[t])],
      ['actionable', f.allow_interrupt[t] ? 'yes' : 'no'],
      ['targets left', fmt(f.remaining_targets[t])],
      ['match frame', fmt(f.match_frames[t])],
      ['timer', `${Core.clock(f.timer_seconds[t], f.timer_subframes[t])} (${f.timer_seconds[t]} s + ${f.timer_subframes[t]}/60)`, true],
    ]));
  }

  function renderBreaks() {
    if (!S.doc) { fill($('breaks')); return; }
    fill($('breaks'), S.doc.replay.breaks.map(([tick, slot]) =>
      el('li', { class: tick <= S.tick ? 'done' : '', onclick: () => setTick(tick) },
        `target ${slot} at tick ${tick}`, el('span', { class: 'muted' }, ` · ${Core.clock(F().timer_seconds[tick], F().timer_subframes[tick])}`))));
  }

  function renderMeta() {
    const row = S.current;
    if (!row) { fill($('meta')); return; }
    const doc = S.doc, result = doc && doc.replay.result;
    const claim = row.claimed;
    const agree = result && claim && claim.match_frames != null
      ? (claim.match_frames === result.match_frames && claim.outcome === result.outcome ? 'agrees with the replay' : 'DISAGREES with the replay') : null;
    fill($('meta'), kv([
      ['run', row.name],
      ['pairing', `${row.fighter} on ${row.course}`],
      ['evidence', row.evidence ? `${row.evidence.status}${row.evidence.validation ? ` (${row.evidence.validation})` : ''}` : 'prediction'],
      ['replay', result ? `${result.stop_reason}, ${result.match_frames} frames, ${Core.clockOfCs(result.centiseconds) || 'no score'}, ${result.scene_ticks} ticks (native only)` : null],
      ['claimed', claim ? `${claim.match_frames} frames, ${Core.clockOfCs(claim.centiseconds) || 'no score'}${agree ? ` — ${agree}` : ''}` : 'none'],
      ['origin', row.origin, true],
      ['route', `${row.ticks} pads · ${(row.route_sha256 || '').slice(0, 12)}`, true],
      ['source', row.source && (row.source.path || row.source.root) ? `${row.source.kind || ''} ${row.source.path || row.source.root}${row.source.commit ? ` @ ${row.source.commit}` : ''}` : null],
      ['file', row.route_path, true],
      ['tags', (row.tags || []).join(', ')],
      ['created', row.created],
      ['notes', row.notes],
      ['build', doc ? doc.build.executable_sha256.slice(0, 12) : null, true],
    ]));
  }

  // ---- timeline ---------------------------------------------------------------------

  function updateTimeline() {
    const top = S.doc ? S.doc.replay.ticks : 0;
    $('tick').max = String(top); $('tick').disabled = top === 0; $('play').disabled = top === 0;
    syncTick();
  }
  function syncTick() {
    $('tick').value = String(S.tick);
    if (S.doc) {
      const f = F(), t = S.tick;
      $('clock').textContent = `tick ${t}/${S.doc.replay.ticks} · frame ${f.match_frames[t]} · ${Core.clock(f.timer_seconds[t], f.timer_subframes[t])}`;
    } else $('clock').textContent = '';
    renderState(); renderInputs();
    for (const [i, li] of [...$('breaks').children].entries()) li.classList.toggle('done', S.doc && S.doc.replay.breaks[i][0] <= S.tick);
    invalidate();
  }
  function setTick(t) { if (!S.doc) return; S.tick = Math.max(0, Math.min(S.doc.replay.ticks, Math.round(t))); syncTick(); }
  function setPlaying(on) { S.playing = on && !!S.doc; $('play').textContent = S.playing ? 'Pause' : 'Play'; S.last = 0; if (on && S.doc && S.tick >= S.doc.replay.ticks) S.tick = 0; }
  function jumpBreak(dir) { if (!S.doc) return; const t = Core.nextBreak(S.doc.replay.breaks, S.tick, dir); if (t != null) setTick(t); }

  // ---- pointer -------------------------------------------------------------------

  function attachPointer() {
    const c = canvas();
    let drag = null;
    c.addEventListener('pointerdown', (e) => { drag = { x: e.clientX, y: e.clientY, cx: S.view.cx, cy: S.view.cy }; c.setPointerCapture(e.pointerId); c.style.cursor = 'grabbing'; });
    c.addEventListener('pointermove', (e) => {
      const rect = c.getBoundingClientRect();
      const [wx, wy] = toWorld(e.clientX - rect.left, e.clientY - rect.top);
      $('cursor').textContent = S.doc ? `${wx.toFixed(1)}, ${wy.toFixed(1)}` : '';
      if (!drag) return;
      S.view.cx = drag.cx - (e.clientX - drag.x) / S.view.scale; S.view.cy = drag.cy + (e.clientY - drag.y) / S.view.scale;
      S.follow = false; $('follow').checked = false;
      invalidate();
    });
    const end = () => { drag = null; c.style.cursor = 'grab'; };
    c.addEventListener('pointerup', end); c.addEventListener('pointercancel', end);
    c.addEventListener('wheel', (e) => {
      e.preventDefault();
      const rect = c.getBoundingClientRect();
      const [wx, wy] = toWorld(e.clientX - rect.left, e.clientY - rect.top);
      const factor = Math.exp(-e.deltaY * 0.0015);
      S.view.scale = Math.max(0.2, Math.min(60, S.view.scale * factor));
      const [nx, ny] = toWorld(e.clientX - rect.left, e.clientY - rect.top);
      S.view.cx += wx - nx; S.view.cy += wy - ny;
      invalidate();
    }, { passive: false });
  }

  // ---- shell -------------------------------------------------------------------------

  const THEMES = ['auto', 'light', 'dark'];
  function setTheme(theme) {
    if (theme === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = theme;
    $('theme').textContent = theme; store.set('theme', theme);
    readColors(); renderInputs(); invalidate();
  }

  function renderLayers() {
    fill($('layers'), LAYERS.map(([key, label]) => el('label', {}, el('input', { type: 'checkbox', checked: S.layers[key],
      onchange: (e) => { S.layers[key] = e.target.checked; store.set('layers', JSON.stringify(S.layers)); invalidate(); } }), label)));
  }

  function bindFilters() {
    const update = () => {
      S.filters = { fighter: $('f-fighter').value, course: $('f-course').value, status: $('f-status').value, sort: $('f-sort').value,
        text: $('f-text').value, registered: $('f-registered').checked, complete: $('f-complete').checked, dupes: $('f-dupes').checked };
      store.set('filters', JSON.stringify(S.filters));
      renderRows();
    };
    for (const id of ['f-fighter', 'f-course', 'f-status', 'f-sort', 'f-registered', 'f-complete', 'f-dupes']) $(id).addEventListener('change', update);
    $('f-text').addEventListener('input', update);
    $('reset-filters').addEventListener('click', () => {
      S.filters = { fighter: '', course: '', status: '', sort: 'time', text: '', registered: false, complete: false, dupes: false };
      store.set('filters', JSON.stringify(S.filters));
      renderFilters(); renderRows();
    });
    $('refresh-runs').addEventListener('click', () => loadIndex());
  }

  function init() {
    setTheme(store.get('theme') || 'auto');
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { readColors(); invalidate(); });
    $('theme').addEventListener('click', () => setTheme(THEMES[(THEMES.indexOf($('theme').textContent) + 1) % THEMES.length]));
    $('toggle-side').addEventListener('click', () => {
      const narrow = matchMedia('(max-width: 860px)').matches;
      document.body.classList.toggle(narrow ? 'side-shown' : 'side-hidden');
      setTimeout(invalidate, 0);
    });
    $('fit').addEventListener('click', fit);
    $('follow').addEventListener('change', () => { S.follow = $('follow').checked; invalidate(); });
    $('play').addEventListener('click', () => setPlaying(!S.playing));
    $('step-back').addEventListener('click', (e) => setTick(S.tick - (e.shiftKey ? 10 : 1)));
    $('step-fwd').addEventListener('click', (e) => setTick(S.tick + (e.shiftKey ? 10 : 1)));
    $('break-back').addEventListener('click', () => jumpBreak(-1));
    $('break-fwd').addEventListener('click', () => jumpBreak(1));
    $('tick').addEventListener('input', () => setTick(Number($('tick').value)));
    $('speed').addEventListener('change', () => { S.speed = Number($('speed').value); });
    window.addEventListener('resize', invalidate);
    new ResizeObserver(invalidate).observe($('stage'));
    window.addEventListener('keydown', (e) => {
      if ($('lua-preview').open) return;
      const target = e.target instanceof Element ? e.target : null;
      if (target && target.closest('input, select, textarea') && target.type !== 'range' && target.type !== 'checkbox') return;
      const keys = {
        ' ': () => setPlaying(!S.playing), ArrowLeft: () => setTick(S.tick - (e.shiftKey ? 10 : 1)), ArrowRight: () => setTick(S.tick + (e.shiftKey ? 10 : 1)),
        ',': () => setTick(S.tick - 1), '.': () => setTick(S.tick + 1), Home: () => setTick(0), End: () => setTick(Infinity),
        '[': () => jumpBreak(-1), ']': () => jumpBreak(1), f: fit, c: () => { S.follow = !S.follow; $('follow').checked = S.follow; invalidate(); },
      };
      const action = keys[e.key];
      if (action) { e.preventDefault(); action(); }
    });
    attachPointer(); renderLayers(); bindFilters(); updateTimeline();
    requestAnimationFrame(frameLoop);
    const hash = new URLSearchParams(location.hash.slice(1));
    const path = hash.get('path');
    if (path && hash.get('search') === '1') {
      fetch('/api/search/select', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({path,job:hash.get('job')})}).then(r => r.json()).then(row => {
        if (row.error) throw Error(row.error);
        openRow({...row, searchSnapshot: true, searchJob:hash.get('job')}, Number(hash.get('t')) || 0);
      }).catch(e => setStatus(e.message, true));
      loadIndex();
    } else {
      loadIndex().then(() => {
        const row = path && S.rows.find(r => r.route_path === path);
        if (row) openRow(row, Number(hash.get('t')) || 0);
      });
    }
  }

  init();
})();
