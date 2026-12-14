(() => {
  const el = id => document.getElementById(id);
  const root = el('bloom-adventure');
  if (!root) return;
  const speech = window.speechSynthesis;
  const key = 'bloom-revision-rewards-v1:' + document.body.dataset.userId;
  let rewards = {};
  try { rewards = JSON.parse(localStorage.getItem(key)) || {}; } catch (_) {}
  if (typeof rewards !== 'object' || Array.isArray(rewards)) rewards = {};
  rewards.wins = Number.isInteger(rewards.wins) ? Math.max(0, Math.min(4, rewards.wins)) : rewards.unlocked === true ? 4 : 0;
  rewards.completed = Array.isArray(rewards.completed) ? rewards.completed.filter(x => typeof x === 'string') : [];
  const gifts = ['Ocean theme', 'Space robot', 'Sunset theme', 'Cat robot'];
  const requirements = {lavender: 0, classic: 0, ocean: 1, space: 2, sunset: 3, cat: 4};
  let pack, language, scene = 0, question = 0, solved = false, playing = false, voice = false, timer;
  let studyComplete = false;
  let attempts = 0, missed = 0;
  let progression = null;
  let visited = new Set();
  function practiceGate() {
    el('revision-practice').hidden = !studyComplete;
    el('revision-answer-review').hidden = !studyComplete;
    el('revision-practice-link').setAttribute('aria-disabled', String(!studyComplete));
    el('practice-nav-label').textContent = studyComplete ? 'Practice · ready' : 'Practice · locked';
    el('practice-lock-status').textContent = studyComplete ? 'Lesson complete. Your practice is ready!' : 'Complete your lesson to unlock practice.';
    el('lesson-complete').hidden = studyComplete || !pack || visited.size !== pack.key_points.length || scene !== pack.key_points.length - 1;
  }
  function finishStudy() {
    if (!pack || visited.size !== pack.key_points.length || scene !== pack.key_points.length - 1) return;
    stop(); studyComplete = true; practiceGate();
  }
  function openPractice() {
    if (!studyComplete) return;
    el('revision-practice').scrollIntoView?.({block: 'start'});
    el('game-question').focus();
  }
  el('lesson-complete').addEventListener('click', () => { finishStudy(); openPractice(); });
  el('revision-practice-link').addEventListener('click', event => {
    event.preventDefault();
    if (studyComplete) openPractice();
    else el('practice-lock-status').textContent = 'Study each point, then choose “Finish studying & start practice”.';
  });
  const words = {
    English: ['Play lesson', 'Pause lesson', 'Try another answer. You can do this!', 'Correct!', 'All levels cleared! Your rewards are unlocked.', 'Level', 'Point'],
    Hindi: ['पाठ चलाएँ', 'रोकें', 'एक और उत्तर चुनें। आप कर सकते हैं!', 'सही जवाब!', 'सभी स्तर पूरे! आपके पुरस्कार खुल गए हैं।', 'स्तर', 'बिंदु'],
    Hinglish: ['Lesson chalao', 'Ruko', 'Ek aur answer try karo. Tum kar sakte ho!', 'Bilkul sahi!', 'Saare levels clear! Tumhare rewards unlock ho gaye.', 'Level', 'Point']
  };
  const copy = i => (words[language] || words.English)[i];
  function save() {
    try { localStorage.setItem(key, JSON.stringify(rewards)); }
    catch (_) { el('reward-status').textContent += ' Browser storage is unavailable; rewards last for this visit.'; }
  }
  function wardrobe() {
    for (const [id, field, allowed] of [['reward-theme', 'theme', ['lavender', 'ocean', 'sunset']], ['reward-robot', 'robot', ['classic', 'space', 'cat']]]) {
      const select = el(id);
      [...select.options].forEach((option, i) => {
        option.disabled = rewards.wins < requirements[option.value];
        option.textContent = option.value[0].toUpperCase() + option.value.slice(1) + (option.disabled ? ` · locked (${requirements[option.value]} wins)` : '');
      });
      const value = allowed.includes(rewards[field]) && rewards.wins >= requirements[rewards[field]] ? rewards[field] : allowed[0];
      select.value = value;
      root.dataset[field] = value;
      document.body.dataset['practice' + field[0].toUpperCase() + field.slice(1)] = value;
    }
    el('reward-status').textContent = rewards.wins < 4 ? `${rewards.wins} / 4 gifts unlocked. Next: ${gifts[rewards.wins]}. Complete another full quiz to earn it.` : 'All four gifts unlocked! Choose your favourite theme and Bloomie.';
  }
  for (const [id, field] of [['reward-theme', 'theme'], ['reward-robot', 'robot']]) {
    el(id).addEventListener('change', () => {
      if (!(el(id).value in requirements) || rewards.wins < requirements[el(id).value]) { wardrobe(); return; }
      rewards[field] = el(id).value;
      wardrobe(); save();
    });
  }
  function stop() {
    clearTimeout(timer); speech?.cancel(); playing = false;
    root.classList.remove('is-playing'); el('lesson-play').textContent = copy(0);
  }
  function narrate() {
    speech?.cancel();
    if (!voice || !speech) return;
    const utterance = new SpeechSynthesisUtterance(pack.key_points[scene]);
    utterance.lang = language === 'English' ? 'en-IN' : 'hi-IN';
    const available = speech.getVoices();
    const matching = available.find(v => v.lang.startsWith(language === 'English' ? 'en' : 'hi'));
    if (!matching) {
      el('lesson-voice-status').textContent = 'No matching voice is available on this device. Read along with Bloomie.';
      return;
    }
    utterance.voice = matching; utterance.rate = 0.9;
    el('lesson-voice-status').textContent = language === 'Hinglish' ? 'Using a Hindi voice; Hinglish pronunciation may vary.' : 'Bloomie is reading this point aloud.';
    speech.speak(utterance);
  }
  function showScene() {
    visited.add(scene); practiceGate();
    el('lesson-count').textContent = `${copy(6)} ${scene + 1} / ${pack.key_points.length}`;
    el('lesson-text').textContent = pack.key_points[scene];
    el('lesson-prev').disabled = scene === 0;
    el('lesson-next').disabled = scene === pack.key_points.length - 1;
    const panel = root.querySelector('.lesson-scene');
    if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) panel.animate?.([{opacity: 0, transform: 'translateY(12px)'}, {opacity: 1, transform: 'translateY(0)'}], {duration: 400});
    narrate();
  }
  function schedule() {
    timer = setTimeout(() => {
      if (speech?.speaking) { schedule(); return; }
      if (scene + 1 >= pack.key_points.length) { finishStudy(); return; }
      scene++; showScene(); schedule();
    }, Math.max(6000, pack.key_points[scene].length * 85));
  }
  el('lesson-play').addEventListener('click', () => {
    if (!pack) return;
    if (playing) { stop(); return; }
    if (scene === pack.key_points.length - 1) scene = 0;
    playing = true; root.classList.add('is-playing'); el('lesson-play').textContent = copy(1);
    showScene(); schedule();
  });
  for (const [id, direction] of [['lesson-prev', -1], ['lesson-next', 1]]) el(id).addEventListener('click', () => {
    if (!pack) return;
    stop(); scene = Math.max(0, Math.min(pack.key_points.length - 1, scene + direction)); showScene();
  });
  el('lesson-voice').disabled = !speech;
  el('lesson-voice').addEventListener('click', () => {
    voice = !voice; el('lesson-voice').textContent = voice ? 'Voice on' : 'Voice off';
    el('lesson-voice').setAttribute('aria-pressed', String(voice));
    if (pack && voice) narrate(); else speech?.cancel();
  });
  function showQuestion() {
    solved = false;
    attempts = 0;
    el('game-attempts').textContent = '2 attempts remaining';
    const item = pack.questions[question];
    const levelCount = Math.min(3, pack.questions.length);
    const level = Math.min(levelCount, Math.floor(question * levelCount / pack.questions.length) + 1);
    el('game-level').textContent = `${copy(5)} ${level} / ${levelCount} · ${question + 1} / ${pack.questions.length}`;
    el('game-question').textContent = item.question;
    el('game-feedback').textContent = '';
    el('game-next').hidden = true;
    el('game-options').replaceChildren(...item.options.map((text, index) => {
      const button = document.createElement('button'); button.type = 'button'; button.textContent = text;
      button.addEventListener('click', () => {
        if (!studyComplete || solved || button.disabled) return;
        attempts++;
        el('game-attempts').textContent = `${2 - attempts} attempts remaining`;
        if (index !== item.correct) {
          button.disabled = true;
          if (attempts < 2) { el('game-feedback').textContent = copy(2); return; }
          missed++; solved = true;
          el('game-options').querySelectorAll('button').forEach(b => { b.disabled = true; });
          el('game-feedback').textContent = 'No attempts left. ' + item.options[item.correct] + ': ' + item.answer;
          finishQuestion(); return;
        }
        solved = true; button.classList.add('correct');
        el('game-options').querySelectorAll('button').forEach(b => { b.disabled = true; });
        el('game-progress').value = question + 1;
        el('game-feedback').textContent = copy(3) + ' ' + item.answer;
        finishQuestion();
      });
      return button;
    }));
  }
  function finishQuestion() {
    el('game-progress').value = question + 1;
    if (question + 1 === pack.questions.length) {
        if (missed) {
          el('game-level').textContent = `Quiz complete: ${pack.questions.length - missed} / ${pack.questions.length} passed. Review the answers, then retry to earn your prize.`;
          el('game-retry').hidden = false;
        } else {
          if (progression && !progression.complete()) {
            el('game-level').textContent = 'Level passed! Continue to the next level using the level cards.';
            return;
          }
          const completionId = progression?.id;
          if (!completionId || !rewards.completed.includes(completionId)) {
            rewards.wins = Math.min(4, rewards.wins + 1);
            if (completionId) rewards.completed.push(completionId);
          }
          wardrobe(); save();
          el('game-rewards').hidden = false;
          el('game-level').textContent = copy(4);
          el('quiz-finish-title').textContent = el('lesson-demo-label').hidden ? 'You completed every level!' : 'You completed the demo!';
          el('quiz-finish').hidden = false;
          el('quiz-finish-title').focus();
          el('quiz-finish').scrollIntoView?.({block: 'center'});
        }
    } else el('game-next').hidden = false;
  }
  el('game-retry').addEventListener('click', () => {
    if (!pack || !solved || question + 1 !== pack.questions.length || !missed) return;
    question = 0; missed = 0; el('game-retry').hidden = true;
    el('game-progress').value = 0; showQuestion(); el('game-question').focus();
  });
  el('game-next').addEventListener('click', () => {
    if (!studyComplete || !solved || question + 1 >= pack.questions.length) return;
    question++; showQuestion(); el('game-question').focus();
  });
  window.BloomAdventure = {
    reset() { stop(); pack = null; studyComplete = false; visited = new Set(); practiceGate(); root.hidden = true; },
    start(value, lang, demo = false, alreadyStudied = false, journey = null) {
      progression = journey;
      stop(); pack = value; language = lang; scene = 0; question = 0;
      studyComplete = alreadyStudied; visited = new Set();
      missed = 0;
      el('game-rewards').hidden = true;
      el('quiz-finish').hidden = true;
      el('game-retry').hidden = true;
      el('practice-lesson').hidden = alreadyStudied;
      root.hidden = false;
      el('lesson-demo-label').hidden = !demo;
      root.lang = language === 'Hindi' ? 'hi' : language === 'Hinglish' ? 'hi-Latn' : 'en';
      el('game-progress').max = pack.questions.length; el('game-progress').value = 0;
      el('lesson-play').textContent = copy(0); wardrobe();
      if (alreadyStudied) practiceGate(); else showScene();
      showQuestion();
    }
  };
  window.addEventListener('pagehide', stop);
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); });
  wardrobe();
})();
