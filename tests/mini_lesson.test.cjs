const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
test('Animated lesson supports scenes, playback, 3D, captions, narration and revision',()=>{
  let callback, spoken, texts=[];
  const noop=()=>{};
  const ctx=new Proxy({
    createRadialGradient:()=>({addColorStop:noop}),createLinearGradient:()=>({addColorStop:noop}),
    fillText:text=>texts.push(text)
  },{get:(obj,k)=>obj[k]||noop});
  const nodes={};
  const el=id=>nodes[id]??={getContext:()=>ctx,showModal(){this.open=true;},setAttribute(k,v){this[k]=v;},
    addEventListener(k,v){this[k]=v;}};
  const window={addEventListener:noop,SpeechSynthesisUtterance:class{constructor(text){this.text=text;}},
    speechSynthesis:{speak:x=>spoken=x.text,cancel:noop}};
  vm.runInNewContext(fs.readFileSync('static/js/mini-lesson.js','utf8'),{
    window,SpeechSynthesisUtterance:window.SpeechSynthesisUtterance,
    document:{getElementById:el,addEventListener:noop,querySelectorAll:()=>[{textContent:'Review this point.'}]},
    performance:{now:()=>0},requestAnimationFrame:fn=>callback=fn,cancelAnimationFrame:noop
  });
  el('lesson-example').click();
  assert.equal(el('movie-3d')['aria-pressed'],'true');
  assert.ok(texts.includes('Earth'));
  el('movie-next').onclick();
  assert.equal(el('movie-label').textContent,'Gravity');
  el('movie-voice').onclick();
  assert.match(spoken,/Sun/);
  el('movie-2d').onclick();
  el('movie-play').onclick();
  assert.equal(el('movie-play').textContent,'Play');
  el('movie-play').onclick(); callback(100000);
  assert.equal(el('movie-play').textContent,'Replay');
  for(const [topic,label] of [['atom','Nucleus'],['sine wave','Transverse wave'],['Algebra','Variables represent numbers.']]){
    texts=[];
    window.BloomLesson.open(topic,'Variables represent numbers. Solve for x.',{},'3d');
    assert.ok(texts.some(x=>label.startsWith(x.replace('…',''))));
  }
  el('watch-revision').click();
  assert.equal(el('movie-caption').textContent,'Review this point.');
});
