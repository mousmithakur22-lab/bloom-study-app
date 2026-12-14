const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

test('difficulty selection filters topic questions and changing difficulty resets the game', () => {
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {dataset: {}, hidden: false, handlers: {},
      addEventListener(event, fn) { this.handlers[event] = fn; }, scrollIntoView() {}, focus() {}, querySelector() { return {}; }});
    return nodes.get(id);
  };
  const choices = ['easy', 'medium', 'hard'].map(level => {
    const item = node(level); item.dataset.difficulty = level; return item;
  });
  const pack = {title: 'Plants', key_points: ['Plants use light.'], questions: choices.flatMap(item => Array.from({length: 10}, () => ({
    difficulty: item.dataset.difficulty, question: item.dataset.difficulty + ' plant question',
    options: ['A', 'B', 'C', 'D'], correct: 0, answer: 'A'
  }))) };
  let started, resets = 0;
  const body = {dataset: {userId: '1'}};
  vm.runInNewContext(fs.readFileSync('static/js/practice.js', 'utf8'), {
    document: {getElementById: node, querySelectorAll: () => choices, body},
    sessionStorage: {getItem: () => JSON.stringify({pack, language: 'Hindi'})},
    window: {BloomAdventure: {reset() { resets++; }, start(...args) { started = args; }}}
  });
  assert.equal(started, undefined);
  assert.equal(node('difficulty-picker').hidden, false);
  assert.equal(node('medium').disabled, true);
  assert.equal(node('hard').disabled, true);
  node('easy').handlers.click();
  assert.equal(started[0].questions.length, 10);
  assert.equal(started[0].questions[0].difficulty, 'easy');
  assert.equal(started[4].complete(), false);
  assert.equal(node('medium').disabled, false);
  assert.equal(node('hard').disabled, true);
  node('medium').handlers.click();
  assert.equal(started[4].complete(), false);
  assert.equal(node('hard').disabled, false);
  node('hard').handlers.click();
  assert.equal(started[0].questions.length, 10);
  assert.equal(started[4].complete(), true);
});
