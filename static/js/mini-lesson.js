(() => {
  const el = name => document.getElementById('movie-' + name);
  const modal = document.getElementById('mini-lesson');
  if (!modal) return;
  const canvas = el('screen'), ctx = canvas.getContext('2d');
  const speech = window.speechSynthesis;
  const clean = s => String(s || '').replace(/[*#_`]/g,'').trim();
  const shorten = (s,n) => s.length > n ? s.slice(0,n-1) + '…' : s;
  function chapters(reply, visual) {
    const nodes = visual.diagram?.nodes;
    const source = Array.isArray(nodes) && nodes.filter(n => n?.detail).length >= 2
      ? nodes.filter(n => n?.detail).map(n => [clean(n.label), clean(n.detail)])
      : (visual.points || clean(reply).split(/\n+|(?<=[.!?।])\s+/u)).map(s => ['',clean(s)]);
    const list = [];
    for (const [title,body] of source) {
      if (!body) continue;
      let rest = body;
      while (rest && list.length < 6) {
        let cut = rest.length;
        if (cut > 195) cut = Math.max(rest.lastIndexOf(' ',195), 1);
        if (cut < 60 && rest.length > 195) cut = 195;
        const text = rest.slice(0,cut);
        const label = title || text.split(/\s+/).slice(0,4).join(' ');
        list.push({label:shorten(label,54), text, duration:Math.max(5, text.split(/\s+/).length / 2.25 + 1)});
        rest = rest.slice(cut).trim();
      }
    }
    return list;
  }
  let scenes=[], total=0, pos=0, index=-1, playing=false, frame, last, three=false, voice=false, model='', angle=0;
  function silence() { if (voice) speech?.cancel(); }
  function speak() {
    silence();
    if (!voice || !playing) return;
    const text=scenes[index].text;
    const line=new SpeechSynthesisUtterance(text);
    line.lang=/[\u0900-\u097f]/.test(text)?'hi-IN':'en-IN';
    speech.speak(line);
  }
  function path(points,color,width=2) {
    ctx.beginPath();
    points.forEach(([x,y],i)=> i ? ctx.lineTo(x,y) : ctx.moveTo(x,y));
    ctx.strokeStyle=color;ctx.lineWidth=width;ctx.stroke();
  }
  function ball([x,y,k],r,color) {
    r*=k;
    ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);
    if (three) {
      const g=ctx.createRadialGradient(x-r*.35,y-r*.45,1,x,y,r);
      g.addColorStop(0,'#ffffff');g.addColorStop(.38,color);g.addColorStop(1,'#183644');
      ctx.fillStyle=g;
    } else ctx.fillStyle=color;
    ctx.fill();
  }
  function label(text,x,y,size=23,color='#e3f5f5') {
    ctx.fillStyle=color; ctx.font='600 '+size+'px system-ui';ctx.textAlign='center';
    ctx.fillText(text,x,y,260);
  }
  function draw() {
    const t=pos, tau=2*Math.PI;
    const turn=three ? angle + .22*Math.sin(t*.55) : 0;
    const pitch=three ? .85 : 0;
    function project(x,y,z=0) {
      const u=x*Math.cos(turn)-z*Math.sin(turn), w=x*Math.sin(turn)+z*Math.cos(turn);
      const depth=y*Math.sin(pitch)+w*Math.cos(pitch);
      const k=three ? 1000/(1000-depth) : 1;
      return [480+u*k,189+(y*Math.cos(pitch)-w*Math.sin(pitch))*k,k];
    }
    const bg=ctx.createLinearGradient(0,0,960,390);
    bg.addColorStop(0,'#102338');bg.addColorStop(1,'#164943');ctx.fillStyle=bg;ctx.fillRect(0,0,960,390);
    for(let i=0;i<90;i++){ctx.fillStyle='#cef7ed32';ctx.fillRect(i*277%960,i*i*31%390,2,2);}
    const mint='#70ebc3', gold='#ffca64', blue='#8fbefa';
    if (model==='wave') {
      const wave=(x,z=0)=>project(x,84*Math.sin(x/44-t*2.2),z);
      for(let z=three?-60:0;z<=60;z+=20) {
        path(Array.from({length:161},(_,i)=>wave(i*5-400,z)),z===0?mint:'#8fbefa50',z===0?5:2);
        if(!three)break;
      }
      path([project(-400,0),project(400,0)],'#ecfffc80');
      ball(wave(0),13,gold);
      label('Transverse wave',480,38);
      label('The marker moves up and down',480,366,18,gold);
      return;
    }
    if(model==='atom') {
      const particles=[];
      for(let row=-2;row<=2;row++){
        for(let col=-2;col<=2;col++){
          if(row*row+col*col>5)continue;
          const x=col*23,y=row*22,z=18*Math.sin(row+col+t*.4);
          particles.push({p:project(x,y,z),color:(row+col)%2?blue:gold});
        }
      }
      for(let i=0;i<500;i++){
        const a=i*2.4+t*.12,r=86+Math.pow((i*137%503)/503,1.6)*170;
        const [x,y]=project(r*Math.cos(a),r*Math.sin(a)*.55,three?Math.sin(i*3.8)*52:0);
        ctx.fillStyle='#70ebc381';ctx.fillRect(x,y,3,3);
      }
      particles.sort((a,b)=>a.p[2]-b.p[2]).forEach(o=>ball(o.p,14,o.color));
      label('Nucleus',480,295);
      label('Electron cloud',190,67,21,mint);
      label('Conceptual model',810,360,17);
      return;
    }
    if (model==='orbit') {
      const orbit=a=>project(240*Math.cos(a),135*Math.sin(a),0);
      path(Array.from({length:121},(_,i)=>orbit(i*tau/120)),'#99dedb88',3);
      const earth=orbit(t*.36);
      ball(project(0,0),43,gold);label('Sun',480,262);
      ball(earth,25,blue);label('Earth',earth[0],earth[1]-36);
      if(index===1 && model==='orbit') {
        const [x,y]=earth;
        path([[x,y],[x+(480-x)*.55,y+(189-y)*.55]],gold,4);
        label('Gravity',480,45,24,gold);
      }
      label('Illustration · not to scale',800,365,17);
      return;
    }
    const n=scenes.length;
    const nodes=scenes.map((s,i)=>{
      const a=tau*(i-index)/n + Math.PI/2;
      return {i,p:n===1?project(0,0):project(290*Math.cos(a),112*Math.sin(a),three?35*Math.cos(2*a):0)};
    });
    const center=nodes[index].p;
    for (const node of nodes) {
      if(node.i===index)continue;
      const end=node.p;
      path([center,end],'#9cccca77',3);
      const f=(t*.51+node.i*.23)%1;
      ball([center[0]+f*(end[0]-center[0]),center[1]+f*(end[1]-center[1]),1],5,mint);
    }
    nodes.sort((a,b)=>a.p[2]-b.p[2]);
    for(const {i,p} of nodes){
      const active=i===index;
      ball(p,active?33+2*Math.sin(t*3):22,active?gold:mint);
      label(String(i+1),p[0],p[1]+8,23,'#0b2631');
      label(shorten(scenes[i].label,19),p[0],p[1]+(active?68:51),active?25:21,active?gold:'#ddf6f4');
    }
  }
  const clock=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
  function render(force=false) {
    const i=scenes.findIndex(s=>pos<s.end);
    const current=i<0?scenes.length-1:i;
    if(current!==index || force) {
      index=current;
      el('label').textContent=scenes[index].label;
      el('caption').textContent=scenes[index].text;
      el('count').textContent='Scene '+(index+1)+' / '+scenes.length;
      el('prev').disabled=!index;
      el('next').disabled=index===scenes.length-1;
      speak();
    }
    el('progress').value=Math.round(1000*pos/total);
    el('clock').textContent=clock(pos)+' / '+clock(total);
    el('play').textContent=playing?'Pause':pos>=total?'Replay':'Play';
    draw();
  }
  function tick(now) {
    if (!playing) return;
    pos=Math.min(total,pos+(now-last)/1000);last=now;
    if(pos>=total){playing=false;silence();}
    render();
    if(playing) frame=requestAnimationFrame(tick);
  }
  function run(on) {
    cancelAnimationFrame(frame);playing=on;last=performance.now();
    if(on && pos>=total)pos=0;
    render(true);
    if(on)frame=requestAnimationFrame(tick);
  }
  function dimension(value) {
    three=value;
    el('2d').setAttribute('aria-pressed',String(!three));
    el('3d').setAttribute('aria-pressed',String(three));
    if(index>=0)draw();
  }
  function open(title,reply,visual={},mode='2d') {
    scenes=chapters(reply,visual);
    if(!scenes.length)return;
    total=0;
    for(const s of scenes){s.start=total;total+=s.duration;s.end=total;}
    const topic = String(title).toLowerCase();
    model = visual.example === 'orbit' || /earth.{0,24}(orbit|revolution)|orbit.{0,20}earth/.test(topic) ? 'orbit'
      : /\b(transverse waves?|sine waves?|sinusoidal waves?)\b/.test(topic) ? 'wave'
      : /\b(atom|atoms|atomic structure)\b/.test(topic) ? 'atom' : 'map';
    pos=0;index=-1;angle=0;
    el('title').textContent=shorten(clean(title),95);
    if(!modal.open)modal.showModal();
    dimension(mode==='3d');
    run(true);
  }
  function seek(time){if(time>=total){playing=false;cancelAnimationFrame(frame);}pos=time;last=performance.now();render(true);}
  el('prev').onclick=()=>seek(scenes[Math.max(0,index-1)].start);
  el('next').onclick=()=>seek(scenes[Math.min(scenes.length-1,index+1)].start);
  el('play').onclick=()=>run(!playing);
  el('progress').oninput=e=>seek(total*Number(e.target.value)/1000);
  el('2d').onclick=()=>dimension(false);
  el('3d').onclick=()=>dimension(true);
  el('voice').disabled=!speech || !window.SpeechSynthesisUtterance;
  el('voice').onclick=()=>{
    silence();voice=!voice;
    el('voice').setAttribute('aria-pressed',String(voice));
    el('voice').textContent=voice?'Voice on':'Voice off';
    if(voice)seek(scenes[index].start);
  };
  canvas.onpointermove=e=>{if(three && e.buttons===1){angle=Math.max(-.65,Math.min(.65,angle+e.movementX*.008));draw();}};
  el('close').onclick=()=>modal.close();
  function stop(){playing=false;cancelAnimationFrame(frame);silence();}
  modal.addEventListener('close',stop);
  window.addEventListener('pagehide',stop);
  document.addEventListener('visibilitychange',()=>{if(document.hidden && playing)run(false);});
  document.getElementById('watch-revision')?.addEventListener('click',()=>{
    open(document.getElementById('revision-title').textContent,'',{
      points:[...document.querySelectorAll('#revision-points li')].map(n=>n.textContent)
    });
  });
  document.getElementById('lesson-example')?.addEventListener('click',()=>{
    open("Why Earth orbits the Sun",'',{example:'orbit',diagram:{nodes:[
      {label:'Forward motion',detail:'Earth travels through space. Without a force pulling it inward, it would move in a straight line.'},
      {label:'Gravity',detail:'The Sun pulls Earth toward its center. This changes the direction of Earth’s motion continuously.'},
      {label:'One orbit',detail:'Earth keeps falling toward the Sun while moving sideways. One trip around the Sun takes about a year.'}
    ]}},'3d');
  });
  window.BloomLesson={open};
})();
