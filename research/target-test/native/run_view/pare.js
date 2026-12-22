'use strict';

(() => {
  const $ = (id) => document.getElementById(id);
  const ACTIVE = new Set(['queued', 'preparing', 'extracting', 'verifying']);
  const endpoint = '/api/lua-pare';
  let options = null;
  let current = null;
  let timer;
  let submitting = false;

  function select(id, choices, placeholder) {
    const field = $(id);
    const previous = field.value;
    field.replaceChildren(new Option(placeholder, ''), ...choices.map(([key, label]) => new Option(label, key)));
    if (choices.some(([key]) => key === previous)) field.value = previous;
    else if (choices.length === 1) field.value = choices[0][0];
  }

  function updateModes() {
    const rows = options?.pairings.filter(row => row.fighter === $('fighter').value && row.course === $('course').value) || [];
    select('mode', rows.map(row => [`${+row.ibg}${+row.rng_codes}`, [row.ibg ? 'IBG' : 'Standard', row.rng_codes ? 'steered RNG' : ''].filter(Boolean).join(', ')]), 'Choose mode');
    updateSubmit();
  }

  function updateCourses() {
    const courses = new Set(options?.pairings.filter(row => row.fighter === $('fighter').value).map(row => row.course));
    select('course', [...courses].map(course => [course, course]), 'Choose course');
    updateModes();
  }

  function updateInput() {
    const paste = $('paste-source').checked;
    $('upload-field').hidden = $('file').disabled = paste;
    $('paste-field').hidden = $('lua-text').disabled = !paste;
    updateSubmit();
  }

  function updateSubmit() {
    const hasLua = $('paste-source').checked ? $('lua-text').value.trim() : $('file').files.length;
    const ready = options && hasLua && $('fighter').value && $('course').value && $('mode').value;
    $('submit').disabled = !ready || submitting;
    $('retry').disabled = !ready || submitting;
  }

  async function api(url, request) {
    const response = await fetch(url, request);
    const value = await response.json();
    if (!response.ok) throw new Error(value.error || response.statusText);
    return value;
  }

  function render(job) {
    const ready = job.state === 'ready' && job.outcome_verified;
    $('job-status').textContent = job.message;
    $('job-status').className = job.state === 'blocked' || job.state === 'interrupted' ? 'error' : 'note';
    $('retry').hidden = job.state !== 'blocked' && job.state !== 'interrupted';
    $('stats').hidden = $('output').hidden = !ready;
    $('download-runner').hidden = $('pre-note').hidden = !(ready && job.pre_frames);
    if (!ready) return;
    const { timer_seconds, timer_subframes } = job.endpoint;
    $('time').textContent = timer_seconds + '.' + String(Math.floor(99 * timer_subframes / 59)).padStart(2, '0');
    $('changed').textContent = `${job.stats.changed_frames} frames`;
    $('active-frames').textContent = job.stats.active_frames.join(' → ');
    $('commands').textContent = `${job.stats.commands_before} → ${job.stats.commands_after}`;
    $('trailing').textContent = job.stats.trailing_frames;
    $('download-lua').href = endpoint + '/download?id=' + encodeURIComponent(job.id);
    $('download-runner').href = endpoint + '/input-runner?id=' + encodeURIComponent(job.id);
  }

  async function poll(id) {
    try {
      const job = await api(endpoint + '?id=' + encodeURIComponent(id));
      if (id !== current) return;
      render(job);
      if (ACTIVE.has(job.state)) timer = setTimeout(() => poll(id), 2000);
    } catch (error) {
      if (id !== current) return;
      $('job-status').textContent = error.message;
      $('job-status').className = 'error';
    }
  }

  async function submit(retry = false) {
    if ($('submit').disabled) return;
    const body = $('paste-source').checked ? new Blob([$('lua-text').value]) : $('file').files[0];
    if (body.size > options.max_upload_bytes) {
      $('form-status').textContent = 'Lua input must be 2 MB or smaller.';
      return;
    }
    submitting = true;
    updateSubmit();
    $('form-status').textContent = 'Submitting Lua…';
    try {
      const query = new URLSearchParams({ fighter: $('fighter').value, course: $('course').value,
        ibg: $('mode').value[0], rng_codes: $('mode').value[1], retry: retry ? '1' : '0' });
      const job = await api(endpoint + '?' + query, { method: 'POST',
        headers: { 'Content-Type': 'application/octet-stream' }, body });
      clearTimeout(timer);
      current = job.id;
      history.replaceState(null, '', '#id=' + encodeURIComponent(current));
      render(job);
      if (ACTIVE.has(job.state)) timer = setTimeout(() => poll(job.id), 2000);
      $('form-status').textContent = '';
    } catch (error) {
      $('form-status').textContent = error.message;
    } finally {
      submitting = false;
      updateSubmit();
    }
  }

  $('form').addEventListener('submit', event => { event.preventDefault(); submit(); });
  $('retry').addEventListener('click', () => submit(true));
  for (const source of document.querySelectorAll('input[name="lua-source"]')) source.addEventListener('change', updateInput);
  $('file').addEventListener('change', updateSubmit);
  $('lua-text').addEventListener('input', updateSubmit);
  $('fighter').addEventListener('change', updateCourses);
  $('course').addEventListener('change', updateModes);
  $('mode').addEventListener('change', updateSubmit);
  $('view-lua').addEventListener('click', () => LuaPreview.show($('download-lua').href));
  const themes = ['auto', 'light', 'dark'];
  function setTheme(theme) {
    document.documentElement.dataset.theme = theme;
    $('theme').textContent = theme;
    try { localStorage.setItem('run-view:theme', theme); } catch (error) { /* private window */ }
  }
  try { setTheme(localStorage.getItem('run-view:theme') || 'auto'); } catch (error) { setTheme('auto'); }
  $('theme').addEventListener('click', () => setTheme(themes[(themes.indexOf($('theme').textContent) + 1) % themes.length]));
  updateInput();

  api(endpoint + '/options').then(value => {
    options = value;
    const fighters = new Set(options.pairings.map(row => row.fighter));
    select('fighter', [...fighters].map(fighter => [fighter, fighter]), 'Choose fighter');
    updateCourses();
    if (!fighters.size) $('form-status').textContent = 'No qualified pairings are available on this host.';
  }).catch(error => { $('form-status').textContent = error.message; });
  current = new URLSearchParams(location.hash.slice(1)).get('id');
  if (current) poll(current);
})();
