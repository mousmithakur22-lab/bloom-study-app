const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const source = require('node:fs').readFileSync('static/js/robo-workspace.js','utf8');
function setup(page) {
  const nodes = {};
  const node = () => ({children:[],dataset:{},value:'',textContent:'',focus(){},click(){},
    replaceChildren(){this.children=[];this.value='';},
    append(child){this.children.push(child); if(child.value)this.value=child.value;},
    addEventListener(type,fn){this[type]=fn;}});
  for (const name of ['robo-context','robo-label','robo-actions','robo-item','bloomie-input','bloomie-status','bloomie-close']) nodes[name]=node();
  const document = {body:{dataset:{page,userId:'1'}},getElementById:id=>nodes[id],
    createElement:node, querySelectorAll:()=>[{textContent:'Binary search',closest:()=>null}]};
  const window={};
  vm.runInNewContext(source,{window,document,location:{hash:''},Option:class {constructor(label,value){this.value=value;}},Event:class {}});
  return {nodes,workspace:window.BloomWorkspace,node};
}
test('Page actions prepare editable prompts for all study sections',()=>{
  for(const page of ['auth.dashboard','study.plan','tasks.index','tasks.edit','projects.index','projects.detail','skills.index','notes.index','revision.index','revision.practice','robo.index']){
    const {workspace,nodes}=setup(page);
    workspace.refresh();
    assert.equal(nodes['bloomie-input'].value,'');
    nodes['robo-actions'].children[0].click();
    assert.match(nodes['bloomie-input'].value,/Binary search/);
    if(page==='revision.practice')assert.match(nodes['bloomie-input'].value,/without revealing/);
  }
});
test('Robo can fill a task draft without submitting it',()=>{
  const {workspace,nodes,node}=setup('auth.dashboard');
  const parent=node();
  nodes['task-title']={...node(),maxLength:160,dispatchEvent(){},scrollIntoView(){}};
  workspace.offer(parent,'Study loops','Try iterating over a list');
  parent.children[0].children[2].click();
  assert.equal(nodes['task-title'].value,'Study loops');
});
