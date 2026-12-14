(() => {
  const el = id => document.getElementById(id);
  const root = el('robo-context');
  if (!root) return;
  const page = document.body.dataset.page;
  const key = 'bloom-draft:' + document.body.dataset.userId;
  const picker = el('robo-item');
  const input = el('bloomie-input');
  const status = el('bloomie-status');
  const destinations = {plan:'coach-goal', revise:'revision-notes', task:'task-title'};
  function button(parent, label, fn) {
    const item = document.createElement('button');
    item.type = 'button';
    item.textContent = label;
    item.addEventListener('click', fn);
    parent.append(item);
  }
  function fill(kind, text) {
    const field = el(destinations[kind]);
    if (!field) return false;
    if (field.value.trim() && field.value !== text && !window.confirm('Replace the current draft?')) return true;
    if (kind === 'revise') {
      el('revision-source').value = 'notes';
      el('revision-source').dispatchEvent(new Event('change'));
    }
    el('bloomie-close').click();
    field.value = text.slice(0, field.maxLength > 0 ? field.maxLength : 1000);
    field.dispatchEvent(new Event('input', {bubbles:true}));
    field.scrollIntoView({block:'center'});
    field.focus();
    return true;
  }
  function move(kind, text) {
    if (fill(kind, text)) return;
    try {
      sessionStorage.setItem(key, JSON.stringify({kind, text, time:Date.now()}));
      location.assign(root.dataset[kind] + '#robo-draft');
    } catch {
      window.alert('Allow browser storage or copy the text into the form.');
    }
  }
  if (location.hash === '#robo-draft') {
    try {
      const draft = JSON.parse(sessionStorage.getItem(key));
      sessionStorage.removeItem(key);
      if (draft && Date.now() - draft.time < 300000 && typeof draft.text === 'string') {
        fill(draft.kind, draft.text);
      }
    } catch { status.textContent = 'Could not open the draft.'; }
  }
  function offer(parent, topic, reply, visual = {}) {
    const row = document.createElement('div');
    row.className = 'robo-buttons';
    button(row,'Revise answer', () => move('revise', reply));
    button(row,'Plan this topic', () => move('plan', topic));
    button(row,'Draft task', () => move('task', topic));
    button(row,'Watch lesson', () => window.BloomLesson.open(topic, reply, visual));
    parent.append(row);
  }
  function refresh() {
    const actions = el('robo-actions');
    actions.replaceChildren();
    picker.replaceChildren();
    function group(label, selector, prompts) {
      el('robo-label').textContent = label;
      const values = new Set();
      for (const node of document.querySelectorAll(selector)) {
        if (node.closest('[hidden]')) continue;
        const text = (node.value || node.textContent || '').trim().replace(/\s+/g,' ');
        if (text) values.add(text.slice(0, 1350));
      }
      for (const value of values) picker.append(new Option(value.slice(0,100),value));
      picker.hidden = !values.size;
      for (const [label, prompt] of prompts) {
        button(actions,label, () => {
          if (input.disabled) return;
          const context = picker.value || '';
          input.value = prompt + (context ? '\n' + context : ' ');
          input.focus();
          input.scrollTop = 0;
        });
      }
    }
    const explain = ['Explain','Explain this topic with examples and a short self-check.'];
    const steps = ['Break it down','Split this into small steps with time estimates and a first action.'];
    const test = ['Quiz me','Ask one relevant question at a time. Wait for my answer before giving feedback.'];
    const plan = ['Roadmap','Create a progressive learning roadmap with milestones for this goal.'];
    switch(page) {
      case 'auth.dashboard':
        group('Dashboard · choose a task or session','.task-copy,.overview-list li strong',[steps,explain]); break;
      case 'tasks.index': case 'tasks.edit':
        group('Tasks · choose a deadline','.deadline-copy,#title',[steps,['Prioritize','Help me prioritize this task and plan around the deadline.']]); break;
      case 'notes.index':
        group('LearnSpace · choose a note title','.note-info h3',[explain,test]); break;
      case 'study.plan':
        group('Planner · choose a goal or session','#coach-goal,#saved-sessions li,.lane-task-copy,#coach-plan-sessions li',[steps,plan,explain]); break;
      case 'projects.index': case 'projects.detail':
        group('TeamSpace · choose a project or task','.project-tile h2,.task-copy,body[data-page="projects.detail"] .dashboard-title',[steps,['Team roles','Suggest roles, milestones and a review checklist for this project.']]); break;
      case 'skills.index':
        group('SkillPath · choose a skill or goal','.skill-panel-heading h3,.goal-copy',[plan,['Challenge','Give me a practical exercise with success criteria for this skill.']]); break;
      case 'revision.index':
        group('Revision · choose a concept','#revision-summary,#revision-points li,#revision-notes',[explain,test]); break;
      case 'revision.practice':
        group('Practice · current question or topic','#game-question,#practice-topic',[['Hint','Give me a small hint without revealing the answer.'],['Similar question','Give me a similar practice question without its answer.']]); break;
      case 'robo.index':
        group('Robo Chat · choose a follow-up','#question,#answer',[explain,test]); break;
      default: group('Study help','#title',[explain,steps]);
    }
  }
  window.BloomWorkspace = {refresh, offer};
})();
