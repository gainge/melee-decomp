'use strict';
const $ = id => document.getElementById(id);
const key = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const option = (value, title = value) => new Option(title, value);
const shell = s => /^[a-zA-Z0-9_.,=/:+-]+$/.test(s) ? s : "'" + s.replaceAll("'", "'\\''") + "'";
const gib = n => (n / 1073741824).toFixed(1) + ' GiB';
const active = s => ['starting', 'running', 'stopping', 'queued'].includes(s);
let config, listing, historyRows = [], selected, current, launchKey = key(), verifyKey, registration;
let routeRequest = 0, previewed;
const cpuSamples = new Map();
const pendingActions = new Map();

function notice(error) {
  const box = $('result').open ? $('route-error') : $('error');
  box.textContent = error.message || String(error);
  if (! $('result').open) box.scrollIntoView({block:'nearest'});
}
function button(title, action) {
  const node = el('button', title);
  node.type = 'button';
  node.onclick = async () => {
    node.disabled = true;
    try { await action(); } catch (error) { notice(error); }
    finally { node.disabled = false; }
  };
  return node;
}
async function api(name, args = {}, post = false) {
  const q = new URLSearchParams(args);
  const response = await fetch('/api/search/' + name + (post ? '' : '?' + q), post ? {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(args)
  } : {});
  const data = await response.json();
  if (!response.ok) throw Error(data.error || response.statusText);
  return data;
}
const post = (op, args) => api(op, args, true);
function invalidate() {
  previewed = null;
  $('preview-result').hidden = true;
  launchKey = key();
}
async function changeOrigin() {
  const serial = ++routeRequest;
  const id = $('origin').value;
  $('route').value = '';
  $('routes').replaceChildren();
  if (id) {
    const choices = await api('routes', {origin:id});
    if (serial !== routeRequest) return;
    $('routes').replaceChildren(...choices.map(r => option(r.path, r.ticks + ' ticks · ' + r.path)));
  }
}
let pairingVersion = 0;
async function pairing(origin, refresh = true) {
  const version = ++pairingVersion;
  $('preview').disabled = true;
  if (refresh) {
    const latest = await api('origins');
    if (version !== pairingVersion) return;
    config.origins = latest;
  }
  $('rng-codes').disabled = !config.steered.includes($('fighter').value);
  const vocabularies = config.vocabularies[$('fighter').value] || {shared: [], sources: []};
  $('vocab-names').replaceChildren(...vocabularies.shared.map(name => option(name)));
  $('vocab-files').replaceChildren(...vocabularies.sources.map(path => option(path)));
  const choices = config.origins.filter(r => r.fighter === $('fighter').value && r.course === $('course').value && r.ibg === $('ibg').checked && r.rng_codes === $('rng-codes').checked && (r.current || r.id === origin));
  $('origin').replaceChildren(...(choices.length ? choices.map(r => option(r.id)) : [option('', 'Calibrate on Dolphin')]));
  if (origin && choices.some(c => c.id === origin)) $('origin').value = origin;
  $('origin-help').textContent = choices.length ? 'Seeds must use this exact start state.' :
    'Submitting prepares the missing origin on Dolphin, then starts the search when the host is available.';
  await changeOrigin();
  if(version === pairingVersion) $('preview').disabled = false;
}
function flags() {
  const spec = config.tools[$('tool').value], term = $('flag-filter').value.toLowerCase();
  const all = spec.flags.filter(f => !f.managed && (f.flags.join(' ') + ' ' + f.help).toLowerCase().includes(term));
  $('flags').replaceChildren(...all.flatMap(f => [el('code', f.flags.join(' / ')), el('p', f.help || 'Default: ' + f.default)]));
}
function tool() {
  const name = $('tool').value, spec = config.tools[name];
  $('purpose').textContent = spec.help;
  $('route-field').hidden = name === 'shot_survey';
  $('vocab-fields').hidden = ['search', 'pare', 'trim'].includes(name);
  $('common').replaceChildren();
  const names = {'hours':'Wall-clock hours', 'rounds':'Round limit', 'target':'Target scene ticks', 'arena':'Arena workers',
    'workers':name === 'frame_course' ? 'Trim workers' : 'Workers', 'minutes':'Wall-clock minutes', 'target-frames':'Target match frames',
    'from-tick':'Start scene tick', 'until':'Stop at stage', 'order':'Target order (comma separated)'};
  for (const flag of spec.common) {
    const field = spec.flags.find(f => f.flags.includes('--' + flag));
    const label = el('label', names[flag] || flag[0].toUpperCase() + flag.slice(1));
    const input = el('input');
    input.type = 'text';
    input.dataset.flag = flag;
    input.placeholder = field.default === null ? 'Optional' : String(field.default);
    input.title = field.help;
    label.append(input);
    $('common').append(label);
  }
  $('advanced').value = '';
  flags();
  invalidate();
}
function form() {
  const args = [];
  for (const input of $('common').querySelectorAll('input')) {
    if (input.value.trim()) args.push('--' + input.dataset.flag, shell(input.value.trim()));
  }
  const r = {tool:$('tool').value, fighter:$('fighter').value, course:$('course').value, ibg:$('ibg').checked, rng_codes:$('rng-codes').checked,
    origin:$('origin').value || null, calibrate:!$('origin').value, label:$('label').value,
    args:args.join(' ') + ' ' + $('advanced').value};
  if (!$('route-field').hidden && $('route').value.trim()) r.route = $('route').value.trim();
  if (!$('vocab-fields').hidden) {
    r.vocabulary = $('mode').value;
    r.vocab_name = $('vocab').value;
    if (r.vocabulary !== 'fresh') r.vocab_source = $('vocab-source').value;
  }
  return r;
}
function selectJob(id) {
  location.hash = 'job=' + encodeURIComponent(id);
  $('detail').scrollIntoView({block:'nearest'});
  return inspect(id);
}
const jobTitle = r => r.label || [config.tools[r.tool]?.title || r.tool || r.kind, r.fighter, r.course, r.ibg ? 'IBG' : '', r.rng_codes ? 'steered RNG' : ''].filter(Boolean).join(' · ');
function historyList() {
  const term = $('filter').value.toLowerCase();
  const jobs = (listing?.jobs || []).filter(r => !active(r.state)).sort((a,b) => (b.ended || b.created) - (a.ended || a.created)).map(r => ({...r, title:jobTitle(r)}));
  const old = historyRows.map(r => ({...r, title:r.name, state:'historical · ' + r.rounds + ' rounds' + (r.ticks ? ' · ' + r.ticks + ' ticks' : '')}));
  const rows = [...jobs, ...old].filter(r => (r.title + ' ' + r.state).toLowerCase().includes(term));
  $('history-list').replaceChildren(...rows.map(r => {
    const row = el('div', undefined, 'job-row');
    row.append(button(r.title, () => selectJob(r.id)), el('small', r.comparison || r.state));
    return row;
  }));
}
function hostMetric(title, value) {
  const box = el('div', undefined, 'metric');
  box.append(el('span', title), el('b', value));
  return box;
}
function cpuLabel(id, microseconds) {
  const now = performance.now(), previous = cpuSamples.get(id);
  cpuSamples.set(id, {cpu: microseconds, time: now});
  if (!previous || now <= previous.time || previous.cpu > microseconds) return 'sampling CPU';
  return ((microseconds - previous.cpu) / (1000 * (now - previous.time))).toFixed(1) + ' CPU cores';
}
function overview(data) {
  listing = data;
  const queue = data.jobs.filter(r => r.state === 'queued' && r.kind === 'search');
  const work = data.jobs.filter(r => active(r.state));
  $('service').textContent = data.online ? 'Queue service online · ' + new Date().toLocaleTimeString() : 'Queue service offline · submissions are saved';
  $('host').replaceChildren(hostMetric('Host load · 1 min', data.host.load[0].toFixed(1) + ' / ' + data.host.cores + ' CPUs'),
    hostMetric('Memory available', gib(data.host.available) + ' / ' + gib(data.host.total)), hostMetric('Waiting searches', queue.length),
    hostMetric('Direct searches', data.external.length));
  const list = $('queue');
  list.replaceChildren();
  if (!work.length && !data.external.length) list.append(el('p', 'Host available. No searches are queued.'));
  for (const direct of data.external) {
    const row = el('div', undefined, 'job-row');
    const id = 'direct-' + direct.pid + '-' + direct.start;
    const cpu = cpuLabel(id, direct.cpu_ticks * 1000000 / data.host.clock_ticks);
    row.append(button('Direct CLI · ' + jobTitle(direct), () => selectJob(id)),
      el('span', 'PID ' + direct.pid + ' · ' + direct.processes + ' processes · ' + cpu + ' · ' +
        gib(direct.rss_bytes) + ' summed RSS' + (queue.length ? ' · queue waiting' : '')));
    list.append(row);
  }
  for (const r of [...work.filter(r => r.state !== 'queued'), ...work.filter(r => r.state === 'queued')]) {
    const row = el('div', undefined, 'job-row');
    row.append(button(jobTitle(r), () => selectJob(r.id)), el('b', r.state));
    if (r.arena != null) row.append(el('span', r.arena + ' arena workers requested'));
    if (r.workers != null) row.append(el('span', r.workers + ' workers requested'));
    if (r.processes != null) {
      const cpu = cpuLabel(r.id, r.cpu_usec);
      row.append(el('span', r.processes + ' live processes · ' + cpu + ' · ' + gib(r.memory) + ' / ' + (r.ceiling === 'max' ? 'unlimited' : gib(r.ceiling))));
    }
    if (r.state === 'queued') {
      const pos = queue.indexOf(r);
      if (pos > 0) row.append(button('Move up', () => control('move', r.id, {before:queue[pos - 1].id})));
      if (pos >= 0 && pos < queue.length - 1) row.append(button('Move down', () => control('move', r.id, {before:queue[pos + 2]?.id})));
      row.append(button('Cancel', () => control('cancel', r.id)));
    }
    list.append(row);
  }
  historyList();
}
async function control(op, id, extra = {}) {
  const operation = JSON.stringify([op, id, extra]);
  if (!pendingActions.has(operation)) pendingActions.set(operation, key());
  const r = await post(op, {id, key:pendingActions.get(operation), ...extra});
  pendingActions.delete(operation);
  if (r.id !== id) await selectJob(r.id);
  await refresh();
}
function addDetails(parent, title, value) {
  const d = el('details');
  d.append(el('summary', title), el('pre', typeof value === 'string' ? value : JSON.stringify(value, null, 2)));
  parent.append(d);
}
function trend(series) {
  const canvas = el('canvas');
  canvas.className = 'trend';
  canvas.width = 560; canvas.height = 88;
  const values = series.map(r => r.best), low = Math.min(...values), high = Math.max(...values);
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', 'Best scene ticks from ' + values[0] + ' to ' + values.at(-1) + ' across ' + series.length + ' rounds');
  const ctx = canvas.getContext('2d'), style = getComputedStyle(document.body);
  const x = i => 12 + 475 * i / (series.length - 1);
  const y = v => 10 + (high - v) * 52 / Math.max(1, high - low);
  ctx.strokeStyle = style.getPropertyValue('--border');
  ctx.beginPath(); ctx.moveTo(10, 68); ctx.lineTo(500, 68); ctx.stroke();
  ctx.strokeStyle = style.getPropertyValue('--accent'); ctx.lineWidth = 2;
  ctx.beginPath(); series.forEach((r, i) => i ? ctx.lineTo(x(i), y(r.best)) : ctx.moveTo(x(i), y(r.best))); ctx.stroke();
  ctx.fillStyle = style.getPropertyValue('--fg'); ctx.font = '12px system-ui';
  ctx.fillText(values.at(-1) + ' ticks', 494, y(values.at(-1)) + 4);
  ctx.fillText('Round ' + series[0].round, 10, 83); ctx.fillText('Round ' + series.at(-1).round, 446, 83);
  return canvas;
}
function progress(node, r) {
  const p = r.progress || {};
  if (r.tool === 'frame_course' && r.progress) {
    node.append(el('p', (p.round || 'Accounted rounds: ' + p.rounds.length) + ' · Best: ' + (p.ticks == null ? 'no complete route' : p.ticks + ' scene ticks')));
    for (const w of p.workers) {
      const stage = w.progress.last_stage, tick = w.progress.tick;
      const age = w.progress.updated ? ' · updated ' + Math.max(0, Math.round(Date.now() / 1000 - w.progress.updated)) + 's ago' : '';
      const order = w.progress.start?.order;
      node.append(el('div', 'Stream ' + w.name + (order ? ' · ' + order.join(' → ') : '') + ' · ' + w.searched.length + ' orders finished · ' + (w.log || 'awaiting worker log') +
        (stage ? ' · stage ' + stage.stage + ' at tick ' + stage.tick : '') + (tick ? ' · frontier ' + (tick.frontier ?? '—') : '') + age));
    }
    for (const pass of p.refining) {
      node.append(el('div', 'Refining ' + pass.log + ' · tick ' + pass.tick +
        (pass.seed_ticks ? ' · seed length ' + pass.seed_ticks : '') + (pass.stage != null ? ' · stage ' + pass.stage : '')));
    }
    if (p.workers.some(w => w.searched.length)) addDetails(node, 'Orders searched', p.workers.map(w => ({stream:w.name, orders:w.searched})));
    if (p.rounds.length) {
      let best = Infinity;
      const series = [];
      const rounds = p.rounds.map(row => {
        const kept = row.refined.map(f => f.steps.at(-1)).filter(Number.isFinite);
        best = Math.min(best, row.best ?? Infinity, ...kept);
        if (Number.isFinite(best)) series.push({round:row.round, best});
        return 'Round ' + row.round + ' · ' + Math.round(row.seconds / 60) + ' min · best ' + (Number.isFinite(best) ? best : '—') +
          ' scene ticks · ' + (row.refined.map(f => f.steps.join(' → ')).join(', ') || 'no refinement');
      });
      if (series.length > 1) node.append(trend(series));
      addDetails(node, 'Round history', rounds.join('\n'));
    }
    if (p.polished?.length) addDetails(node, 'Stretch polish', p.polished);
  } else if (r.progress) {
    const latest = p.latest || {};
    const update = latest.last_stage || latest.tick || latest.progress || latest.end;
    if (update) node.append(el('p', Object.entries(update).filter(([k, v]) => typeof v === 'number').slice(0, 9).map(([k, v]) => k.replaceAll('_', ' ') + ' ' + v).join(' · ')));
    if (p.report && Object.keys(p.report).length) addDetails(node, 'Search report', p.report);
  }
}
async function inspect(id) {
  if (!id) return;
  const r = await api('detail', {id});
  if (new URLSearchParams(location.hash.slice(1)).get('job') !== id) return;
  const prior = current, node = $('job');
  const expanded = new Set(prior === id ? [...node.querySelectorAll('details[open] summary')].map(n => n.textContent) : []);
  node.replaceChildren(el('h3', r.state === 'historical' ? r.id.slice(5) : jobTitle(r)), el('p', r.state + (r.error ? ' · ' + r.error : '')));
  if (r.created) {
    const times = ['created', 'started', 'ended'].filter(k => r[k]).map(k => k + ' ' + new Date(r[k] * 1000).toLocaleString());
    node.append(el('small', times.join(' · ')));
  }
  current = id;
  if (r.state === 'historical') node.append(el('p', 'Saved rounds. Launch settings and exit status are unknown.'));
  if (r.dependency) node.append(button('Calibration details', () => selectJob(r.dependency)));
  if (r.phase && active(r.state)) node.append(el('p', r.phase));
  progress(node, r);
  const streams = r.streams || r.allocation?.streams || [];
  if (streams.length) {
    const stages = {frame_orders:'searching target orders', frame_beam:'beam pass', trim:'trimming', pare:'paring inputs', polish:'polishing stretches'};
    const phases = [...new Set(streams.map(s => stages[s.tool]).filter(Boolean))];
    if (phases.length) node.append(el('p', 'Current work · ' + phases.join(', ')));
    node.append(el('h3', 'Search allocation'));
    for (const stream of streams) {
      node.append(el('div', stream.tool + ' · PID ' + stream.pid + ' · ' + stream.processes + ' processes' +
        (stream.arena ? ' · arena workers ' + stream.arena_workers + '/' + stream.arena : '') +
        (stream.route_servers ? ' · ' + stream.route_servers + ' live route servers' : '') + (stream.workers ? ' · ' + stream.workers + ' workers requested' : '')));
    }
  }
  const actions = el('div', undefined, 'actions');
  if (['running', 'starting'].includes(r.state)) actions.append(button('Stop', () => control('stop', id)));
  if (r.finish_orders) actions.append(button('Finish current orders', () => control('finish-orders', id, {round:r.progress.round})));
  if (r.kind !== 'direct' && !active(r.state) && r.state !== 'historical') {
    if (r.resumable && (r.kind === 'search' || r.state !== 'completed')) actions.append(button('Resume', () => control('resume', id)));
    if (r.kind === 'search') actions.append(button('Rerun with fresh output', () => control('rerun', id)));
  }
  node.append(actions);
  if (r.result?.status) {
    node.append(el('b', 'Dolphin comparison · ' + r.result.status));
    if (r.result.matched_prefix != null) node.append(el('p', 'Matched prefix: ' + r.result.matched_prefix));
    addDetails(node, 'Comparison details', r.result);
  }
  if (r.artifacts?.length) {
    const list = el('div', undefined, 'artifacts');
    for (const a of r.artifacts) list.append(button(a.name + ' · ' + a.ticks + ' ticks · ' + a.kind, () => chooseRoute(a.path, a.sha, id)));
    node.append(el('h3', 'Saved routes'), list);
  }
  if (r.tool === 'shot_survey' && r.survey_vocabulary && r.state === 'completed') {
    node.append(el('h3', 'Survey vocabulary'), el('code', r.spec.vocabulary));
    node.append(button('Use survey in a course loop', async() => {
      $('tool').value = 'frame_course'; tool();
      $('fighter').value = r.fighter; $('course').value = r.course; $('ibg').checked = r.ibg; $('rng-codes').checked = !!r.rng_codes;
      await pairing(r.origin);
      $('mode').value = 'copy'; $('source-field').hidden = false; $('vocab-source').value = r.spec.vocabulary;
      $('launch').scrollIntoView();
    }));
  }
  if (r.spec?.command) addDetails(node, 'Launch and provenance', r.spec);
  if (r.allocation?.args) addDetails(node, 'Direct CLI command', r.allocation.args.map(shell).join(' '));
  if (r.log) addDetails(node, 'Recent worker output', r.log);
  for (const d of node.querySelectorAll('details')) d.open = expanded.has(d.firstChild.textContent);
}
async function refresh() {
  overview(await api('list'));
  const id = new URLSearchParams(location.hash.slice(1)).get('job');
  if (id) await inspect(id);
}
async function chooseRoute(path, sha, job) {
  selected = await post('select', {path, sha, job, inspect:true});
  selected.job = job;
  selected.source = path;
  verifyKey = key();
  $('selected').textContent = selected.fighter + ' · ' + selected.course + ' · ' + selected.ticks + ' scene ticks · native ' + selected.prediction.stop_reason + ' · ' + selected.evidence.status + ' · ' + selected.route_sha256.slice(0, 12);
  $('play').href = '/#path=' + encodeURIComponent(selected.route_path) + '&search=1&job=' + encodeURIComponent(job);
  $('run-name').value = ''; $('notes').value = ''; $('tags').value = '';
  $('reg-preview').textContent = ''; $('route-error').textContent = ''; $('register').hidden = true;
  $('result').showModal();
}
async function resultAction(op) {
  const p = {path:selected.route_path, source:selected.source, job:selected.job, name:$('run-name').value.trim(), tags:$('tags').value.split(',').map(s => s.trim()).filter(Boolean), notes:$('notes').value, key:verifyKey};
  if (op === 'verify') {
    const job = await post(op, p);
    $('result').close(); await selectJob(job.id); return;
  }
  if (op === 'registration') {
    const preview = await post(op, p);
    registration = p;
    $('reg-preview').textContent = preview.name + ' · ' + preview.evidence.status + '\n' + JSON.stringify(preview.claimed, null, 2) + '\nReplay build: ' + preview.build;
    $('register').hidden = false;
  } else {
    const saved = await post('register', registration);
    $('reg-preview').textContent = 'Registered ' + saved.registered;
    $('register').hidden = true;
  }
}
async function init() {
  config = await api('options');
  $('tool').replaceChildren(...Object.entries(config.tools).map(([k, v]) => option(k, v.title)));
  for (const k of ['fighter', 'course']) $(k).replaceChildren(...config[k + 's'].map(v => option(v)));
  $('fighter').value = 'ganondorf'; $('course').value = 'fox-targets';
  $('build').textContent = 'Search build: ' + config.build + ' · job memory ceiling: ' + config.memory;
  tool();
  $('form').addEventListener('input', invalidate);
  $('fighter').onchange = () => {
    $('vocab-source').value = '';
    $('rng-codes').checked = config.steered.includes($('fighter').value);
    pairing().catch(notice);
  };
  for (const k of ['course', 'ibg', 'rng-codes']) $(k).onchange = () => pairing().catch(notice);
  $('origin').onchange = () => changeOrigin().catch(notice);
  $('tool').onchange = tool;
  $('mode').onchange = () => { $('source-field').hidden = $('mode').value === 'fresh'; };
  $('flag-filter').oninput = flags;
  $('filter').oninput = historyList;
  $('form').onsubmit = async e => {
    e.preventDefault();
    const id = launchKey;
    try {
      const spec = await post('preview', {key:id, request:form()});
      if (id !== launchKey) return;
      previewed = spec.repeat;
      $('command').textContent = spec.command.map(shell).join(' ');
      $('managed-command').textContent = spec.managed_command.map(shell).join(' ');
      $('submit-job').textContent = spec.calibration ? 'Calibrate and submit' : 'Submit search';
      $('preview-result').hidden = false; $('error').textContent = '';
    } catch (error) {notice(error);}
  };
  $('submit-job').onclick = async() => {
    $('submit-job').disabled = true;
    try {
      const job = await post('submit', {key:launchKey, request:previewed});
      invalidate(); await selectJob(job.id); await refresh();
    } catch (error) {notice(error);} finally { $('submit-job').disabled = false; }
  };
  $('reuse').onclick = async() => {
    $('result').close(); $('tool').value = selected.prediction.stop_reason === 'completed' ? 'frame_beam' : 'search'; tool();
    $('fighter').value = selected.fighter; $('course').value = selected.course; $('ibg').checked = selected.ibg; $('rng-codes').checked = !!selected.rng_codes;
    try {await pairing(selected.origin); $('route').value = selected.route_path; $('launch').scrollIntoView();} catch (e) {notice(e);}
  };
  for (const [id, op] of [['verify', 'verify'], ['prepare-reg', 'registration'], ['register', 'register']]) {
    $(id).onclick = async() => { $(id).disabled = true; try {await resultAction(op);} catch (e) {notice(e);} finally {$(id).disabled = false;} };
  }
  $('result').oninput = () => { $('register').hidden = true; };
  $('close-result').onclick = () => $('result').close();
  window.onhashchange = () => inspect(new URLSearchParams(location.hash.slice(1)).get('job')).catch(notice);
  await pairing(undefined, false);
  $('preview').disabled = false;
  historyRows = await api('history');
  async function poll() {
    try {await refresh();} catch (e) {notice(e);} finally {setTimeout(poll, 3000);}
  }
  await poll();
}
init().catch(notice);
