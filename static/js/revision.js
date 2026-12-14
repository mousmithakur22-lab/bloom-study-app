(() => {
  const form = document.getElementById('revision-form');
  if (!form) return;
  const source = document.getElementById('revision-source');
  const status = document.getElementById('revision-status');
  const result = document.getElementById('revision-result');
  const button = document.getElementById('revision-submit');
  const output = document.querySelector('.revision-output');
  const feedback = document.getElementById('revision-feedback');
  const excerpt = document.getElementById('revision-excerpt');
  const sourceText = document.getElementById('revision-source-text');
  const empty = document.getElementById('revision-empty');
  const recall = document.getElementById('revision-recall');
  const cards = document.getElementById('revision-cards');
  function practiceFromText(text) {
    const used = new Set();
    cards.replaceChildren();
    for (const line of text.split(/(?<=[.!?\u0964])\s+|\n+/u)) {
      if (line.length < 25 || line.length > 360) continue;
      const words = [...line.matchAll(/[\p{L}\p{M}]{4,}/gu)];
      if (words.length < 2) continue;
      const word = words.sort((a, b) => b[0].length - a[0].length)
        .find(match => !used.has(match[0].toLowerCase()));
      if (!word) continue;
      used.add(word[0].toLowerCase());
      const card = document.createElement('details');
      const question = document.createElement('summary');
      const answer = document.createElement('strong');
      question.textContent = line.split(word[0]).join('_____');
      answer.textContent = word[0];
      card.append(question, answer);
      cards.append(card);
      if (used.size >= 6) break;
    }
    recall.hidden = !used.size;
  }
  let requestId = 0;
  function report(message, failed = false) {
    for (const node of [status, feedback]) {
      node.textContent = message;
      node.setAttribute('data-error', String(failed));
    }
    feedback.hidden = !message;
    empty.hidden = Boolean(message);
  }
  async function showSource(data, id) {
    if (source.value === 'link') return;
    let readable = true;
    let text = data.get('notes')?.slice(0, 1800);
    if (source.value === 'file') {
      if (!/\.(pdf|txt|md)$/i.test(selectedFile.name)) return;
      try {
        const response = await fetch(form.dataset.preview, {method: 'POST', body: data});
        const body = await response.json();
        readable = Boolean(body.excerpt);
        text = body.excerpt || body.error;
      } catch { return; }
    }
    if (id === requestId && text && !pack) {
      sourceText.textContent = text;
      excerpt.hidden = false;
      if (readable) practiceFromText(text);
    }
  }
  let pack = null;
  let packLanguage = 'English';
  function practiceKey() {
    return 'bloom-practice:' + document.body.dataset.userId;
  }
  function savePractice() {
    (window.BLOOMDevice ? localStorage : sessionStorage).setItem(practiceKey(), JSON.stringify({pack, language: packLanguage}));
  }
  document.getElementById('revision-start-practice').addEventListener('click', () => {
    if (!pack) return;
    try {
      savePractice();
      window.location.assign(document.getElementById('revision-start-practice').dataset.url);
    } catch (_) {
      status.textContent = 'Your browser could not transfer this lesson. Allow browser storage and try Start practice again.';
    }
  });
  const fileInput = document.getElementById('revision-file');
  const captureInput = document.getElementById('revision-capture');
  const uploadStatus = document.getElementById('revision-upload-status');
  const cameraPanel = document.getElementById('revision-camera-panel');
  const video = document.getElementById('revision-video');
  const snap = document.getElementById('revision-snap');
  let selectedFile = null;
  let previewUrl = null;
  let stream = null;
  let cameraRequest = 0;
  function closeCamera() {
    cameraRequest++;
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null;
    video.srcObject = null;
    cameraPanel.hidden = true;
    snap.disabled = true;
  }
  function selectFile(file) {
    if (!file || button.disabled) return;
    if (!/\.(pdf|png|jpe?g|webp|txt|md|docx|pptx)$/i.test(file.name) || !file.size || file.size > 8 * 1024 * 1024) {
      uploadStatus.textContent = 'Choose a nonempty PDF, PNG, JPG, WebP, DOCX, PPTX, TXT or Markdown file up to 8 MB. Your previous selection, if any, is unchanged.';
      return;
    }
    closeCamera();
    selectedFile = file;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    const preview = document.getElementById('revision-preview');
    preview.hidden = !/\.(png|jpe?g|webp)$/i.test(file.name);
    preview.removeAttribute('src');
    if (!preview.hidden) {
      previewUrl = URL.createObjectURL(file);
      preview.src = previewUrl;
    }
    document.getElementById('revision-selection').hidden = false;
    document.getElementById('revision-filename').textContent = file.name;
    document.getElementById('revision-filesize').textContent = file.size < 1024 * 1024 ? Math.ceil(file.size / 1024) + ' KB' : (file.size / (1024 * 1024)).toFixed(1) + ' MB';
    uploadStatus.textContent = 'File selected. Choose your language and click Make my revision pack.';
    requestId++;
    excerpt.hidden = true; recall.hidden = true;
    result.hidden = true;
    report(file.name + ' is ready. Click Make my revision pack to start.');
  }
  document.getElementById('revision-browse').addEventListener('click', () => fileInput.click());
  for (const input of [fileInput, captureInput]) input.addEventListener('change', () => {
    selectFile(input.files[0]);
    input.value = '';
  });
  document.getElementById('revision-remove').addEventListener('click', () => {
    selectedFile = null;
    requestId++; excerpt.hidden = true; recall.hidden = true; report(''); result.hidden = true;
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = null;
    document.getElementById('revision-preview').removeAttribute('src');
    document.getElementById('revision-selection').hidden = true;
    uploadStatus.textContent = 'File removed. Choose a file or take a new photo.';
  });
  const dropzone = document.getElementById('revision-dropzone');
  for (const name of ['dragenter', 'dragover']) dropzone.addEventListener(name, event => {
    event.preventDefault();
    dropzone.classList.add('is-dragging');
  });
  for (const name of ['dragleave', 'drop']) dropzone.addEventListener(name, event => {
    event.preventDefault();
    dropzone.classList.remove('is-dragging');
  });
  dropzone.addEventListener('drop', event => {
    if (event.dataTransfer.files.length !== 1) {
      uploadStatus.textContent = 'Please drop one study file at a time.';
      return;
    }
    selectFile(event.dataTransfer.files[0]);
  });
  document.getElementById('revision-camera').addEventListener('click', async () => {
    closeCamera();
    // Mobile browsers can open their native camera; desktops use a live webcam.
    if (/Android|iPhone|iPad|iPod/i.test(navigator.userAgent) || !navigator.mediaDevices?.getUserMedia) {
      uploadStatus.textContent = 'Use your device camera or choose a saved photo. Live camera access requires HTTPS or localhost.';
      captureInput.click();
      return;
    }
    const requestId = cameraRequest;
    cameraPanel.hidden = false;
    uploadStatus.textContent = 'Allow camera access in your browser to take a photo.';
    try {
      const cameraStream = await navigator.mediaDevices.getUserMedia({video: {facingMode: {ideal: 'environment'}, width: {ideal: 1920}, height: {ideal: 1080}}, audio: false});
      if (requestId !== cameraRequest) {
        cameraStream.getTracks().forEach(track => track.stop());
        return;
      }
      stream = cameraStream;
      video.srcObject = stream;
      await video.play();
      if (requestId !== cameraRequest) return;
      snap.disabled = false;
      uploadStatus.textContent = 'Position your study page, then capture a photo.';
    } catch (error) {
      if (requestId !== cameraRequest) return;
      closeCamera();
      uploadStatus.textContent = 'Camera unavailable or permission denied. Allow camera access in your browser, or use Choose file to upload a photo.';
    }
  });
  document.getElementById('revision-camera-close').addEventListener('click', () => {
    closeCamera();
    uploadStatus.textContent = 'Camera closed. You can still choose a saved photo.';
  });
  snap.addEventListener('click', () => {
    if (!video.videoWidth || !stream) return;
    snap.disabled = true;
    const requestId = cameraRequest;
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext('2d').drawImage(video, 0, 0);
    canvas.toBlob(blob => {
      if (requestId !== cameraRequest) return;
      if (blob) selectFile(new File([blob], 'study-photo.jpg', {type: 'image/jpeg'}));
      else {
        snap.disabled = false;
        uploadStatus.textContent = 'Could not capture the photo. Please try again.';
      }
    }, 'image/jpeg', 0.9);
  });
  window.addEventListener('pagehide', closeCamera);
  document.addEventListener('visibilitychange', () => { if (document.hidden) closeCamera(); });
  function updateSource() {
    requestId++; excerpt.hidden = true; recall.hidden = true; report(''); result.hidden = true;
    closeCamera();
    form.querySelectorAll('[data-source]').forEach(panel => {
      const active = panel.dataset.source === source.value;
      panel.hidden = !active;
      panel.querySelectorAll('input, textarea').forEach(input => {
        input.disabled = !active;
        input.required = active && input.type !== 'file';
      });
    });
  }
  source.addEventListener('change', updateSource);
  updateSource();
  if (form.dataset?.noteUrl) {
    const version = requestId;
    report('Opening your LearnSpace note...');
    fetch(form.dataset.noteUrl, {mode: 'same-origin', redirect: 'error'})
      .then(response => {
        if (!response.ok) throw new Error();
        return response.blob();
      })
      .then(blob => {
        if (requestId !== version) return;
        if (!blob.size || blob.size > 8 * 1024 * 1024) {
          report('Choose a nonempty excerpt up to 8 MB.', true);
          return;
        }
        report('');
        selectFile(new File([blob], form.dataset.noteName, {type: blob.type}));
      })
      .catch(() => { if (version === requestId) report('Could not open the note. Try choosing the file instead.', true); });
  }
  function list(id, values) {
    const target = document.getElementById(id);
    target.replaceChildren(...values.map(value => {
      const item = document.createElement('li');
      item.textContent = value;
      return item;
    }));
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (source.value === 'file' && !selectedFile) {
      report('Choose a study file or take a photo first.', true);
      return;
    }
    closeCamera();
    const local = event.submitter?.id === 'revision-local' || form.dataset.localDefault === '1';
    const localButton = document.getElementById('revision-local');
    localButton.disabled = true;
    const data = new FormData(form);
    if (local) data.set('mode', 'local');
    if (source.value === 'file') data.set('material', selectedFile, selectedFile.name);
    button.disabled = true;
    source.disabled = true;
    output.setAttribute('aria-busy', 'true');
    pack = null;
    // A failed or too-short new revision must not reopen the previous topic.
    try { (window.BLOOMDevice ? localStorage : sessionStorage).removeItem(practiceKey()); } catch (_) {}
    result.hidden = true;
    document.getElementById('revision-empty').hidden = false;
    const id = ++requestId;
    excerpt.hidden = true; recall.hidden = true;
    button.textContent = 'Creating pack...';
    const controls = [...form.querySelectorAll('button:not([type="submit"]), input, textarea, #revision-language')].filter(el => !el.disabled);
    controls.forEach(el => el.disabled = true);
    report(local ? 'Reading the source text locally...' : 'Sending your material to Bloomie...');
    if (!local) showSource(data, id);
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), Number(form.dataset.timeout) || 155000);
    const started = Date.now();
    const timer = setInterval(() => {
      const seconds = Math.floor((Date.now() - started) / 1000);
      if (local) {
        report('Reading your material locally (' + seconds + 's). Scanned pages can take longer.');
        return;
      }
      report('Waiting for Bloomie to create notes and 30 questions (' + seconds + 's).');
    }, 1000);
    try {
      const response = await fetch(form.action, {method: 'POST', body: data, signal: controller.signal});
      if (response.redirected) throw new Error('Your session expired. Log in again to create a revision pack.');
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.error || (response.status === 413 ? 'This upload is too large. Choose a file up to 8 MB.' : 'Could not create your pack. Refresh the page and try again.'));
      if (!body.pack) throw new Error('Bloomie returned an empty pack. Please try again.');
      pack = body.pack;
      packLanguage = data.get('language');
      document.getElementById('revision-title').textContent = pack.title;
      document.getElementById('revision-summary').textContent = pack.summary;
      list('revision-points', pack.key_points);
      list('revision-flow', pack.flowchart);
      document.getElementById('revision-center').textContent = pack.diagram.center;
      list('revision-branches', pack.diagram.branches);
      document.getElementById('revision-questions').replaceChildren(...pack.questions.map(item => {
        const details = document.createElement('details');
        const question = document.createElement('summary');
        question.textContent = item.question;
        const answer = document.createElement('p');
        answer.textContent = item.answer;
        details.append(question, answer);
        return details;
      }));
      const quizReady = pack.questions.length >= 3;
      let linked = false;
      if (quizReady) {
        try { savePractice(); linked = true; } catch (_) {}
      }
      document.getElementById('revision-start-practice').hidden = !quizReady;
      document.getElementById('revision-start-practice').nextElementSibling.hidden = !quizReady;
      document.getElementById('revision-answer-review').hidden = !pack.questions.length;
      result.hidden = false;
      document.getElementById('revision-empty').hidden = true;
      excerpt.hidden = true; recall.hidden = true;
      report(pack.local ? (body.fallback ? 'Gemini unavailable. ' : '') +
        'Local revision ready. Selected passages from your source and ' + pack.questions.length +
        ' fill-in-the-blank questions. No AI translation.' : 'Your revision pack is ready. Start with the summary, then test yourself!');
      if (!quizReady) report('Notes ready. Add more material to build a quiz for this topic.');
      else if (!linked) report('Notes ready. Allow browser storage and select Start quiz to open Practice.', true);
      else report(status.textContent + ' Practice now uses this topic.');
      result.scrollIntoView({block: 'start', behavior: 'smooth'});
    } catch (error) {
      report(error.name === 'AbortError' ? 'The request timed out. Try again or choose a shorter section.' : error.message || 'Connection lost. Please try again.', true);
      button.textContent = 'Retry revision pack';
    } finally {
      clearInterval(timer);
      clearTimeout(timeout);
      controls.forEach(el => el.disabled = false);
      if (pack) button.textContent = 'Make my revision pack';
      localButton.disabled = false;
      button.disabled = false;
      source.disabled = false;
      output.setAttribute('aria-busy', 'false');
    }
  });
  document.getElementById('revision-download').addEventListener('click', () => {
    if (!pack) return;
    const text = [pack.title, '\nSUMMARY', pack.summary, '\nKEY POINTS', ...pack.key_points.map(x => '• ' + x),
      '\nFLOWCHART', pack.flowchart.join('\n↓\n'), '\nCONCEPT MAP', pack.diagram.center,
      ...pack.diagram.branches.map(x => '  → ' + x), '\nPRACTICE',
      ...pack.questions.map(x => x.question + '\nAnswer: ' + x.answer)].join('\n');
    if (window.BLOOMDevice) return window.BLOOMDevice.saveRevision(text);
    const url = URL.createObjectURL(new Blob([text], {type: 'text/plain;charset=utf-8'}));
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = 'bloomie-revision.txt';
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
})();
