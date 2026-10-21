'use strict';
// Stage viewer. The view documents (stage_view.py) carry the model's lines in
// their collision joint's frame and, per animation frame, each joint's offset
// and visibility and each target's position; this page only adds offsets, so
// what it draws is what Geometry.expected_lines reports.

const Core = (() => {
  const FLOOR = 1, CEILING = 2, RIGHT_WALL = 4, LEFT_WALL = 8;
  const PLATFORM = 0x100, LEDGE = 0x200;

  // The object's loop restarts on its end frame (Geometry.frame); frames are
  // baked at whole ticks.
  function frameIndex(doc, tick) {
    if (!doc || doc.frames <= 1) return 0;
    const end = doc.end_frame;
    const f = end > 0 && tick >= end ? tick % end : tick;
    return Math.max(0, Math.min(Math.floor(f), doc.frames - 1));
  }
  const isPoint = (v) => typeof v[0] === 'number';
  function jointOffset(doc, joint, index) {
    const o = doc.joints[joint].offset;
    return isPoint(o) ? o : o[index];
  }
  function jointHidden(doc, joint, index) {
    const h = doc.joints[joint].hidden;
    return typeof h === 'boolean' ? h : h[index];
  }
  const jointAnimated = (doc, joint) => !isPoint(doc.joints[joint].offset) || typeof doc.joints[joint].hidden !== 'boolean';
  const pointAt = (p, index) => (isPoint(p.position) ? p.position : p.position[index]);
  const pointAnimated = (p) => !isPoint(p.position);

  function worldLines(doc, index) {
    const out = new Array(doc.lines.length);
    for (let i = 0; i < doc.lines.length; i++) {
      const [v0, v1, kind, lo, joint, hazard] = doc.lines[i];
      const [ox, oy] = jointOffset(doc, joint, index);
      const a = doc.vertices[v0], b = doc.vertices[v1];
      out[i] = { index: i, x0: a[0] + ox, y0: a[1] + oy, x1: b[0] + ox, y1: b[1] + oy, kind, lo, joint, hazard,
        platform: (lo & PLATFORM) !== 0, ledge: (lo & LEDGE) !== 0, enabled: !jointHidden(doc, joint, index) };
    }
    return out;
  }

  function segDist(px, py, x0, y0, x1, y1) {
    const dx = x1 - x0, dy = y1 - y0, len = dx * dx + dy * dy;
    const t = len > 0 ? Math.max(0, Math.min(1, ((px - x0) * dx + (py - y0) * dy) / len)) : 0;
    return Math.hypot(px - (x0 + t * dx), py - (y0 + t * dy));
  }
  // Degrees from horizontal, in (-90, 90]: the slope a floor or ceiling has.
  function slope(line) {
    let a = Math.atan2(line.y1 - line.y0, line.x1 - line.x0) * 180 / Math.PI;
    if (a > 90) a -= 180; else if (a <= -90) a += 180;
    return a;
  }
  function popcount(m) { let n = 0; while (m) { n += m & 1; m >>>= 1; } return n; }

  // The target's hurt sphere (stage_view.target_hurt): its radius and centre
  // offset in world units; zero for documents that predate it.
  const hurtRadius = (doc) => (doc && doc.target_hurt ? doc.target_hurt.radius : 0);
  function hurtCentre(doc, t, index) {
    const [x, y] = pointAt(t, index);
    const o = (doc.target_hurt && doc.target_hurt.offset) || [0, 0];
    return [x + o[0], y + o[1]];
  }

  // The nearest enabled line of each kind to a target's hurt sphere: `gap` is
  // the clearance from the sphere's surface (negative when the line cuts it).
  function clearances(lines, x, y, r) {
    const out = {};
    for (const l of lines) {
      if (!l.enabled) continue;
      const d = segDist(x, y, l.x0, l.y0, l.x1, l.y1);
      if (!out[l.kind] || d < out[l.kind].distance) out[l.kind] = { line: l.index, distance: d, gap: d - r };
    }
    return out;
  }

  // Targets no archived oracle route broke: those missing from the first
  // oracle run's earliest_breaks; null without oracle labels.
  function neverBroken(doc) {
    const run = doc && doc.labels && doc.labels.oracle && doc.labels.oracle[0];
    if (!run || !run.earliest_breaks) return null;
    const out = new Set();
    for (let i = 0; i < doc.targets.length; i++) if (!(String(i) in run.earliest_breaks)) out.add(i);
    return out;
  }
  // The piece that seats each target, by target index.
  function pieceTargets(doc) {
    const out = new Map();
    for (const piece of (doc && doc.pieces) || []) for (const t of piece.targets || []) out.set(t, piece);
    return out;
  }
  // The flood fill's verdict per target index (reachability.analyse), or null.
  function reachVerdicts(doc) {
    const r = doc && doc.reachability;
    return r && r.available ? new Map(r.targets.map((t) => [t.index, t])) : null;
  }
  function pieceLabel(piece) {
    const t = piece.transform || piece;
    const angle = Number(t.angle) || 0;
    return `${piece.element}${angle ? ` ${fmtAngle(angle)}°` : ''}${t.mirror ? ' mirrored' : ''}`;
  }
  const fmtAngle = (a) => (Number.isInteger(a) ? String(a) : a.toFixed(1));

  // Everything the stage can occupy over its loop: vertices under every
  // offset of their joint, every target's hit area and flipper position, the spawn.
  function bounds(doc) {
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const add = (x, y) => { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); };
    const extents = doc.joints.map((j) => {
      const list = isPoint(j.offset) ? [j.offset] : j.offset;
      let a = [Infinity, Infinity], b = [-Infinity, -Infinity];
      for (const [x, y] of list) { a = [Math.min(a[0], x), Math.min(a[1], y)]; b = [Math.max(b[0], x), Math.max(b[1], y)]; }
      return [a, b];
    });
    for (const [v0, v1, , , joint] of doc.lines) {
      const [a, b] = extents[joint];
      for (const v of [doc.vertices[v0], doc.vertices[v1]]) { add(v[0] + a[0], v[1] + a[1]); add(v[0] + b[0], v[1] + b[1]); }
    }
    const parked = new Set(doc.parked || []);
    const r = hurtRadius(doc);
    for (const p of doc.targets.filter((_, i) => !parked.has(i))) {
      for (const q of isPoint(p.position) ? [p.position] : p.position) { add(q[0] - r, q[1] - r); add(q[0] + r, q[1] + r); }
    }
    for (const p of doc.flippers) {
      for (const q of isPoint(p.position) ? [p.position] : p.position) add(q[0], q[1]);
    }
    add(doc.spawn[0], doc.spawn[1]);
    return { x0, y0, x1, y1 };
  }

  // The outline edge (stage_elements.outline) a line lies on, in either direction.
  function outlineEdge(doc, line) {
    if (!doc.outline) return null;
    const near = (p, x, y) => Math.abs(p[0] - x) < 1e-6 && Math.abs(p[1] - y) < 1e-6;
    return doc.outline.edges.find(({ world: [a, b] }) =>
      (near(a, line.x0, line.y0) && near(b, line.x1, line.y1)) || (near(a, line.x1, line.y1) && near(b, line.x0, line.y0))) || null;
  }

  // A trace's row on a tick: traces start at their first tick and step one tick a row.
  function traceRow(states, tick) {
    const n = states.tick.length;
    if (!n) return -1;
    const first = states.tick[0] ?? 0;
    return Math.max(0, Math.min(n - 1, Math.round(tick - first)));
  }

  return { FLOOR, CEILING, RIGHT_WALL, LEFT_WALL, PLATFORM, LEDGE, frameIndex, jointOffset, jointHidden, jointAnimated,
    pointAt, pointAnimated, worldLines, segDist, slope, popcount, bounds, traceRow, outlineEdge, hurtRadius, hurtCentre,
    clearances, neverBroken, pieceTargets, reachVerdicts, pieceLabel };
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
  const fmt = (v, d = 2) => (typeof v === 'number' ? (Number.isInteger(v) ? String(v) : v.toFixed(d)) : String(v));
  const store = {
    get(k) { try { return localStorage.getItem('stage-view:' + k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem('stage-view:' + k, v); } catch (e) { /* private window */ } },
  };

  const embeddedNode = $('embedded');
  const embeddedRaw = embeddedNode ? JSON.parse(embeddedNode.textContent) : null;
  // A suite export carries {suite, documents}; its rows name documents by index.
  const embeddedSuite = embeddedRaw && !Array.isArray(embeddedRaw) ? embeddedRaw.suite : null;
  const embedded = embeddedSuite ? embeddedRaw.documents : embeddedRaw;
  const KIND = { 1: 'floor', 2: 'ceiling', 4: 'right wall', 8: 'left wall' };
  const KIND_VAR = { 1: '--floor', 2: '--ceiling', 4: '--rwall', 8: '--lwall' };
  // Fox's numbers from stage-elements.md: full hop, double jump, up-special
  // rise; side-special dash; wall jump.
  const FOX = { hop: 31, double: 36, up: 79, dash: 80, wallX: 20, wallY: 21 };
  const LAYERS = [
    ['solids', 'Solids', true], ['hitareas', 'Target hit areas', true], ['labels', 'Target numbers', true],
    ['pieces', 'Piece bounds', true], ['reachfill', 'Reachable fill', true], ['grid', 'Grid', true], ['camera', 'Camera bounds', true],
    ['blast', 'Blast zone', true], ['sweep', 'Motion paths', false], ['hazards', 'Hazard glow', true], ['ledges', 'Ledge marks', true],
    ['cells', 'Archive cells', true], ['tree', 'Search tree', false], ['starts', 'Start cells', true],
    ['trajectory', 'Trajectory', true], ['engine', 'Engine lines', false], ['kinds', 'Kind changes', true],
  ];

  const S = {
    catalog: null, panes: [], active: 0, compare: false, tick: 0, playing: false, speed: 1, last: 0, carry: 0,
    view: { cx: 0, cy: 0, scale: 2 }, fitted: false, tool: 'pan', ruler: null, reach: null, hover: null, pinned: null,
    layers: Object.fromEntries(LAYERS.map(([k, , d]) => [k, d])), cellColor: 'tick', levelMin: 0, levelMax: 10,
    attackRadius: Number(store.get('attack-radius')) || 0,
    tab: embeddedSuite ? 'suite' : embedded ? 'stages' : 'courses',
    suite: { data: embeddedSuite, path: store.get('suite') || 'local/search/stages', status: 'all', pieces: false, element: '',
      current: null, replay: true }, dirty: true, colors: {}, elements: null, browse: store.get('browse') || 'local/search',
  };
  try { Object.assign(S.layers, JSON.parse(store.get('layers') || '{}')); } catch (e) { /* defaults */ }

  // ---- data --------------------------------------------------------------

  async function api(path, params = {}) {
    const query = new URLSearchParams(params).toString();
    const response = await fetch(path + (query ? '?' + query : ''));
    const value = await response.json();
    if (!response.ok || value.error) throw new Error(value.error || response.statusText);
    return value;
  }

  function newPane(index) {
    const canvas = el('canvas');
    const node = el('div', { class: 'pane' }, canvas, el('div', { class: 'tag' }, index ? 'B' : 'A'));
    const pane = { doc: null, overlays: [], canvas, ctx: canvas.getContext('2d'), node, cache: null, index };
    node.addEventListener('pointerdown', () => { if (S.active !== pane.index) { S.active = pane.index; refreshSide(); } });
    attachPointer(pane);
    return pane;
  }

  function setDoc(doc, { pane = S.active, keepView = false } = {}) {
    const p = S.panes[pane];
    p.doc = doc;
    p.overlays = (doc.overlays || []).filter((o) => o.kind !== 'error').map((o) => ({ ...o, visible: true }));
    p.errors = (doc.overlays || []).filter((o) => o.kind === 'error');
    p.cache = null;
    S.pinned = null;
    if (!keepView || !S.fitted) fit();
    updateTimeline();
    refreshSide();
    invalidate();
  }

  // Only the latest request's stage is shown: a slow earlier load (the
  // reopened last stage, a replay) must not replace a later pick.
  let loadSerial = 0;
  async function load(params, options) {
    setStatus('loading...');
    const mine = ++loadSerial;
    try {
      const doc = await api('/api/stage', params);
      if (mine !== loadSerial) return null;
      setDoc(doc, options);
      setStatus('');
      // Reopened on the next visit.
      if (params.source !== 'element') store.set('last', JSON.stringify(params));
      return doc;
    } catch (e) { setStatus(e.message, true); return null; }
  }

  function addOverlay(overlay) {
    const p = S.panes[S.active];
    if (overlay.kind === 'error') { setStatus(`${overlay.path}: ${overlay.error}`, true); return; }
    p.overlays.push({ ...overlay, visible: true });
    p.cache = null;
    updateTimeline(); refreshSide(); invalidate();
  }

  // ---- geometry helpers -----------------------------------------------------

  function linesAt(p, index) {
    if (!p.cache || p.cache.index !== index) p.cache = { index, lines: Core.worldLines(p.doc, index) };
    return p.cache.lines;
  }
  function trace(p) { return p.overlays.find((o) => o.kind === 'trace' && o.visible); }
  function brokenAt(p) {
    const t = trace(p);
    if (!t) return 0;
    const row = Core.traceRow(t.states, S.tick);
    return row < 0 ? 0 : t.states.broken_targets[row] || 0;
  }
  function maxTick() {
    let m = 0;
    for (const p of visiblePanes()) {
      if (!p.doc) continue;
      m = Math.max(m, p.doc.frames - 1);
      for (const o of p.overlays) if (o.kind === 'trace') m = Math.max(m, o.states.tick[o.states.tick.length - 1] || 0);
    }
    return m;
  }
  const visiblePanes = () => (S.compare ? S.panes : [S.panes[S.active]]);

  // ---- view ------------------------------------------------------------------

  function size(p) { return { w: p.node.clientWidth || 1, h: p.node.clientHeight || 1 }; }
  function toScreen(p, x, y) {
    const { w, h } = size(p);
    return [(x - S.view.cx) * S.view.scale + w / 2, h / 2 - (y - S.view.cy) * S.view.scale];
  }
  function toWorld(p, sx, sy) {
    const { w, h } = size(p);
    return [(sx - w / 2) / S.view.scale + S.view.cx, (h / 2 - sy) / S.view.scale + S.view.cy];
  }
  function fitBox(box) {
    const p = S.panes[S.active];
    const { w, h } = size(p);
    const dx = Math.max(box.x1 - box.x0, 10), dy = Math.max(box.y1 - box.y0, 10);
    S.view = { cx: (box.x0 + box.x1) / 2, cy: (box.y0 + box.y1) / 2, scale: Math.min(w / dx, h / dy) * 0.9 };
    S.fitted = true;
    invalidate();
  }
  function fit() {
    const docs = visiblePanes().map((p) => p.doc).filter(Boolean);
    if (!docs.length) return;
    const boxes = docs.map(Core.bounds);
    for (const p of visiblePanes()) {
      const t = p.doc && trace(p);
      if (t && t.states.x.length) boxes.push({ x0: Math.min(...t.states.x), x1: Math.max(...t.states.x),
        y0: Math.min(...t.states.y), y1: Math.max(...t.states.y) });
    }
    fitBox({ x0: Math.min(...boxes.map((b) => b.x0)), y0: Math.min(...boxes.map((b) => b.y0)),
      x1: Math.max(...boxes.map((b) => b.x1)), y1: Math.max(...boxes.map((b) => b.y1)) });
  }
  function fitBlast() {
    const doc = S.panes[S.active].doc;
    if (!doc || !doc.frame['151']) return fit();
    const [a, b] = [doc.frame['151'], doc.frame['152']];
    fitBox({ x0: Math.min(a[0], b[0]), x1: Math.max(a[0], b[0]), y0: Math.min(a[1], b[1]), y1: Math.max(a[1], b[1]) });
  }

  // ---- drawing -----------------------------------------------------------------

  function readColors() {
    const style = getComputedStyle(document.documentElement);
    for (const name of ['--bg', '--canvas', '--fg', '--muted', '--grid', '--axis', '--floor', '--ceiling', '--rwall', '--lwall',
      '--hazard', '--solid', '--outline', '--target', '--spawn', '--flipper', '--camera', '--blast', '--traj', '--fighter',
      '--engine', '--ruler', '--reach', '--select', '--never', '--piece', '--reachfill']) S.colors[name] = style.getPropertyValue(name).trim();
  }
  const col = (name) => S.colors[name];

  function invalidate() { S.dirty = true; }

  function frameLoop(now) {
    if (S.playing) {
      const elapsed = S.last ? (now - S.last) / 1000 : 0;
      S.carry += elapsed * 60 * S.speed;
      const steps = Math.floor(S.carry);
      if (steps > 0) {
        S.carry -= steps;
        const top = maxTick();
        S.tick = top > 0 ? (S.tick + steps) % (top + 1) : 0;
        syncTick();
      }
    }
    S.last = now;
    if (S.dirty) { S.dirty = false; for (const p of visiblePanes()) draw(p); }
    requestAnimationFrame(frameLoop);
  }

  function resize(p) {
    const dpr = window.devicePixelRatio || 1;
    const { w, h } = size(p);
    if (p.canvas.width !== Math.round(w * dpr) || p.canvas.height !== Math.round(h * dpr)) {
      p.canvas.width = Math.round(w * dpr); p.canvas.height = Math.round(h * dpr);
    }
    p.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function draw(p) {
    resize(p);
    const ctx = p.ctx;
    const { w, h } = size(p);
    ctx.fillStyle = col('--canvas'); ctx.fillRect(0, 0, w, h);
    if (!p.doc) {
      ctx.fillStyle = col('--muted'); ctx.font = '14px system-ui'; ctx.textAlign = 'center';
      ctx.fillText('Pick a stage from the side panel', w / 2, h / 2);
      return;
    }
    const doc = p.doc;
    const index = Core.frameIndex(doc, S.tick);
    const lines = linesAt(p, index);
    const T = (x, y) => toScreen(p, x, y);
    if (S.layers.grid) drawGrid(p, ctx, w, h);
    drawFrame(ctx, doc, T);
    if (S.layers.reachfill) drawReach(ctx, doc, T, w, h);
    if (S.layers.solids) drawSolids(ctx, doc, index, T);
    drawOverlays(p, ctx, T, w, h);
    if (S.layers.sweep) drawSweeps(ctx, doc, T);
    drawLines(ctx, lines, T);
    if (S.layers.kinds) drawKindChanges(ctx, doc, T);
    if (S.layers.engine) drawEngine(p, ctx, T);
    if (S.layers.pieces) drawPieces(ctx, doc, T);
    drawPoints(p, ctx, doc, index, T);
    drawTrajectory(p, ctx, T);
    drawTools(p, ctx, T);
    drawHighlight(p, ctx, lines, index, T);
  }

  function drawGrid(p, ctx, w, h) {
    const steps = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000];
    const step = steps.find((s) => s * S.view.scale >= 36) || 1000;
    const [x0, y1] = toWorld(p, 0, 0), [x1, y0] = toWorld(p, w, h);
    ctx.lineWidth = 1; ctx.font = '10px ui-monospace, monospace'; ctx.fillStyle = col('--muted');
    for (let x = Math.ceil(x0 / step) * step; x <= x1; x += step) {
      const [sx] = toScreen(p, x, 0);
      ctx.strokeStyle = x === 0 ? col('--axis') : col('--grid');
      ctx.beginPath(); ctx.moveTo(Math.round(sx) + 0.5, 0); ctx.lineTo(Math.round(sx) + 0.5, h); ctx.stroke();
      ctx.textAlign = 'left'; ctx.fillText(fmt(x), sx + 2, h - 4);
    }
    for (let y = Math.ceil(y0 / step) * step; y <= y1; y += step) {
      const [, sy] = toScreen(p, 0, y);
      ctx.strokeStyle = y === 0 ? col('--axis') : col('--grid');
      ctx.beginPath(); ctx.moveTo(0, Math.round(sy) + 0.5); ctx.lineTo(w, Math.round(sy) + 0.5); ctx.stroke();
      ctx.textAlign = 'left'; ctx.fillText(fmt(y), 3, sy - 2);
    }
  }

  function box(ctx, a, b, T, color, dash) {
    const [ax, ay] = T(a[0], a[1]), [bx, by] = T(b[0], b[1]);
    ctx.strokeStyle = color; ctx.lineWidth = 1; ctx.setLineDash(dash);
    ctx.strokeRect(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay));
    ctx.setLineDash([]);
  }
  function drawFrame(ctx, doc, T) {
    const f = doc.frame;
    if (S.layers.camera && f['149'] && f['150']) box(ctx, f['149'], f['150'], T, col('--camera'), [6, 4]);
    if (S.layers.blast && f['151'] && f['152']) box(ctx, f['151'], f['152'], T, col('--blast'), [2, 4]);
  }

  function drawSolids(ctx, doc, index, T) {
    ctx.fillStyle = col('--solid');
    const ring = (vertices, ox, oy) => {
      vertices.forEach((v, i) => {
        const [x, y] = T(doc.vertices[v][0] + ox, doc.vertices[v][1] + oy);
        if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y);
      });
      ctx.closePath();
    };
    for (const solid of doc.solids) {
      if (Core.jointHidden(doc, solid.joint, index)) continue;
      const [ox, oy] = Core.jointOffset(doc, solid.joint, index);
      ctx.beginPath();
      ring(solid.vertices, ox, oy);
      for (const hole of solid.holes) ring(hole, ox, oy);
      ctx.fill('evenodd');
    }
  }

  function lineColor(kind) { return col(KIND_VAR[kind] || '--muted'); }

  function drawLines(ctx, lines, T) {
    ctx.lineCap = 'round';
    if (S.layers.hazards) {
      ctx.strokeStyle = col('--hazard'); ctx.globalAlpha = 0.35; ctx.lineWidth = 8;
      for (const l of lines) {
        if (l.hazard < 0 || !l.enabled) continue;
        const [ax, ay] = T(l.x0, l.y0), [bx, by] = T(l.x1, l.y1);
        ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }
    for (const l of lines) {
      const [ax, ay] = T(l.x0, l.y0), [bx, by] = T(l.x1, l.y1);
      ctx.strokeStyle = lineColor(l.kind);
      ctx.lineWidth = l.enabled ? 2 : 1.25;
      ctx.globalAlpha = l.enabled ? 1 : 0.3;
      ctx.setLineDash(l.platform ? [7, 4] : l.enabled ? [] : [2, 3]);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    }
    ctx.setLineDash([]); ctx.globalAlpha = 1;
    if (S.layers.ledges) {
      ctx.strokeStyle = lineColor(Core.FLOOR); ctx.lineWidth = 2;
      for (const l of lines) {
        if (!l.ledge || l.kind !== Core.FLOOR || !l.enabled) continue;
        for (const [x, y, side] of [[l.x0, l.y0, -1], [l.x1, l.y1, 1]]) {
          const [sx, sy] = T(x, y);
          ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx + side * 4, sy + 6); ctx.lineTo(sx + side * 1, sy + 10); ctx.stroke();
        }
      }
    }
  }

  // Element edges whose kind the transform changed (a rotated floor that is
  // now a wall): an underlay on the edge and its old and new kind.
  function drawKindChanges(ctx, doc, T) {
    if (!doc.outline) return;
    ctx.font = '11px system-ui'; ctx.textAlign = 'center';
    for (const e of doc.outline.edges) {
      if (e.kind === e.kind_local) continue;
      const [[x0, y0], [x1, y1]] = e.world;
      const [ax, ay] = T(x0, y0), [bx, by] = T(x1, y1);
      ctx.strokeStyle = col('--select'); ctx.globalAlpha = 0.45; ctx.lineWidth = 9;
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke(); ctx.globalAlpha = 1;
      if (Math.hypot(bx - ax, by - ay) > 30) {
        const text = `${KIND[e.kind_local]} → ${KIND[e.kind]}`;
        const mx = (ax + bx) / 2, my = (ay + by) / 2;
        const w = ctx.measureText(text).width + 6;
        ctx.fillStyle = col('--canvas'); ctx.globalAlpha = 0.85; ctx.fillRect(mx - w / 2, my - 16, w, 14); ctx.globalAlpha = 1;
        ctx.fillStyle = col('--fg'); ctx.fillText(text, mx, my - 5);
      }
    }
  }

  // The flood fill's reachable cells; cell (i, j) spans origin + [i, i+1) x
  // [j, j+1) cells (reachability._Grid).
  function drawReach(ctx, doc, T, w, h) {
    const r = doc.reachability;
    if (!r || !r.available) return;
    const [ox, oy] = r.origin, c = r.cell;
    const px = c * S.view.scale;
    ctx.fillStyle = col('--reachfill');
    ctx.beginPath();
    for (const [i, j] of r.reachable) {
      const [x, y] = T(ox + i * c, oy + (j + 1) * c);
      if (x > w || y > h || x + px < 0 || y + px < 0) continue;
      ctx.rect(x, y, px + 0.5, px + 0.5);
    }
    ctx.fill();
  }

  // Each stage piece's bounds as a faint box named by its element.
  function drawPieces(ctx, doc, T) {
    if (!doc.pieces || !doc.pieces.length) return;
    ctx.font = '11px system-ui'; ctx.textAlign = 'left';
    for (const piece of doc.pieces) {
      if (!piece.bounds) continue;
      const [x0, y0, x1, y1] = piece.bounds;
      const [ax, ay] = T(x0, y1), [bx, by] = T(x1, y0);
      ctx.fillStyle = col('--piece'); ctx.globalAlpha = 0.06; ctx.fillRect(ax, ay, bx - ax, by - ay);
      ctx.globalAlpha = 0.7; ctx.strokeStyle = col('--piece'); ctx.lineWidth = 1; ctx.setLineDash([6, 4]);
      ctx.strokeRect(ax, ay, bx - ax, by - ay); ctx.setLineDash([]);
      ctx.globalAlpha = 1; ctx.fillStyle = col('--piece');
      ctx.fillText(Core.pieceLabel(piece), ax + 4, ay + 13);
    }
  }

  function drawEngine(p, ctx, T) {
    const archive = p.overlays.find((o) => o.kind === 'archive' && o.visible && o.engine_lines && o.engine_lines.length);
    if (!archive) return;
    ctx.strokeStyle = col('--engine'); ctx.lineWidth = 1; ctx.setLineDash([1, 3]);
    for (const [x0, y0, x1, y1, , , enabled] of archive.engine_lines) {
      if (!enabled) continue;
      const [ax, ay] = T(x0, y0), [bx, by] = T(x1, y1);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
    }
    ctx.setLineDash([]);
  }

  function drawSweeps(ctx, doc, T) {
    ctx.lineWidth = 1;
    for (const t of doc.targets.concat(doc.flippers)) {
      if (!Core.pointAnimated(t)) continue;
      ctx.strokeStyle = col('--target'); ctx.globalAlpha = 0.5; ctx.setLineDash([3, 3]);
      ctx.beginPath();
      t.position.forEach(([x, y], i) => { const [sx, sy] = T(x, y); if (i) ctx.lineTo(sx, sy); else ctx.moveTo(sx, sy); });
      ctx.stroke();
    }
    // Moving joints: their lines at eight phases of the loop.
    const moving = doc.joints.map((_, j) => Core.jointAnimated(doc, j));
    if (moving.some(Boolean) && doc.frames > 1) {
      ctx.globalAlpha = 0.18; ctx.setLineDash([]);
      for (let k = 0; k < 8; k++) {
        const index = Math.floor(k * doc.frames / 8);
        for (const l of Core.worldLines(doc, index)) {
          if (!moving[l.joint]) continue;
          const [ax, ay] = T(l.x0, l.y0), [bx, by] = T(l.x1, l.y1);
          ctx.strokeStyle = lineColor(l.kind);
          ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
        }
      }
    }
    ctx.globalAlpha = 1; ctx.setLineDash([]);
  }

  // Screen radius of a target: its hurt sphere to scale with the hit-area
  // layer on, otherwise a fixed marker.
  function targetPixels(doc) {
    const r = Core.hurtRadius(doc);
    return S.layers.hitareas && r > 0 ? r * S.view.scale : 6;
  }

  function drawPoints(p, ctx, doc, index, T) {
    const broken = brokenAt(p);
    const parked = new Set(doc.parked || []);
    const scaled = S.layers.hitareas && Core.hurtRadius(doc) > 0;
    const radius = targetPixels(doc);
    const reach = scaled && S.attackRadius > 0 ? (Core.hurtRadius(doc) + S.attackRadius) * S.view.scale : 0;
    const never = Core.neverBroken(doc), seats = Core.pieceTargets(doc);
    const verdicts = S.layers.reachfill ? Core.reachVerdicts(doc) : null;
    ctx.font = '600 11px system-ui'; ctx.textAlign = 'left';
    doc.targets.forEach((t, i) => {
      const [x, y] = T(...(scaled ? Core.hurtCentre(doc, t, index) : Core.pointAt(t, index)));
      const label = Math.max(radius * 0.7, 6) + 2;
      if (parked.has(i)) {
        ctx.strokeStyle = col('--muted'); ctx.fillStyle = col('--muted'); ctx.globalAlpha = 0.45; ctx.lineWidth = 1;
        ctx.setLineDash([2, 2]);
        ctx.beginPath(); ctx.arc(x, y, scaled ? radius : 5, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
        if (scaled) { ctx.globalAlpha = 0.08; ctx.fill(); }
        ctx.globalAlpha = 1;
        return;
      }
      const done = (broken >> i) & 1;
      if (never && never.has(i)) {
        ctx.strokeStyle = col('--never'); ctx.lineWidth = 2.5;
        ctx.beginPath(); ctx.arc(x, y, radius + 4, 0, Math.PI * 2); ctx.stroke();
      }
      const verdict = verdicts && verdicts.get(i);
      if (verdict && !verdict.reachable) {
        ctx.strokeStyle = col('--select'); ctx.lineWidth = 2; ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.arc(x, y, radius + 8, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]);
      }
      ctx.strokeStyle = col('--target'); ctx.fillStyle = col('--target');
      if (reach) {
        ctx.lineWidth = 1; ctx.globalAlpha = done ? 0.25 : 0.6; ctx.setLineDash([4, 3]);
        ctx.beginPath(); ctx.arc(x, y, reach, 0, Math.PI * 2); ctx.stroke(); ctx.setLineDash([]); ctx.globalAlpha = 1;
      }
      ctx.lineWidth = scaled ? 1.5 : 2;
      ctx.beginPath(); ctx.arc(x, y, radius, 0, Math.PI * 2);
      const cross = Math.min(Math.max(radius * 0.7, 4), 12);
      if (done) { ctx.globalAlpha = 0.5; ctx.stroke(); ctx.beginPath(); ctx.moveTo(x - cross, y - cross); ctx.lineTo(x + cross, y + cross);
        ctx.moveTo(x + cross, y - cross); ctx.lineTo(x - cross, y + cross); ctx.stroke(); ctx.globalAlpha = 1; } else {
        ctx.globalAlpha = 0.25; ctx.fill(); ctx.globalAlpha = 1; ctx.stroke();
        ctx.beginPath(); ctx.arc(x, y, 1.5, 0, Math.PI * 2); ctx.fill();
      }
      if (S.layers.labels) {
        const piece = seats.get(i);
        ctx.fillStyle = col('--fg'); ctx.fillText(String(i), x + label, y - label);
        if (piece) { ctx.fillStyle = col('--piece'); ctx.font = '11px system-ui'; ctx.fillText(piece.element, x + label, y - label + 13); ctx.font = '600 11px system-ui'; }
      }
    });
    for (const f of doc.flippers) {
      const [x, y] = T(...Core.pointAt(f, index));
      ctx.fillStyle = col('--flipper');
      ctx.beginPath(); ctx.moveTo(x, y - 7); ctx.lineTo(x + 6, y); ctx.lineTo(x, y + 7); ctx.lineTo(x - 6, y); ctx.closePath(); ctx.fill();
    }
    const [sx, sy] = T(doc.spawn[0], doc.spawn[1]);
    ctx.fillStyle = col('--spawn');
    ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx - 6, sy - 11); ctx.lineTo(sx + 6, sy - 11); ctx.closePath(); ctx.fill();
    if (S.layers.labels) ctx.fillText('S', sx + 8, sy - 4);
  }

  function hue(fraction) { return `hsl(${Math.round(220 * (1 - fraction))} 80% 50%)`; }

  function drawOverlays(p, ctx, T, w, h) {
    for (const o of p.overlays) {
      if (!o.visible) continue;
      if (o.kind === 'tree' && S.layers.tree) drawTree(ctx, o, T);
      if ((o.kind === 'archive' && S.layers.cells) || (o.kind === 'starts' && S.layers.starts) ||
          (o.kind === 'tree' && S.layers.tree)) drawCells(ctx, o, T, w, h);
    }
  }

  function drawCells(ctx, o, T, w, h) {
    const c = o.cells, n = c.x.length;
    if (!n) return;
    let first = Infinity, last = -Infinity;
    for (let i = 0; i < n; i++) { first = Math.min(first, c.tick[i]); last = Math.max(last, c.tick[i]); }
    const span = Math.max(1, last - first);
    ctx.globalAlpha = o.kind === 'starts' ? 0.9 : 0.6;
    for (let i = 0; i < n; i++) {
      const level = Core.popcount(c.mask[i]);
      if (level < S.levelMin || level > S.levelMax) continue;
      const [x, y] = T(c.x[i], c.y[i]);
      if (x < -5 || y < -5 || x > w + 5 || y > h + 5) continue;
      const r = o.kind === 'archive' ? Math.min(6, 1.5 + Math.sqrt(c.chosen[i] || 0)) : o.kind === 'starts' ? 2.5 : 1.5;
      ctx.fillStyle = S.cellColor === 'tick' ? hue((c.tick[i] - first) / span) : hue(level / 10);
      if (o.kind === 'starts') {
        ctx.strokeStyle = ctx.fillStyle; ctx.lineWidth = 1; ctx.strokeRect(x - r, y - r, 2 * r, 2 * r);
      } else { ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); }
    }
    ctx.globalAlpha = 1;
  }

  function drawTree(ctx, o, T) {
    const c = o.cells, at = new Map();
    c.id.forEach((id, i) => at.set(id, i));
    ctx.strokeStyle = col('--muted'); ctx.globalAlpha = 0.25; ctx.lineWidth = 1;
    ctx.beginPath();
    for (let i = 0; i < c.id.length; i++) {
      const parent = at.get(c.parent[i]);
      if (parent === undefined) continue;
      const level = Core.popcount(c.mask[i]);
      if (level < S.levelMin || level > S.levelMax) continue;
      const [ax, ay] = T(c.x[parent], c.y[parent]), [bx, by] = T(c.x[i], c.y[i]);
      ctx.moveTo(ax, ay); ctx.lineTo(bx, by);
    }
    ctx.stroke(); ctx.globalAlpha = 1;
  }

  function drawTrajectory(p, ctx, T) {
    const t = trace(p);
    if (!t || !S.layers.trajectory) return;
    const s = t.states, n = s.x.length;
    ctx.strokeStyle = col('--traj'); ctx.lineWidth = 1.5; ctx.globalAlpha = 0.75;
    ctx.beginPath();
    for (let i = 0; i < n; i++) { const [x, y] = T(s.x[i], s.y[i]); if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y); }
    ctx.stroke(); ctx.globalAlpha = 1;
    const row = Core.traceRow(s, S.tick);
    if (row < 0) return;
    const [x, y] = T(s.x[row], s.y[row]);
    ctx.fillStyle = col('--fighter'); ctx.strokeStyle = col('--canvas'); ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(x, y, 6, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    const k = 6;   // velocity arrow: six ticks of travel
    const [vx, vy] = T(s.x[row] + s.vx[row] * k, s.y[row] + s.vy[row] * k);
    ctx.strokeStyle = col('--fighter'); ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(vx, vy); ctx.stroke();
  }

  function drawTools(p, ctx, T) {
    if (S.ruler && S.ruler.pane === p.index) {
      const { a, b } = S.ruler;
      const [ax, ay] = T(...a), [bx, by] = T(...b);
      ctx.strokeStyle = col('--ruler'); ctx.fillStyle = col('--ruler'); ctx.lineWidth = 1.5;
      ctx.setLineDash([]); ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
      ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, ay); ctx.lineTo(bx, by); ctx.stroke(); ctx.setLineDash([]);
      for (const [x, y] of [[ax, ay], [bx, by]]) { ctx.beginPath(); ctx.arc(x, y, 3, 0, Math.PI * 2); ctx.fill(); }
      const dx = b[0] - a[0], dy = b[1] - a[1];
      const rows = [`dx ${fmt(dx, 1)}  dy ${fmt(dy, 1)}  d ${fmt(Math.hypot(dx, dy), 1)}  ${fmt(Math.atan2(dy, dx) * 180 / Math.PI, 1)}°`];
      const edge = rulerEdge(p);
      if (edge) rows.push(edge);
      ctx.font = '12px ui-monospace, monospace'; ctx.textAlign = 'left';
      const tw = Math.max(...rows.map((t) => ctx.measureText(t).width));
      ctx.fillStyle = col('--canvas'); ctx.globalAlpha = 0.85; ctx.fillRect(bx + 8, by - 18, tw + 8, 18 * rows.length); ctx.globalAlpha = 1;
      ctx.fillStyle = col('--ruler'); rows.forEach((t, k) => ctx.fillText(t, bx + 12, by - 5 + 18 * k));
    }
    if (S.reach && S.reach.pane === p.index) {
      const [x, y] = S.reach.at;
      const bands = [['full hop', FOX.hop], ['+ double jump', FOX.hop + FOX.double], ['+ up-special', FOX.hop + FOX.double + FOX.up]];
      ctx.strokeStyle = col('--reach'); ctx.fillStyle = col('--reach'); ctx.lineWidth = 1; ctx.font = '11px system-ui';
      const [ax, ay] = T(x, y);
      ctx.beginPath(); ctx.arc(ax, ay, 3, 0, Math.PI * 2); ctx.fill();
      for (const [name, rise] of bands) {
        const [l, by] = T(x - FOX.dash, y + rise), [r] = T(x + FOX.dash, y + rise);
        ctx.setLineDash([5, 4]); ctx.beginPath(); ctx.moveTo(l, by); ctx.lineTo(r, by); ctx.stroke(); ctx.setLineDash([]);
        ctx.textAlign = 'left'; ctx.fillText(`${name} ${rise}`, r + 4, by + 4);
      }
      const [lx] = T(x - FOX.dash, y), [rx] = T(x + FOX.dash, y);
      ctx.setLineDash([2, 3]); ctx.beginPath(); ctx.moveTo(lx, ay); ctx.lineTo(rx, ay); ctx.stroke(); ctx.setLineDash([]);
      ctx.textAlign = 'right'; ctx.fillText(`side-special ${FOX.dash}`, lx - 4, ay + 4);
      const [wx, wy] = T(x + FOX.wallX, y + FOX.wallY);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(wx, wy); ctx.stroke();
      ctx.textAlign = 'left'; ctx.fillText('wall jump', wx + 4, wy);
    }
  }

  // The ruler's distance from a target's hit-area surface, when one end sits
  // on a target's centre (the other end's clearance from that target).
  function rulerEdge(p) {
    const r = S.layers.hitareas ? Core.hurtRadius(p.doc) : 0;
    if (!r || !S.ruler) return null;
    const { a, b, sa, sb } = S.ruler;
    const d = Math.hypot(b[0] - a[0], b[1] - a[1]);
    const centre = [sa, sb].find((s) => s && s.part === 'centre');
    if (centre) return `target ${centre.target} surface ${fmt(d - r, 2)} (r ${fmt(r, 2)})`;
    const edge = [sa, sb].find((s) => s && s.part === 'edge');
    return edge ? `from target ${edge.target} surface (r ${fmt(r, 2)})` : null;
  }

  function drawHighlight(p, ctx, lines, index, T) {
    for (const [sel, width] of [[S.hover, 6], [S.pinned, 4]]) {
      if (!sel || sel.pane !== p.index) continue;
      ctx.strokeStyle = col('--select'); ctx.globalAlpha = 0.6; ctx.lineWidth = width;
      if (sel.type === 'line') {
        const l = lines[sel.index];
        const [ax, ay] = T(l.x0, l.y0), [bx, by] = T(l.x1, l.y1);
        ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
      } else {
        const [x, y] = T(...pointPosition(p, sel, index));
        const ring = sel.type === 'target' ? Math.max(10, targetPixels(p.doc) + 3) : 10;
        ctx.beginPath(); ctx.arc(x, y, ring, 0, Math.PI * 2); ctx.stroke();
      }
      ctx.globalAlpha = 1;
    }
  }

  function pointPosition(p, sel, index) {
    if (sel.type === 'target') return Core.hurtCentre(p.doc, p.doc.targets[sel.index], index);
    if (sel.type === 'flipper') return Core.pointAt(p.doc.flippers[sel.index], index);
    return p.doc.spawn;
  }

  // ---- picking and pointer -----------------------------------------------------

  function pick(p, sx, sy) {
    if (!p.doc) return null;
    const index = Core.frameIndex(p.doc, S.tick);
    let best = null;
    const consider = (type, i, x, y, limit) => {
      const [px, py] = toScreen(p, x, y);
      const d = Math.hypot(px - sx, py - sy);
      if (d <= limit && (!best || d < best.d)) best = { type, index: i, d, pane: p.index };
    };
    p.doc.targets.forEach((t, i) => consider('target', i, ...Core.hurtCentre(p.doc, t, index), 10));
    p.doc.flippers.forEach((f, i) => consider('flipper', i, ...Core.pointAt(f, index), 10));
    consider('spawn', 0, p.doc.spawn[0], p.doc.spawn[1], 10);
    if (best) return best;
    const [wx, wy] = toWorld(p, sx, sy);
    linesAt(p, index).forEach((l, i) => {
      const d = Core.segDist(wx, wy, l.x0, l.y0, l.x1, l.y1) * S.view.scale;
      if (d <= 7 && (!best || d < best.d)) best = { type: 'line', index: i, d, pane: p.index };
    });
    if (best) return best;
    // Anywhere inside a hit area picks its target, after lines, so a wall
    // that cuts a zoomed-in hit area stays pickable.
    const reach = targetPixels(p.doc);
    p.doc.targets.forEach((t, i) => consider('target', i, ...Core.hurtCentre(p.doc, t, index), reach));
    return best;
  }

  // A measure endpoint: line vertices, target centres and (with the hit-area
  // layer) the nearest point of a target's hit-area edge; `target` names the
  // target an endpoint snapped to, so the ruler can report edge distances.
  function snap(p, sx, sy) {
    const [wx, wy] = toWorld(p, sx, sy);
    if (!p.doc) return { at: [wx, wy] };
    const index = Core.frameIndex(p.doc, S.tick);
    let best = null;
    const offer = (d, at, target, part) => { if (d <= 8 && (!best || d < best.d)) best = { d, at, target, part }; };
    for (const l of linesAt(p, index)) {
      for (const [x, y] of [[l.x0, l.y0], [l.x1, l.y1]]) offer(Math.hypot(x - wx, y - wy) * S.view.scale, [x, y]);
    }
    const r = S.layers.hitareas ? Core.hurtRadius(p.doc) : 0;
    p.doc.targets.forEach((t, i) => {
      const [cx, cy] = Core.hurtCentre(p.doc, t, index);
      const d = Math.hypot(wx - cx, wy - cy);
      offer(d * S.view.scale, [cx, cy], i, 'centre');
      if (r > 0 && d > 0) offer(Math.abs(d - r) * S.view.scale, [cx + (wx - cx) * r / d, cy + (wy - cy) * r / d], i, 'edge');
    });
    return best ? { at: best.at, target: best.target, part: best.part } : { at: [wx, wy] };
  }

  function describe(p, sel) {
    const doc = p.doc, index = Core.frameIndex(doc, S.tick);
    if (sel.type === 'line') {
      const l = linesAt(p, index)[sel.index];
      const raw = doc.lines[sel.index];
      const rows = [['line', `${sel.index}`], ['kind', KIND[l.kind] || l.kind],
        ['flags', [l.platform && 'pass-through', l.ledge && 'ledge', `material ${l.lo & 0xff}`].filter(Boolean).join(', ')],
        ['from', `${fmt(l.x0)}, ${fmt(l.y0)}`], ['to', `${fmt(l.x1)}, ${fmt(l.y1)}`],
        ['length', fmt(Math.hypot(l.x1 - l.x0, l.y1 - l.y0))], ['slope', `${fmt(Core.slope(l), 1)}°`],
        ['vertices', `${raw[0]} → ${raw[1]}`],
        ['joint', `${l.joint}${doc.joints[l.joint].binding != null ? ` (bound to model joint ${doc.joints[l.joint].binding}${Core.jointAnimated(doc, l.joint) ? ', animated' : ''})` : ''}`]];
      if (!l.enabled) rows.push(['state', 'hidden on this frame']);
      const edge = Core.outlineEdge(doc, l);
      if (edge) rows.push(['element', `${KIND[edge.kind_local]} in the element's frame${edge.kind !== edge.kind_local ? `, ${KIND[edge.kind]} after the transform` : ''}`]);
      if (l.hazard >= 0) {
        const h = doc.hazards[l.hazard] || [];
        rows.push(['hazard', `record ${l.hazard}: damage ${h[1]}, angle ${h[2]}, knockback ${h[3]}/${h[4]}, element ${h[6]}`]);
      }
      return rows;
    }
    if (sel.type === 'target' || sel.type === 'flipper') {
      const item = (sel.type === 'target' ? doc.targets : doc.flippers)[sel.index];
      const [x, y] = Core.pointAt(item, index);
      const parked = sel.type === 'target' && (doc.parked || []).includes(sel.index);
      const rows = [[sel.type, `${sel.index} (slot ${item.slot})${parked ? ', parked placeholder' : ''}`], ['at', `${fmt(x)}, ${fmt(y)}`],
        ['joint', `${item.joint}${Core.pointAnimated(item) ? ' (moves)' : ''}`]];
      if (sel.type === 'target') {
        const run = doc.labels && doc.labels.oracle && doc.labels.oracle[0];
        if (run && run.earliest_breaks) {
          const tick = run.earliest_breaks[String(sel.index)];
          rows.push(['oracle', tick == null ? 'never broken by any archived route' : `first broken on tick ${tick}`]);
        }
        const piece = Core.pieceTargets(doc).get(sel.index);
        if (piece) rows.push(['piece', Core.pieceLabel(piece)]);
        const verdict = (Core.reachVerdicts(doc) || new Map()).get(sel.index);
        if (verdict) rows.push(['fill', verdict.reachable ? `reachable (${verdict.how})` : 'unreachable']);
      }
      const r = Core.hurtRadius(doc);
      if (sel.type === 'target' && r > 0) {
        rows.push(['hit area', `sphere, radius ${fmt(r, 2)}`]);
        if (S.attackRadius > 0) rows.push(['contact', `centre within ${fmt(r + S.attackRadius, 2)} for a ${fmt(S.attackRadius, 2)} hitbox`]);
        const [cx, cy] = Core.hurtCentre(doc, item, index);
        const near = Core.clearances(linesAt(p, index), cx, cy, r);
        for (const kind of [Core.LEFT_WALL, Core.RIGHT_WALL, Core.CEILING, Core.FLOOR]) {
          const c = near[kind];
          if (c) rows.push([`${KIND[kind]} gap`, `${fmt(c.gap, 2)} (line ${c.line}${linesAt(p, index)[c.line].platform ? ', pass-through' : ''})`]);
        }
      }
      return rows;
    }
    return [['spawn', `${fmt(doc.spawn[0])}, ${fmt(doc.spawn[1])}`]];
  }

  function showTip(rows, x, y) {
    const tip = $('tip');
    tip.replaceChildren(el('dl', { class: 'kv' }, rows.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)])));
    tip.hidden = false;
    const r = tip.getBoundingClientRect();
    tip.style.left = Math.min(x + 14, window.innerWidth - r.width - 8) + 'px';
    tip.style.top = Math.min(y + 14, window.innerHeight - r.height - 8) + 'px';
  }

  function attachPointer(p) {
    let drag = null;
    const local = (e) => { const r = p.canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    p.canvas.addEventListener('pointerdown', (e) => {
      const [sx, sy] = local(e);
      p.canvas.setPointerCapture(e.pointerId);
      const tool = e.shiftKey ? 'measure' : S.tool;
      drag = { sx, sy, tool, moved: false, view: { ...S.view } };
      if (tool === 'measure' && p.doc) { const at = snap(p, sx, sy); S.ruler = { pane: p.index, a: at.at, b: at.at, sa: at, sb: at }; }
      if (tool === 'reach' && p.doc) { S.reach = { pane: p.index, at: toWorld(p, sx, sy) }; }
      invalidate();
    });
    p.canvas.addEventListener('pointermove', (e) => {
      const [sx, sy] = local(e);
      const [wx, wy] = toWorld(p, sx, sy);
      $('cursor').textContent = `x ${fmt(wx, 1)}  y ${fmt(wy, 1)}`;
      if (drag) {
        if (Math.hypot(sx - drag.sx, sy - drag.sy) > 3) drag.moved = true;
        if (drag.tool === 'pan') {
          S.view.cx = drag.view.cx - (sx - drag.sx) / S.view.scale;
          S.view.cy = drag.view.cy + (sy - drag.sy) / S.view.scale;
        } else if (drag.tool === 'measure' && S.ruler) { const at = snap(p, sx, sy); S.ruler.b = at.at; S.ruler.sb = at; }
        $('tip').hidden = true;
        invalidate();
        return;
      }
      const hit = pick(p, sx, sy);
      const changed = JSON.stringify(hit && [hit.type, hit.index, hit.pane]) !== JSON.stringify(S.hover && [S.hover.type, S.hover.index, S.hover.pane]);
      S.hover = hit;
      if (hit) showTip(describe(p, hit), e.clientX, e.clientY); else $('tip').hidden = true;
      if (changed) invalidate();
    });
    p.canvas.addEventListener('pointerup', (e) => {
      if (drag && !drag.moved && drag.tool === 'pan') {
        const [sx, sy] = local(e);
        S.pinned = pick(p, sx, sy);
        refreshDetails();
        invalidate();
      }
      drag = null;
    });
    p.canvas.addEventListener('pointerleave', () => { S.hover = null; $('tip').hidden = true; invalidate(); });
    p.canvas.addEventListener('wheel', (e) => {
      e.preventDefault();
      const [sx, sy] = local(e);
      const [wx, wy] = toWorld(p, sx, sy);
      const factor = Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0015));
      S.view.scale = Math.max(0.05, Math.min(200, S.view.scale * factor));
      const [nx, ny] = toWorld(p, sx, sy);
      S.view.cx += wx - nx; S.view.cy += wy - ny;
      invalidate();
    }, { passive: false });
  }

  // ---- side panel ----------------------------------------------------------------

  function setStatus(text, error = false) {
    const node = $('status');
    if (!node) return;
    node.textContent = text; node.className = error ? 'error' : 'note';
  }

  function badge(split, long = false) {
    return split ? el('span', { class: `badge ${split.kind}`, title: split.text }, long ? split.text : split.kind) : null;
  }

  function refreshTitles() {
    const titles = $('titles');
    titles.replaceChildren(...visiblePanes().map((p) => el('div', { class: 'title' },
      S.compare ? el('span', { class: 'pane-tag' }, p.index ? 'B' : 'A') : null,
      p.doc ? p.doc.name : 'no stage', p.doc ? badge(p.doc.split, true) : null,
      p.doc && p.doc.warnings.length ? el('span', { class: 'badge warn', title: p.doc.warnings.join('\n') }, 'warning') : null)));
    const held = visiblePanes().filter((p) => p.doc && p.doc.split && p.doc.split.kind === 'held-out');
    const banner = $('banner');
    banner.hidden = !held.length;
    banner.textContent = held.length ? `Held-out evaluation material: ${held.map((p) => `${p.doc.name} (${p.doc.split.text})`).join('; ')}` : '';
    document.title = visiblePanes().map((p) => (p.doc ? p.doc.name : '')).filter(Boolean).join(' vs ') + ' · Stage Viewer';
  }

  const TABS = embeddedSuite ? [['suite', 'Suite']] : embedded ? [['stages', 'Stages']]
    : [['courses', 'Courses'], ['generate', 'Generate'], ['browse', 'Browse'], ['elements', 'Elements'], ['suite', 'Suite']];

  function refreshTabs() {
    $('tabs').replaceChildren(...TABS.map(([key, name]) => el('button', {
      class: S.tab === key ? 'active' : '', role: 'tab',
      onclick: () => { S.tab = key; refreshTabs(); renderTab(); },
    }, name)));
  }

  function renderTab() {
    const body = $('tab-body');
    const status = el('div', { id: 'status', class: 'note' });
    const into = S.compare ? el('div', { class: 'note' }, `Loads into pane ${S.active ? 'B' : 'A'} (click a pane to choose).`) : null;
    if (S.tab === 'stages') {
      fill(body, into, el('div', { class: 'list' }, embedded.map((doc, i) => el('button', {
        onclick: () => setDoc(structuredClone(doc)),
      }, el('span', {}, doc.name), badge(doc.split)))), status);
    } else if (S.tab === 'courses') {
      fill(body, into, el('div', { class: 'list' }, (S.catalog ? S.catalog.courses : []).map((c) => el('button', {
        onclick: () => load({ source: 'course', name: c.name }),
      }, el('span', {}, c.name.replace(/-targets$/, '')), badge(c.split)))), status);
    } else if (S.tab === 'generate') renderGenerate(body, into, status);
    else if (S.tab === 'browse') renderBrowse(body, into, status);
    else if (S.tab === 'elements') renderElements(body, into, status);
    else if (S.tab === 'suite') renderSuite(body, into, status);
  }

  // ---- suite gallery -------------------------------------------------------------

  function suiteRows() {
    const g = S.suite, rows = g.data ? g.data.rows : [];
    return rows.filter((r) => {
      if (g.status === 'solved' && r.solvable !== 'yes') return false;
      if (g.status === 'unknown' && r.solvable !== 'unknown') return false;
      if (g.status === 'unlabelled' && r.status === 'labelled') return false;
      if (g.status === 'never' && !(r.oracle && r.oracle.never_broken.length)) return false;
      if (g.pieces && !(r.pieces && r.pieces.length)) return false;
      if (g.element && !(r.pieces || []).some((p) => p.element === g.element)) return false;
      return true;
    });
  }

  function reachText(row) {
    const r = row.reach;
    if (!r) return null;
    if (r.pending) return 'fill …';
    return r.targets != null ? `fill ${r.targets}/${r.of}` : null;
  }

  function drawThumb(canvas, row) {
    const W = 96, H = 64, dpr = window.devicePixelRatio || 1;
    canvas.width = W * dpr; canvas.height = H * dpr; canvas.style.width = W + 'px'; canvas.style.height = H + 'px';
    const ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = col('--canvas'); ctx.fillRect(0, 0, W, H);
    const t = row.thumb;
    if (!t) return;
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    const add = (x, y) => { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); };
    for (const l of t.lines) { add(l[0], l[1]); add(l[2], l[3]); }
    for (const q of t.targets) add(q[0], q[1]);
    const k = Math.min((W - 6) / Math.max(x1 - x0, 1), (H - 6) / Math.max(y1 - y0, 1));
    const X = (x) => 3 + (x - x0) * k + ((W - 6) - (x1 - x0) * k) / 2, Y = (y) => H - 3 - (y - y0) * k - ((H - 6) - (y1 - y0) * k) / 2;
    ctx.lineWidth = 1;
    for (const [ax, ay, bx, by, kind, platform] of t.lines) {
      ctx.strokeStyle = lineColor(kind); ctx.setLineDash(platform ? [2, 2] : []);
      ctx.beginPath(); ctx.moveTo(X(ax), Y(ay)); ctx.lineTo(X(bx), Y(by)); ctx.stroke();
    }
    ctx.setLineDash([]);
    const never = new Set(row.oracle ? row.oracle.never_broken : []);
    const unreachable = new Set(row.reach && row.reach.unreachable ? row.reach.unreachable : []);
    t.targets.forEach(([x, y], i) => {
      ctx.fillStyle = never.has(i) ? col('--never') : col('--target');
      ctx.beginPath(); ctx.arc(X(x), Y(y), never.has(i) ? 2.6 : 2, 0, Math.PI * 2); ctx.fill();
      if (unreachable.has(i)) { ctx.strokeStyle = col('--select'); ctx.beginPath(); ctx.arc(X(x), Y(y), 4, 0, Math.PI * 2); ctx.stroke(); }
    });
    ctx.fillStyle = col('--spawn'); ctx.fillRect(X(t.spawn[0]) - 1.5, Y(t.spawn[1]) - 1.5, 3, 3);
  }

  async function loadSuite(path) {
    const g = S.suite;
    setStatus('loading suite...');
    try {
      g.data = await api('/api/suite', { path });
      g.path = g.data.path; store.set('suite', g.path);
      setStatus('');
    } catch (e) { setStatus(e.message, true); return; }
    renderTab();
    fillReach(g.data);
  }

  // Fill verdicts arrive one stage at a time (about a second each) so the
  // gallery shows at once; each also warms the stage's own load.
  async function fillReach(data) {
    if (embedded || !(S.catalog && S.catalog.reachability)) return;
    for (const row of data.rows) {
      if (S.suite.data !== data) return;
      if (!row.reach || !row.reach.pending) continue;
      try { row.reach = await api('/api/suite-reach', { stage: row.stage }); } catch (e) { row.reach = { reason: e.message }; }
      const node = document.querySelector(`[data-fill="${CSS.escape(String(row.seed))}"]`);
      if (node) node.textContent = reachText(row) || '';
      const thumb = document.querySelector(`canvas[data-thumb="${CSS.escape(String(row.seed))}"]`);
      if (thumb) drawThumb(thumb, row);
    }
  }

  async function openRow(row) {
    const g = S.suite;
    g.current = row.seed;
    for (const n of document.querySelectorAll('.gallery .stage')) n.classList.toggle('current', n.dataset.seed === String(row.seed));
    if (embedded) { if (row.document != null) setDoc(structuredClone(embedded[row.document])); return; }
    const replay = g.replay && S.catalog && S.catalog.replay;
    setStatus(row.run ? (replay ? 'loading run and replaying its best route...' : 'loading run...') : 'loading stage...');
    const mine = ++loadSerial;
    try {
      const doc = row.run ? await api('/api/run', { path: row.run, replay: replay ? '1' : '0' }) : await api('/api/stage', { source: 'file', path: row.stage });
      if (mine !== loadSerial) return;
      setDoc(doc);
      setStatus('');
    } catch (e) { if (mine === loadSerial) setStatus(e.message, true); }
  }

  function stepSuite(delta) {
    const rows = suiteRows();
    if (!rows.length) return;
    const at = rows.findIndex((r) => r.seed === S.suite.current);
    const next = rows[at < 0 ? 0 : (at + delta + rows.length) % rows.length];
    openRow(next);
    const node = document.querySelector(`.gallery .stage[data-seed="${CSS.escape(String(next.seed))}"]`);
    if (node) node.scrollIntoView({ block: 'nearest' });
  }

  function renderSuite(body, into, status) {
    const g = S.suite;
    const head = [];
    if (!embedded) {
      const path = el('input', { type: 'text', value: g.path, style: 'flex:1;min-width:0', 'aria-label': 'Suite folder' });
      path.addEventListener('keydown', (e) => { if (e.key === 'Enter') loadSuite(path.value); });
      head.push(el('div', { class: 'row' }, path, el('button', { onclick: () => loadSuite(path.value) }, g.data ? 'Reload' : 'Load')));
      if (S.catalog && S.catalog.replay) {
        const replay = el('input', { type: 'checkbox', checked: g.replay, onchange: () => { g.replay = replay.checked; } });
        head.push(el('label', { class: 'inline', title: 'Replay each oracle best.json on the native build' }, replay, 'replay best route'));
      }
    }
    if (!g.data) { fill(body, into, head, el('p', { class: 'note' }, 'A stage-suite folder: <seed>/stage.json, labels.json and oracle-*/.'), status); return; }
    const all = g.data.rows;
    const elements = [...new Set(all.flatMap((r) => (r.pieces || []).map((p) => p.element)))].sort();
    const rerender = () => renderSuite(body, into, status);
    const statusSel = el('select', { onchange: () => { g.status = statusSel.value; rerender(); } },
      [['all', 'all stages'], ['solved', 'solved'], ['unknown', 'unknown'], ['never', 'targets never broken'], ['unlabelled', 'not labelled yet']]
        .map(([v, t]) => el('option', { value: v, selected: g.status === v }, t)));
    const pieces = el('input', { type: 'checkbox', checked: g.pieces, onchange: () => { g.pieces = pieces.checked; rerender(); } });
    const element = el('select', { onchange: () => { g.element = element.value; rerender(); } },
      el('option', { value: '' }, 'any element'), elements.map((n) => el('option', { value: n, selected: g.element === n }, n)));
    const rows = suiteRows();
    const solved = all.filter((r) => r.solvable === 'yes').length, labelled = all.filter((r) => r.status === 'labelled').length;
    const suiteInfo = g.data.suite ? `${g.data.suite.params || 'stages'}, oracle ${g.data.suite.minutes ?? '?'} min` : '';
    const gallery = el('div', { class: 'gallery' }, rows.map((r) => {
      const canvas = el('canvas', { 'data-thumb': String(r.seed) });
      drawThumb(canvas, r);
      const o = r.oracle;
      const lines = [
        el('div', { class: 'head' }, el('b', {}, String(r.seed)),
          r.status === 'labelled' ? el('span', { class: `badge ${r.solvable === 'yes' ? 'training' : 'unknown'}` }, r.solvable)
            : el('span', { class: 'badge warn' }, r.status),
          r.difficulty != null ? el('span', { class: 'muted' }, `d ${(r.difficulty / 1e6).toFixed(2)}M`) : null),
        el('div', { class: 'muted', title: 'targets the oracle broke · targets the flood fill reaches' }, o ? `hit ${o.targets}/10 · ` : '',
          el('span', { 'data-fill': String(r.seed) }, reachText(r) || '')),
        o && o.never_broken.length ? el('div', { class: 'never' }, `never: ${o.never_broken.join(', ')}`) : null,
        r.pieces && r.pieces.length ? el('div', { class: 'pieces' }, r.pieces.map(Core.pieceLabel).join('; ')) : null,
        r.error ? el('div', { class: 'error' }, r.error) : null,
      ];
      return el('button', { class: `stage${g.current === r.seed ? ' current' : ''}`, 'data-seed': String(r.seed), onclick: () => openRow(r) },
        canvas, el('div', { class: 'info' }, lines));
    }));
    fill(body, into, head,
      el('div', { class: 'row' }, statusSel, el('label', { class: 'inline' }, pieces, 'has pieces'), element),
      el('p', { class: 'note' }, `${rows.length} of ${all.length} shown · ${solved} solved · ${labelled} labelled${suiteInfo ? ' · ' + suiteInfo : ''} · ] and [ step`),
      gallery, status);
  }

  function renderGenerate(body, into, status) {
    const c = S.catalog || { presets: ['default'], jitter_sources: [], seed_ranges: {} };
    const preset = el('select', {}, c.presets.map((p) => el('option', { value: p, selected: p === (store.get('preset') || 'default') }, p)));
    const seed = el('input', { type: 'number', value: store.get('seed') || '1000' });
    const go = (delta = 0) => {
      seed.value = String(Number(seed.value || 0) + delta);
      store.set('preset', preset.value); store.set('seed', seed.value);
      load({ source: 'generated', preset: preset.value, seed: seed.value }, { keepView: false });
    };
    const course = el('select', {}, c.jitter_sources.map((n) => el('option', { value: n, selected: n === store.get('jcourse') }, n)));
    const jseed = el('input', { type: 'number', value: store.get('jseed') || '1000' });
    const jgo = (delta = 0) => {
      jseed.value = String(Number(jseed.value || 0) + delta);
      store.set('jcourse', course.value); store.set('jseed', jseed.value);
      load({ source: 'jitter', course: course.value, seed: jseed.value });
    };
    const ranges = c.seed_ranges || {};
    const span = (k) => (ranges[k] ? `${ranges[k][0]}–${ranges[k][1]}` : '?');
    fill(body, into,
      el('h2', {}, 'Generated stage'),
      el('div', { class: 'row' }, el('label', {}, 'preset'), preset),
      el('div', { class: 'row' }, el('label', {}, 'seed'), seed,
        el('button', { onclick: () => go(-1) }, '−'), el('button', { onclick: () => go(1) }, '+'), el('button', { onclick: () => go() }, 'Load')),
      el('h2', { style: 'margin-top:12px' }, 'Jittered course'),
      el('div', { class: 'row' }, course),
      el('div', { class: 'row' }, el('label', {}, 'seed'), jseed,
        el('button', { onclick: () => jgo(-1) }, '−'), el('button', { onclick: () => jgo(1) }, '+'), el('button', { onclick: () => jgo() }, 'Load')),
      el('p', { class: 'note' }, `Training seeds ${span('training_generator_seeds')}; held-out generator seeds ${span('held_out_generator_seeds')}; held-out jitter seeds ${span('held_out_jitter_seeds')}.`),
      status);
  }

  async function renderBrowse(body, into, status) {
    fill(body, into, el('div', { class: 'note' }, 'listing...'), status);
    let listing;
    try { listing = await api('/api/ls', { path: S.browse }); } catch (e) {
      S.browse = 'local/search';
      fill(body, into, el('div', { class: 'error' }, e.message), status);
      return;
    }
    store.set('browse', listing.path);
    const go = (path) => { S.browse = path; renderBrowse(body, into, status); };
    const replay = el('input', { type: 'checkbox', disabled: !(S.catalog && S.catalog.replay) });
    const openRun = async () => {
      setStatus(replay.checked ? 'loading run and replaying best.json...' : 'loading run...');
      try { setDoc(await api('/api/run', { path: listing.path, replay: replay.checked ? '1' : '0' })); setStatus(''); } catch (e) { setStatus(e.message, true); }
    };
    const file = (name) => `${listing.path}/${name}`;
    const entry = (e) => {
      const actions = {
        dir: () => go(file(e.name)),
        stage: () => load({ source: 'file', path: file(e.name) }),
        overlay: async () => { setStatus('loading overlay...'); try { addOverlay(await api('/api/overlay', { path: file(e.name) })); setStatus(''); } catch (x) { setStatus(x.message, true); } },
        route: async () => {
          if (!(S.catalog && S.catalog.replay)) { setStatus('replaying a route needs the server started with --build-dir', true); return; }
          setStatus('replaying route on the native build...');
          try { addOverlay(await api('/api/overlay', { path: file(e.name) })); setStatus(''); } catch (x) { setStatus(x.message, true); }
        },
      };
      const label = { dir: '/', stage: 'stage', overlay: 'overlay', route: 'route', labels: 'labels', json: '' }[e.kind];
      return el('button', { onclick: actions[e.kind] || null, disabled: !actions[e.kind] },
        el('span', {}, e.name + (e.kind === 'dir' ? '/' : '')), el('span', { class: 'kind' }, label === '/' ? '' : label));
    };
    fill(body, into,
      el('div', { class: 'row' }, el('button', { onclick: () => listing.parent && go(listing.parent), disabled: !listing.parent }, 'Up'),
        el('span', { class: 'mono', style: 'overflow-wrap:anywhere' }, listing.path)),
      listing.suite ? el('div', { class: 'row' }, el('button', { onclick: () => { S.tab = 'suite'; refreshTabs(); renderTab(); loadSuite(listing.path); } }, 'Open as suite')) : null,
      listing.run ? el('div', { class: 'row' }, el('button', { onclick: openRun }, 'Open run'),
        el('label', { class: 'inline', title: S.catalog && S.catalog.replay ? 'Replay best.json on the native build' : 'Start the server with --build-dir to replay routes' }, replay, 'replay best.json')) : null,
      el('div', { class: 'list', style: 'max-height:360px' }, listing.entries.map(entry)),
      status);
  }

  async function renderElements(body, into, status) {
    if (!S.elements) {
      fill(body, el('div', { class: 'note' }, 'loading elements...'));
      try { S.elements = await api('/api/elements'); } catch (e) { S.elements = { available: false, reason: e.message }; }
    }
    if (!S.elements.available) {
      fill(body, el('p', { class: 'note' }, 'Elements: not available yet.'), el('p', { class: 'note' }, S.elements.reason || ''),
        el('button', { onclick: () => { S.elements = null; renderElements(body, into, status); } }, 'Check again'));
      return;
    }
    const list = S.elements.elements;
    const state = S.elementState || (S.elementState = { name: list[0] && list[0].name, knobs: {}, mirror: false, angle: 0, sx: 1, sy: 1 });
    const spec = list.find((e) => e.name === state.name) || list[0];
    if (!spec) { fill(body, el('p', { class: 'note' }, 'No elements defined.')); return; }
    let timer = null, serial = 0;
    const request = (fresh) => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const mine = ++serial;
        setStatus('building...');
        try {
          const doc = await api('/api/stage', { source: 'element', name: spec.name, knobs: JSON.stringify(state.knobs),
            mirror: state.mirror ? '1' : '0', angle: state.angle, sx: state.sx, sy: state.sy });
          if (mine === serial) { setDoc(doc, { keepView: !fresh }); setStatus(''); }
        } catch (e) { if (mine === serial) setStatus(e.message, true); }
      }, 60);
    };
    const slider = (label, value, low, high, step, unit, doc, onInput) => {
      const out = el('span', { class: 'mono' }, `${fmt(value)}${unit ? ' ' + unit : ''}`);
      const input = el('input', { type: 'range', min: low, max: high, step, value });
      input.addEventListener('input', () => { out.textContent = `${fmt(Number(input.value))}${unit ? ' ' + unit : ''}`; onInput(Number(input.value)); });
      return el('div', { class: 'knob', title: doc || '' }, el('div', { class: 'head' }, el('label', {}, label), out), input);
    };
    const select = el('select', { onchange: () => { state.name = select.value; state.knobs = {}; renderElements(body, into, status); request(true); } },
      list.map((e) => el('option', { value: e.name, selected: e.name === spec.name }, e.name)));
    const knobs = Object.entries(spec.knobs).map(([name, k]) => {
      if (!(name in state.knobs)) state.knobs[name] = k.default;
      const step = k.integer ? 1 : (k.high - k.low) / 200 || 0.01;
      return slider(name, state.knobs[name], k.low, k.high, step, k.unit, k.doc, (v) => { state.knobs[name] = v; request(false); });
    });
    const mirror = el('input', { type: 'checkbox', checked: state.mirror, onchange: () => { state.mirror = mirror.checked; request(false); } });
    fill(body, into, el('div', { class: 'row' }, select, el('button', { onclick: () => request(true) }, 'Show')),
      spec.doc ? el('p', { class: 'note' }, spec.doc) : null,
      ...knobs,
      el('h2', { style: 'margin-top:10px' }, 'Transform'),
      el('label', { class: 'inline' }, mirror, 'mirror x'),
      slider('angle', state.angle, -180, 180, 1, '°', 'rotation; line kinds re-derived by the 60-degree rule', (v) => { state.angle = v; request(false); }),
      slider('scale x', state.sx, 0.5, 2, 0.01, '', '', (v) => { state.sx = v; request(false); }),
      slider('scale y', state.sy, 0.5, 2, 0.01, '', '', (v) => { state.sy = v; request(false); }),
      el('div', { class: 'row' }, el('button', { onclick: () => { state.knobs = {}; state.mirror = false; state.angle = 0; state.sx = 1; state.sy = 1; renderElements(body, into, status); request(true); } }, 'Reset')),
      status);
  }

  function refreshLayers() {
    $('layers').replaceChildren(...LAYERS.map(([key, name]) => {
      const box = el('input', { type: 'checkbox', checked: S.layers[key] });
      box.addEventListener('change', () => { S.layers[key] = box.checked; store.set('layers', JSON.stringify(S.layers)); invalidate(); refreshDetails(); });
      return el('label', {}, box, name);
    }));
    // A hit lands when the hitbox centre comes within hurt radius + hitbox
    // radius of the target's centre, so a hitbox radius draws that contact ring.
    const attack = el('input', { type: 'number', min: 0, max: 40, step: 0.5, value: S.attackRadius, style: 'width:5em',
      title: 'Hitbox radius (world units, after fighter or item scale) for a dashed contact ring; 0 hides it' });
    attack.addEventListener('input', () => { S.attackRadius = Math.max(0, Number(attack.value) || 0); store.set('attack-radius', String(S.attackRadius)); invalidate(); refreshDetails(); });
    fill($('hit-controls'), el('div', { class: 'row' }, el('label', {}, 'hitbox radius'), attack));
  }

  function refreshOverlays() {
    const p = S.panes[S.active];
    const section = $('overlay-section');
    const errors = p.errors || [];
    section.hidden = !p.overlays.length && !errors.length;
    $('overlay-list').replaceChildren(...p.overlays.map((o, i) => {
      const box = el('input', { type: 'checkbox', checked: o.visible });
      box.addEventListener('change', () => { o.visible = box.checked; updateTimeline(); invalidate(); refreshDetails(); });
      const count = o.cells ? `${o.cells.x.length} cells` : o.states ? `${o.states.x.length} ticks${o.replayed ? ', replayed' : ''}` : '';
      return el('div', { class: 'row' }, el('label', { class: 'inline', title: o.path }, box, `${o.kind}`),
        el('span', { class: 'muted' }, count),
        el('button', { class: 'ghost', title: 'Remove', onclick: () => { p.overlays.splice(i, 1); updateTimeline(); refreshSide(); invalidate(); } }, '×'));
    }), ...errors.map((o) => el('div', { class: 'error' }, `${o.path}: ${o.error}`)));
    const color = el('select', { onchange: () => { S.cellColor = color.value; invalidate(); } },
      el('option', { value: 'tick', selected: S.cellColor === 'tick' }, 'colour by tick'),
      el('option', { value: 'level', selected: S.cellColor === 'level' }, 'colour by targets broken'));
    const lo = el('input', { type: 'number', min: 0, max: 10, value: S.levelMin, style: 'width:4em' });
    const hi = el('input', { type: 'number', min: 0, max: 10, value: S.levelMax, style: 'width:4em' });
    const apply = () => { S.levelMin = Number(lo.value); S.levelMax = Number(hi.value); invalidate(); };
    lo.addEventListener('input', apply); hi.addEventListener('input', apply);
    const cells = p.overlays.some((o) => o.cells);
    fill($('overlay-controls'), cells ? el('div', {},
      el('div', { class: 'row' }, color),
      el('div', { class: 'row' }, el('label', {}, 'targets broken'), lo, el('span', {}, 'to'), hi),
      el('p', { class: 'note' }, 'Cells: blue early, red late; archive cell size is how often the search picked it.')) : null);
  }

  function refreshDetails() {
    const p = S.panes[S.active];
    const node = $('details');
    if (!p.doc) { node.replaceChildren(el('p', { class: 'note' }, 'No stage loaded.')); return; }
    const doc = p.doc;
    const src = doc.source || {};
    const rows = [['stage', doc.name], ['split', doc.split ? doc.split.text : '?'],
      ['source', Object.entries(src).filter(([k]) => k !== 'sha256').map(([k, v]) => `${k} ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(', ')],
      ['loop', doc.frames > 1 ? `${doc.end_frame} frames` : 'static'],
      ['counts', `${doc.describe.lines} lines, ${doc.describe.collision_joints} collision joints, ${doc.describe.bindings} bound, ${doc.describe.hazard_lines} hazard lines, ${doc.flippers.length} flippers`]];
    if (doc.labels) {
      const l = doc.labels;
      rows.push(['labels', `solvable ${l.solvable}${l.params ? `, params ${l.params}` : ''}${l.difficulty != null ? `, difficulty ${l.difficulty}` : ''}`]);
      if (l.oracle) rows.push(['oracle', l.oracle.map((o) => `seed ${o.seed}: ${o.completed ? 'completed' : 'not completed'}, ${o.targets} targets`).join('; ')]);
    }
    const never = Core.neverBroken(doc);
    if (never) rows.push(['never broken', never.size ? [...never].join(', ') : 'none']);
    if (doc.pieces && doc.pieces.length) {
      rows.push(['pieces', doc.pieces.map((piece) => `${Core.pieceLabel(piece)} (targets ${(piece.targets || []).join(', ') || 'none'}${piece.spawn ? ', spawn' : ''})`).join('; ')]);
    }
    const reach = doc.reachability;
    if (reach) {
      // Parked placeholders are no targets of the stage, so the count leaves them out.
      const parked = new Set(doc.parked || []);
      const live = reach.available ? reach.targets.filter((t) => !parked.has(t.index)) : [];
      rows.push(['fill', reach.available ? `${live.filter((t) => t.reachable).length}/${live.length} targets reachable, ${reach.reachable.length} cells of ${fmt(reach.cell)}` : reach.reason]);
    }
    const t = trace(p);
    const children = [el('dl', { class: 'kv' }, rows.flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)]))];
    for (const w of doc.warnings) children.push(el('div', { class: 'warn-box' }, w));
    for (const piece of doc.pieces || []) for (const n of piece.notes || []) children.push(el('p', { class: 'note' }, `${piece.element}: ${n}`));
    if (doc.outline) {
      const changed = doc.outline.edges.filter((e) => e.kind !== e.kind_local).length;
      children.push(el('p', { class: 'note' }, `${changed} of ${doc.outline.edges.length} element edges changed kind under the transform` +
        (doc.parked && doc.parked.length ? `; targets ${doc.parked.join(', ')} are parked placeholders` : '')));
      for (const n of doc.outline.notes || []) children.push(el('p', { class: 'note' }, n));
    }
    if (t) {
      const s = t.states, row = Core.traceRow(s, S.tick);
      if (row >= 0) children.push(el('h2', { style: 'margin-top:10px' }, 'Fighter on this tick'), el('dl', { class: 'kv' }, [
        ['position', `${fmt(s.x[row])}, ${fmt(s.y[row])}`], ['velocity', `${fmt(s.vx[row], 3)}, ${fmt(s.vy[row], 3)}`],
        ['motion', `${s.motion_id[row]} ${s.ground_or_air[row] ? 'air' : 'ground'}`], ['jumps used', s.jumps_used[row]],
        ['broken', `${Core.popcount(s.broken_targets[row] || 0)} targets`], ['percent', s.percent[row]],
      ].flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, String(v))])));
    }
    if (S.pinned && S.pinned.pane === p.index) {
      children.push(el('h2', { style: 'margin-top:10px' }, 'Selection'),
        el('dl', { class: 'kv' }, describe(p, S.pinned).flatMap(([k, v]) => [el('dt', {}, k), el('dd', {}, v)])));
    }
    children.push(legend());
    node.replaceChildren(...children);
  }

  function legend() {
    const item = (color, label, dash) => el('span', {}, el('span', { class: 'swatch', style: `background:${dash ? `repeating-linear-gradient(90deg, ${color} 0 5px, transparent 5px 8px)` : color}` }), label);
    return el('div', { class: 'legend' }, item(col('--floor'), 'floor'), item(col('--ceiling'), 'ceiling'),
      item(col('--lwall'), 'left wall'), item(col('--rwall'), 'right wall'), item(col('--floor'), 'pass-through', true),
      item(col('--hazard'), 'hazard'), item(col('--target'), Core.hurtRadius(S.panes[S.active].doc) && S.layers.hitareas ? `target (r ${fmt(Core.hurtRadius(S.panes[S.active].doc), 2)})` : 'target'), item(col('--flipper'), 'flipper'),
      item(col('--camera'), 'camera', true), item(col('--blast'), 'blast zone', true), item(col('--traj'), 'trajectory'),
      item(col('--engine'), 'engine lines', true), item(col('--never'), 'never broken'), item(col('--select'), 'fill: unreachable', true),
      item(col('--piece'), 'piece bounds', true), item(col('--reachfill'), 'reachable fill'));
  }

  function refreshSide() {
    for (const p of S.panes) p.node.classList.toggle('active', p.index === S.active);
    refreshTitles(); refreshOverlays(); refreshDetails();
    if (S.compare && ['courses', 'generate', 'stages'].includes(S.tab)) renderTab();
  }

  // ---- timeline ------------------------------------------------------------------------

  function updateTimeline() {
    const top = maxTick();
    const slider = $('tick');
    slider.max = String(top);
    slider.disabled = top === 0;
    $('play').disabled = top === 0;
    if (S.tick > top) S.tick = 0;
    syncTick();
  }
  function syncTick() {
    $('tick').value = String(S.tick);
    const p = S.panes[S.active];
    const doc = p.doc;
    const frame = doc && doc.frames > 1 ? ` · frame ${Core.frameIndex(doc, S.tick)} of ${doc.end_frame}` : doc ? ' · static stage' : '';
    $('tick-label').textContent = `tick ${S.tick}${frame}`;
    if (trace(p)) refreshDetails();
    invalidate();
  }
  function setTick(t) { const top = maxTick(); S.tick = Math.max(0, Math.min(top, t)); syncTick(); }
  function setPlaying(on) { S.playing = on && maxTick() > 0; $('play').textContent = S.playing ? 'Pause' : 'Play'; S.last = 0; }

  // ---- shell -----------------------------------------------------------------------

  function setTool(tool) {
    S.tool = tool;
    for (const b of document.querySelectorAll('#tools button')) b.classList.toggle('active', b.dataset.tool === tool);
    for (const p of S.panes) p.canvas.style.cursor = tool === 'pan' ? 'grab' : 'crosshair';
  }

  function setCompare(on) {
    S.compare = on;
    $('compare').checked = on;
    $('panes').classList.toggle('two', on);
    $('panes').replaceChildren(...visiblePanes().map((p) => p.node));
    if (!on) S.active = 0;
    updateTimeline(); refreshSide(); renderTab(); invalidate();
  }

  const THEMES = ['auto', 'light', 'dark'];
  function setTheme(theme) {
    if (theme === 'auto') delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = theme;
    $('theme').textContent = theme;
    store.set('theme', theme);
    readColors(); refreshDetails(); invalidate();
  }

  function init() {
    S.panes = [newPane(0), newPane(1)];
    $('panes').replaceChildren(S.panes[0].node);
    setTheme(store.get('theme') || 'auto');
    matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { readColors(); invalidate(); });
    $('theme').addEventListener('click', () => setTheme(THEMES[(THEMES.indexOf($('theme').textContent) + 1) % THEMES.length]));
    $('toggle-side').addEventListener('click', () => {
      const narrow = matchMedia('(max-width: 760px)').matches;
      document.body.classList.toggle(narrow ? 'side-shown' : 'side-hidden');
      setTimeout(invalidate, 0);
    });
    for (const b of document.querySelectorAll('#tools button')) b.addEventListener('click', () => setTool(b.dataset.tool));
    $('fit').addEventListener('click', fit);
    $('fit-blast').addEventListener('click', fitBlast);
    $('compare').addEventListener('change', () => setCompare($('compare').checked));
    $('play').addEventListener('click', () => setPlaying(!S.playing));
    $('step-back').addEventListener('click', (e) => setTick(S.tick - (e.shiftKey ? 10 : 1)));
    $('step-fwd').addEventListener('click', (e) => setTick(S.tick + (e.shiftKey ? 10 : 1)));
    $('tick').addEventListener('input', () => setTick(Number($('tick').value)));
    $('speed').addEventListener('change', () => { S.speed = Number($('speed').value); });
    window.addEventListener('resize', invalidate);
    new ResizeObserver(invalidate).observe($('panes'));
    window.addEventListener('keydown', (e) => {
      if (e.target.closest('input, select, textarea') && e.target.type !== 'range' && e.target.type !== 'checkbox') return;
      const keys = {
        ' ': () => setPlaying(!S.playing), ArrowLeft: () => setTick(S.tick - (e.shiftKey ? 10 : 1)),
        ArrowRight: () => setTick(S.tick + (e.shiftKey ? 10 : 1)), f: fit, p: () => setTool('pan'), m: () => setTool('measure'),
        r: () => setTool('reach'), ']': () => stepSuite(1), '[': () => stepSuite(-1), j: () => stepSuite(1), k: () => stepSuite(-1), Escape: () => { S.ruler = null; S.reach = null; S.pinned = null; refreshDetails(); invalidate(); },
      };
      const action = keys[e.key];
      if (action) { e.preventDefault(); action(); }
    });
    setTool('pan');
    refreshLayers(); refreshTabs(); refreshSide(); updateTimeline();
    requestAnimationFrame(frameLoop);
    if (embeddedSuite) {
      refreshTabs(); renderTab();
      const first = embeddedSuite.rows.find((r) => r.document != null);
      if (first) openRow(first);
      return;
    }
    if (embedded) {
      setDoc(structuredClone(embedded[0]));
      if (embedded.length > 1) { setCompare(true); S.active = 1; setDoc(structuredClone(embedded[1]), { keepView: true }); S.active = 0; fit(); refreshSide(); }
      renderTab();
      return;
    }
    api('/api/catalog').then((c) => {
      S.catalog = c; renderTab();
      const last = store.get('last');
      if (last) { try { load(JSON.parse(last)); } catch (e) { /* stale */ } }
    }).catch((e) => { $('tab-body').replaceChildren(el('div', { class: 'error' }, `server unreachable: ${e.message}`)); });
    renderTab();
  }

  init();
})();
