'use strict';

const LuaPreview = (() => {
  const $ = (id) => document.getElementById(id);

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
    const selection = document.createElement('textarea');
    selection.className = 'clipboard-selection';
    selection.readOnly = true;
    selection.tabIndex = -1;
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

  return { show: showLuaPreview };
})();
