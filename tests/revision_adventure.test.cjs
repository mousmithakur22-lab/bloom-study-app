const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

function setup(saved, blocked = false) {
  const nodes = new Map();
  function node(id) {
    if (!nodes.has(id)) nodes.set(id, {
      dataset: {}, handlers: {}, children: [], textContent: '', hidden: false,
      options: (id === 'reward-theme' ? ['lavender', 'ocean', 'sunset'] : ['classic', 'space', 'cat']).map(value => ({value})),
      classList: {add() {}, remove() {}},
      addEventListener(name, fn) { this.handlers[name] = fn; },
      setAttribute() {}, focus() {},
      replaceChildren(...children) { this.children = children; },
      querySelectorAll() { return this.children; }, querySelector() { return node('scene'); },
    });
    return nodes.get(id);
  }
  let stored = saved;
  const window = {addEventListener() {}, matchMedia: () => ({matches: true})};
  vm.runInNewContext(fs.readFileSync('static/js/revision-adventure.js', 'utf8'), {
    window, document: {getElementById: node, body: {dataset: {userId: '42'}},
      addEventListener() {}, createElement: () => node(Symbol())},
    localStorage: {getItem: () => stored, setItem: (_, value) => { if (blocked) throw Error(); stored = value; }},
    clearTimeout() {}, setTimeout() {},
  });
  const pack = {key_points: ['Heat turns water into vapour.', 'Vapour cools.'],
    questions: Array.from({length: 6}, () => ({question: 'What heats water?', options: ['Sun', 'Ice', 'Snow', 'Cold'], correct: 0, answer: 'The sun provides heat.'}))};
  window.BloomAdventure.start(pack, 'Hinglish');
  return {node, window, stored: () => JSON.parse(stored)};
}

test('wrong answers cannot advance; all questions unlock persistent cosmetics', () => {
  const {node, stored} = setup();
  node('lesson-next').handlers.click();
  node('lesson-complete').handlers.click();
  assert.equal(node('reward-theme').options[1].disabled, true);
  node('game-options').children[1].handlers.click();
  assert.equal(node('game-next').hidden, true);
  assert.equal(node('game-progress').value, 0);
  node('game-next').handlers.click();
  assert.match(node('game-level').textContent, /1 \/ 6/);
  for (let i = 0; i < 6; i++) {
    node('game-options').children[0].handlers.click();
    assert.equal(node('game-progress').value, i + 1);
    if (i < 5) node('game-next').handlers.click();
  }
  assert.equal(stored().wins, 1);
  assert.equal(node('reward-theme').options[1].disabled, false);
  node('reward-theme').value = 'ocean'; node('reward-theme').handlers.change();
  assert.equal(node('bloom-adventure').dataset.theme, 'ocean');
  assert.equal(stored().theme, 'ocean');
  const reload = setup(JSON.stringify(stored()));
  assert.equal(reload.node('bloom-adventure').dataset.theme, 'ocean');
  assert.equal(reload.node('game-progress').value, 0);
});

test('lesson navigation is bounded and unavailable speech is disabled', () => {
  const {node} = setup('invalid json');
  assert.equal(node('lesson-voice').disabled, true);
  assert.equal(node('lesson-prev').disabled, true);
  node('lesson-next').handlers.click();
  assert.equal(node('lesson-text').textContent, 'Vapour cools.');
  assert.equal(node('lesson-next').disabled, true);
  node('lesson-next').handlers.click();
  assert.equal(node('lesson-text').textContent, 'Vapour cools.');
});

test('storage failure does not stop reward completion', () => {
  const {node} = setup(null, true);
  node('lesson-next').handlers.click();
  node('lesson-complete').handlers.click();
  for (let i = 0; i < 6; i++) {
    node('game-options').children[0].handlers.click();
    if (i < 5) node('game-next').handlers.click();
  }
  assert.equal(node('reward-robot').options[1].disabled, true);
  assert.match(node('reward-status').textContent, /storage is unavailable/);
});

test('practice stays locked until study completion and locks again on reset', () => {
  const {node, window} = setup();
  assert.equal(node('revision-practice').hidden, true);
  assert.equal(node('revision-answer-review').hidden, true);
  node('lesson-complete').handlers.click();
  assert.equal(node('revision-practice').hidden, true);
  node('game-options').children[0].handlers.click();
  assert.equal(node('game-progress').value, 0);
  node('revision-practice-link').handlers.click({preventDefault() {}});
  assert.equal(node('revision-practice').hidden, true);
  node('lesson-next').handlers.click();
  assert.equal(node('lesson-complete').hidden, false);
  assert.equal(node('revision-practice').hidden, true);
  node('lesson-complete').handlers.click();
  assert.equal(node('revision-practice').hidden, false);
  assert.equal(node('revision-answer-review').hidden, false);
  assert.match(node('practice-nav-label').textContent, /ready/);
  window.BloomAdventure.reset();
  assert.equal(node('revision-practice').hidden, true);
  assert.match(node('practice-nav-label').textContent, /locked/);
});

test('a topic already studied in Revision opens its game immediately', () => {
  const {node, window} = setup();
  window.BloomAdventure.start({key_points: ['Plants use sunlight.'], questions: [
    {question: 'What provides light?', options: ['Sun', 'Soil', 'Water', 'Roots'], correct: 0, answer: 'Sunlight.'}
  ]}, 'English', false, true);
  assert.equal(node('revision-practice').hidden, false);
  assert.equal(node('practice-lesson').hidden, true);
  assert.equal(node('game-rewards').hidden, true);
  assert.equal(node('game-question').textContent, 'What provides light?');
  node('game-options').children[0].handlers.click();
  assert.equal(node('game-progress').value, 1);
  assert.equal(node('game-rewards').hidden, false);
});

test('two wrong answers close the question; prizes require a successful retry', () => {
  const {node, window} = setup();
  window.BloomAdventure.start({key_points: ['Study'], questions: [
    {question: 'Choose A', options: ['A', 'B', 'C', 'D'], correct: 0, answer: 'A is correct.'}
  ]}, 'English', false, true);
  const options = node('game-options').children;
  options[1].handlers.click();
  assert.equal(node('game-attempts').textContent, '1 attempts remaining');
  options[1].handlers.click();
  assert.equal(node('game-attempts').textContent, '1 attempts remaining');
  options[2].handlers.click();
  assert.ok(options.every(b => b.disabled));
  options[0].handlers.click();
  assert.equal(node('game-rewards').hidden, true);
  assert.equal(node('game-retry').hidden, false);
  node('game-retry').handlers.click();
  assert.equal(node('game-attempts').textContent, '2 attempts remaining');
  node('game-options').children[0].handlers.click();
  assert.equal(node('game-rewards').hidden, false);
});

test('distinct completed quizzes unlock one gift each and repeats award nothing', () => {
  const {node, window, stored} = setup();
  const pack = {key_points: ['Study'], questions: [{question: 'A?', options: ['A', 'B', 'C', 'D'], correct: 0, answer: 'A'}]};
  function win(id) {
    window.BloomAdventure.start(pack, 'English', false, true, {id, complete: () => true});
    node('game-options').children[0].handlers.click();
  }
  win('first');
  assert.equal(stored().wins, 1);
  assert.equal(node('reward-theme').options[1].disabled, false);
  assert.equal(node('reward-robot').options[1].disabled, true);
  win('first');
  assert.equal(stored().wins, 1);
  win('second');
  assert.equal(stored().wins, 2);
  assert.equal(node('reward-robot').options[1].disabled, false);
  assert.equal(node('reward-theme').options[2].disabled, true);
  win('third');
  assert.equal(node('reward-theme').options[2].disabled, false);
  assert.equal(node('reward-robot').options[2].disabled, true);
  win('fourth');
  assert.equal(node('reward-robot').options[2].disabled, false);
});
