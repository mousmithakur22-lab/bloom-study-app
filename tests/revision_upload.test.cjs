// Browser-independent checks of upload state and camera cleanup.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

function setup(getUserMedia, extra = {}) {
  const nodes = new Map();
  function node(id) {
    if (!nodes.has(id)) nodes.set(id, {
      dataset: {}, children: [], append(...items) {this.children.push(...items);}, replaceChildren() {this.children = [];}, value: '', files: [], hidden: false, handlers: {}, textContent: '',
      addEventListener(event, fn) { this.handlers[event] = fn; },
      querySelectorAll() { return []; },
      setAttribute() {}, removeAttribute() {}, appendChild() {},
      classList: {add() {}, remove() {}},
      async play() {},
    });
    return nodes.get(id);
  }
  let count = 0;
  const document = {body:{dataset:{userId:'7'}},createElement: () => node(++count), getElementById: node, querySelector: node, addEventListener() {}};
  const window = {addEventListener() {}};
  vm.runInNewContext(fs.readFileSync('static/js/revision.js', 'utf8'), {
    ...extra, document, window, navigator: {userAgent: 'Desktop', mediaDevices: {getUserMedia}},
    URL: {createObjectURL: () => 'blob:test', revokeObjectURL() {}},
  });
  return node;
}

test('file selection, invalid replacement, image preview and removal', () => {
  const node = setup();
  const input = node('revision-file');
  input.files = [{name: 'lesson.jpg', size: 2048}];
  input.handlers.change();
  assert.equal(node('revision-filename').textContent, 'lesson.jpg');
  assert.equal(node('revision-preview').hidden, false);
  input.files = [{name: 'unsafe.exe', size: 100}];
  input.handlers.change();
  assert.equal(node('revision-filename').textContent, 'lesson.jpg');
  assert.match(node('revision-upload-status').textContent, /unchanged/);
  node('revision-remove').handlers.click();
  assert.equal(node('revision-selection').hidden, true);
});

test('camera stops when canceled, including a late permission response', async () => {
  let resolve;
  let stopped = 0;
  const node = setup(() => new Promise(r => { resolve = r; }));
  const opening = node('revision-camera').handlers.click();
  node('revision-camera-close').handlers.click();
  resolve({getTracks: () => [{stop() { stopped++; }}]});
  await opening;
  assert.equal(stopped, 1);
  assert.equal(node('revision-camera-panel').hidden, true);
  assert.equal(node('revision-snap').disabled, true);
});

test('camera denial shows upload fallback', async () => {
  const node = setup(async () => { throw new Error('denied'); });
  await node('revision-camera').handlers.click();
  assert.match(node('revision-upload-status').textContent, /Choose file/);
  assert.equal(node('revision-camera-panel').hidden, true);
});

test('PDF preview and practice stay visible when the AI service fails', async () => {
  const node = setup(null, {
    FormData: class extends Map { constructor() { super(); } }, AbortController, setTimeout, setInterval, clearTimeout, clearInterval,
    fetch: async url => ({ok: url === 'preview', json: async () => url === 'preview'
      ? {excerpt: 'Evaporation turns liquid water into water vapor.'}
      : {error: 'Gemini is temporarily unavailable.'}})
  });
  node('revision-form').dataset.preview = 'preview';
  node('revision-source').value = 'file';
  node('revision-file').files = [{name: 'water.pdf', size: 2000}];
  node('revision-file').handlers.change();
  await node('revision-form').handlers.submit({preventDefault() {}});
  assert.equal(node('revision-recall').hidden, false);
  assert.equal(node('revision-cards').children.length, 1);
  assert.equal(node('revision-cards').children[0].children[1].textContent, 'Evaporation');
  assert.match(node('revision-feedback').textContent, /unavailable/);
  assert.equal(node('revision-submit').disabled, false);
});


test('Practice follows the latest revision even without clicking Start quiz', async () => {
  const store = new Map();
  let title = 'Plants';
  const node = setup(null, {
    FormData: class extends Map { constructor() { super(); } }, AbortController,
    setTimeout, setInterval, clearTimeout, clearInterval,
    sessionStorage: {setItem: (k,v) => store.set(k,v), removeItem: k => store.delete(k)},
    fetch: async () => ({ok:true, json:async () => ({pack:{title, local:true,
      summary:title,key_points:[title],flowchart:[title],diagram:{center:title, branches:[title]},
      questions:['easy','medium','hard'].map(difficulty => ({difficulty,question:title,answer:title}))}})})
  });
  node('revision-source').value='notes';
  node('revision-start-practice').nextElementSibling={};
  node('revision-result').scrollIntoView=()=>{};
  for (title of ['Plants','Algebra']) {
    await node('revision-form').handlers.submit({preventDefault(){},submitter:{id:'revision-local'}});
    const saved=JSON.parse(store.get('bloom-practice:7'));
    assert.equal(saved.pack.title,title);
    assert.ok(saved.pack.questions.every(q=>q.question===title));
  }
});
