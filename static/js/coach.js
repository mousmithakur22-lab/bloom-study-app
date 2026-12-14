(() => {
  const panel = document.getElementById('bloomie-panel');
  if (!panel) return;
  const launcher = document.getElementById('bloomie-launcher');
  const form = document.getElementById('bloomie-form');
  const input = document.getElementById('bloomie-input');
  const log = document.getElementById('bloomie-messages');
  const status = document.getElementById('bloomie-status');
  const reset = document.getElementById('bloomie-reset');
  const send = document.getElementById('bloomie-send');
  const greeting = log.firstElementChild.cloneNode(true);
  let history = [];
  let busy = false;
  function close() { panel.hidden = true; launcher.setAttribute('aria-expanded', 'false'); launcher.focus(); }
  launcher.addEventListener('click', () => { window.BloomWorkspace?.refresh(); panel.hidden = false; launcher.setAttribute('aria-expanded', 'true'); input.focus(); });
  document.getElementById('bloomie-close').addEventListener('click', close);
  document.getElementById('bloomie-build-link').addEventListener('click', () => {
    close();
    document.getElementById('coach-goal')?.focus();
  });
  panel.addEventListener('keydown', event => { if (event.key === 'Escape') close(); });
  document.querySelectorAll('[data-prompt]').forEach(button => button.addEventListener('click', () => { input.value = button.dataset.prompt; input.focus(); }));
  function append(role, text) {
    const bubble = document.createElement('p');
    bubble.className = `bloomie-message ${role}`;
    bubble.textContent = text;
    log.appendChild(bubble);
    log.scrollTop = log.scrollHeight;
    return bubble;
  }
  reset.addEventListener('click', () => { history = []; log.replaceChildren(greeting.cloneNode(true)); status.textContent = ''; input.value = ''; input.focus(); });
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const message = input.value.trim();
    if (busy || !message) return;
    busy = true; send.disabled = true; reset.disabled = true; input.disabled = true;
    document.querySelectorAll('[data-prompt]').forEach(button => { button.disabled = true; });
    status.textContent = 'Bloomie is thinking…';
    const bubble = append('user', message);
    const data = new FormData();
    data.set('csrf_token', form.elements.csrf_token.value);
    data.set('message', message);
    data.set('level', form.elements.level.value);
    // Keep recent complete turns within the server's bounded context window.
    const context = history.slice(-6);
    while (JSON.stringify(context).length > 22000) context.splice(0, 2);
    data.set('history', JSON.stringify(context));
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), Number(form.dataset.timeout) || 95000);
    try {
      const response = await fetch(form.action, { method: 'POST', body: data, signal: controller.signal });
      if (response.redirected) throw new Error('Please sign in again and reopen the planner.');
      if (!response.headers.get('content-type')?.includes('application/json')) throw new Error('Please refresh the page and try again.');
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Please try again shortly.');
      append('assistant', result.reply);
      window.BloomWorkspace?.offer(log, message, result.reply);
      log.scrollTop = log.scrollHeight;
      history.push({ role: 'user', content: message }, { role: 'assistant', content: result.reply.slice(0, 6000) });
      history = history.slice(-6);
      input.value = ''; status.textContent = '';
    } catch (error) {
      bubble.remove();
      status.textContent = error.name === 'AbortError' ? 'That took a little too long. Please try again.' : error.message;
    } finally {
      clearTimeout(timeout); busy = false; send.disabled = false; reset.disabled = false; input.disabled = false;
      document.querySelectorAll('[data-prompt]').forEach(button => { button.disabled = false; });
      if (!panel.hidden) input.focus();
    }
  });
})();
