(() => {
  const el = id => document.getElementById(id);
  let currentPack, currentLanguage;
  let passed = new Set();
  const levels = ["easy", "medium", "hard"];
  const choices = [...document.querySelectorAll('[data-difficulty]')];
  function quizId() {
    // Store a fingerprint, never the study material, with cosmetic rewards.
    let a = 2166136261, b = 5381;
    for (const char of JSON.stringify(currentPack)) {
      a = Math.imul(a ^ char.charCodeAt(0), 16777619);
      b = Math.imul(b, 33) ^ char.charCodeAt(0);
    }
    return 'quiz-' + (a >>> 0).toString(16) + '-' + (b >>> 0).toString(16);
  }
  function prepare(pack, language) {
    if (currentPack !== pack || currentLanguage !== language) passed = new Set();
    currentPack = pack; currentLanguage = language;
    window.BloomAdventure.reset();
    el('difficulty-picker').hidden = false;
    el('challenge-bar').hidden = true;
    choices.forEach(button => {
      const level = button.dataset.difficulty;
      const index = levels.indexOf(level);
      const count = questionsFor(level).length;
      button.disabled = (pack.local ? count === 0 : count !== 10) || (index > 0 && !passed.has(levels[index - 1]));
      button.querySelector('small').textContent = passed.has(level) ? 'Completed' : `${count} questions` + (index > 0 && !passed.has(levels[index - 1]) ? ' - Finish ' + levels[index - 1] + ' first' : ' - Ready');
    });
    el('difficulty-help').textContent = pack.local ? 'Local recall quiz. Complete each level to unlock the next.' : 'Pass Easy, then Medium, then Hard. Ten questions each. Your gift appears after all three.';
  }
  function questionsFor(level) {
    return currentPack.questions.filter((q, i, all) =>
      (q.difficulty || ['easy', 'medium', 'hard'][Math.min(2, Math.floor(i * 3 / all.length))]) === level);
  }
  choices.forEach(button => button.addEventListener('click', () => {
    if (!currentPack || button.disabled) return;
    const level = button.dataset.difficulty;
    document.body.dataset.difficulty = level;
    el('difficulty-picker').hidden = true;
    el('challenge-bar').hidden = false;
    el('challenge-label').textContent = level[0].toUpperCase() + level.slice(1) + ' challenge';
    window.BloomAdventure.start({...currentPack, questions: questionsFor(level)}, currentLanguage, false, true, {
      id: quizId(),
      complete() {
        passed.add(level);
        if (passed.size === 3) {
          el('difficulty-picker').hidden = true;
          el('challenge-bar').hidden = true;
          return true;
        }
        el('difficulty-picker').hidden = false;
        choices.forEach((choice, i) => {
          const name = choice.dataset.difficulty;
          choice.disabled = !questionsFor(name).length || (i > 0 && !passed.has(levels[i - 1]));
          choice.querySelector('small').textContent = passed.has(name) ? 'Completed' : choice.disabled ? 'Locked' : 'Ready - ' + questionsFor(name).length + ' questions';
        });
        el('difficulty-help').textContent = level + ' complete! Your next level is unlocked.';
        return false;
      }
    });
    el('bloom-adventure').scrollIntoView({block: 'start'});
  }));
  el('change-difficulty').addEventListener('click', () => {
    prepare(currentPack, currentLanguage);
    choices.find(button => !button.disabled)?.focus();
  });
  window.addEventListener?.('pageshow', event => {
    if (event.persisted) window.location.reload();
  });
  try {
    const saved = JSON.parse((window.BLOOMDevice ? localStorage : sessionStorage).getItem('bloom-practice:' + document.body.dataset.userId));
    if (!saved) return;
    const {pack, language} = saved;
    if (!pack || typeof pack.title !== 'string' || !Array.isArray(pack.key_points) || !pack.key_points.length ||
        !pack.key_points.every(p => typeof p === 'string') || !Array.isArray(pack.questions) || !pack.questions.length ||
        !pack.questions.every(q => q && typeof q.question === 'string' && typeof q.answer === 'string' &&
          Array.isArray(q.options) && q.options.length === 4 && q.options.every(o => typeof o === 'string') &&
          Number.isInteger(q.correct) && q.correct >= 0 && q.correct < 4)) throw new Error();
    el('practice-topic').textContent = pack.title;
    el('practice-intro').textContent = 'Practice your revision topic in ' + language + '. Your game is ready below. Replay Bloomie’s explanation whenever you need it.';
    if (pack.local) el('practice-intro').textContent = 'Complete the missing words from your source text.';
    prepare(pack, language);
  } catch (_) {
    el('practice-intro').textContent = 'Your previous lesson could not be loaded. Create a new pack in Revision in this tab.';
  }
})();
