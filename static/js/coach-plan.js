(() => {
  const form = document.getElementById('coach-plan-form');
  if (!form) return;
  const status = document.getElementById('coach-plan-status');
  const preview = document.getElementById('coach-plan-preview');
  const list = document.getElementById('coach-plan-sessions');
  const save = document.getElementById('coach-plan-save');
  const view = document.getElementById('coach-plan-view');
  let draft = null;
  let busy = false;
  async function post(url, data) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), Number(form.dataset.timeout) || 95000);
    try {
      const response = await fetch(url, {method: 'POST', body: data, signal: controller.signal});
      if (response.redirected || !response.headers.get('content-type')?.includes('application/json')) {
        throw new Error('Please refresh the page and sign in again if needed.');
      }
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || 'Something went wrong. Please try again.');
      return result;
    } finally { clearTimeout(timer); }
  }
  function lock(value) {
    busy = value;
    [...form.elements].forEach(element => { element.disabled = value; });
    save.disabled = value;
  }
  function errorText(error) {
    return error.name === 'AbortError' ? 'The request timed out. Please retry; saving the same preview will not duplicate sessions.' : error.message;
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (busy) return;
    const data = new FormData(form);
    lock(true); draft = null; preview.hidden = true; view.hidden = true;
    status.textContent = 'Bloomie is building your daily plan…';
    try {
      const result = await post(form.action, data);
      draft = result.draft_id;
      list.replaceChildren();
      result.sessions.forEach(item => {
        const row = document.createElement('li');
        const content = document.createElement('div');
        const title = document.createElement('strong');
        const detail = document.createElement('span');
        title.textContent = `${item.session_date} · ${item.subject}`;
        detail.textContent = `${item.topic} · ${item.duration_minutes} minutes`;
        content.append(title, detail); row.append(content); list.append(row);
      });
      preview.hidden = false; save.hidden = false;
      status.textContent = (result.basic ? 'AI unavailable. This is a basic template you can save or regenerate. ' : '') + `${result.sessions.length} sessions ready to review. Nothing has been added yet.`;
    } catch (error) { status.textContent = errorText(error); }
    finally { lock(false); }
  });
  save.addEventListener('click', async () => {
    if (busy || !draft) return;
    const data = new FormData();
    data.set('csrf_token', form.elements.csrf_token.value);
    data.set('draft_id', draft);
    lock(true); status.textContent = 'Adding your sessions…';
    try {
      const result = await post(save.dataset.url, data);
      status.textContent = 'Saved! Your sessions are ready. Refresh to update the calendar, or view them below.';
      window.location.assign(result.url);
      view.href = result.url; view.hidden = false; save.hidden = true; draft = null;
    } catch (error) { status.textContent = errorText(error); }
    finally { lock(false); }
  });
})();
