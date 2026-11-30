// Integration check of real application events/API in a simulated DOM.
// No browser rendering, layout, image loading or native touch is verified here.
const path = require('node:path');
const { JSDOM, VirtualConsole } = require(path.resolve(__dirname, '../artifacts/dom-check/node_modules/jsdom'));
const fs = require('node:fs');
const assert = require('node:assert/strict');
const {radialLayout,distanceToRect,swipePosition}=require('../plateforme/web_assets/selection-layout.js');
const BASE=process.env.MAUVE_TEST_URL || 'http://localhost:8000';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const errors = [];
process.chdir(path.resolve(__dirname, '..'));
const virtualConsole = new VirtualConsole();
virtualConsole.on('jsdomError', error => errors.push(error.message));
let calls = 0, inFlight = 0;
function dom(stored, mode='explore', tasteStored=null) {
  const hash=mode==='explore'?'#explorer':mode==='taste'?'#mes-gouts':'';
  const d = new JSDOM(fs.readFileSync('plateforme/web_assets/index.html', 'utf8'), { url: BASE+'/'+hash, runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole });
  const w = d.window;
  w.structuredClone = structuredClone;
  w.AbortController = AbortController;
  w.testMotion = { matches: true };
  w.matchMedia = () => w.testMotion;
  w.HTMLElement.prototype.scrollIntoView = function () {};
  w.HTMLElement.prototype.scrollBy = function () {};
  w.HTMLElement.prototype.setPointerCapture = function () {};
  const originalRect=w.Element.prototype.getBoundingClientRect;
  // Geometry comes from the real layout function. No browser layout is simulated.
  w.Element.prototype.getBoundingClientRect=function(){
    let left,top,width,height;
    if(this.classList.contains('orbit-canvas')) {
      left=top=0; width=parseFloat(this.style.width);height=parseFloat(this.style.height);
    } else if(this.classList.contains('radial-card') || this.classList.contains('aim-hub')) {
      const canvas=this.closest('.orbit-canvas');
      if(this.classList.contains('radial-card')) {
        width=parseFloat(canvas.style.getPropertyValue('--orbit-card-width'));
        height=parseFloat(canvas.style.getPropertyValue('--orbit-card-height'));
        left=parseFloat(this.style.left)-width/2;top=parseFloat(this.style.top)-height/2;
      } else {
        width=height=112;left=parseFloat(canvas.style.width)/2-56;top=parseFloat(canvas.style.height)/2-56;
      }
    } else return originalRect.call(this);
    return {left,top,width,height,right:left+width,bottom:top+height,x:left,y:top};
  };
  w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  w.HTMLDialogElement.prototype.close = function () { this.open = false; this.dispatchEvent(new w.Event('close')); };
  w.fetch = async (path, opts) => {
    calls++; inFlight++;
    try {
      if (w.testOffline && ['/api/discover','/api/recommend'].includes(path)) throw new TypeError('Failed to fetch');
      return await fetch(new URL(path, w.location.href), opts);
    }
    finally { inFlight--; }
  };
  if (stored) w.localStorage.setItem('mauve.discovery.v1', stored);
  if (tasteStored) w.localStorage.setItem('mauve.tastes.v1',tasteStored);
  w.eval(fs.readFileSync('plateforme/web_assets/selection-layout.js', 'utf8'));
  w.eval(fs.readFileSync('plateforme/web_assets/app.js', 'utf8'));
  w.eval(fs.readFileSync('plateforme/web_assets/modes.js', 'utf8'));
  w.eval(fs.readFileSync('plateforme/web_assets/vision.js', 'utf8'));
  w.eval(fs.readFileSync('plateforme/web_assets/search.js', 'utf8'));
  return w;
}
async function until(check, label) {
  for (let i = 0; i < 600; i++) { if (check()) return; await delay(10); }
  throw new Error(`Timeout: ${label}`);
}
async function ready(w) {
  await until(() => !inFlight && w.document.getElementById('choice-stage').getAttribute('aria-busy') === 'false', 'ready');
  const error = w.document.getElementById('error');
  assert.ok(error.hidden, error.textContent);
}
async function act(w, callback) {
  const n = calls; callback(); await until(() => calls > n, 'request after event'); await ready(w);
}
function click(w, id) { return act(w, () => w.document.getElementById(id).click()); }
function card(w, index=0) { return act(w, () => w.document.querySelector(`[data-choice="${index}"]`).click()); }
function chapter(w) { return w.document.getElementById('chapter-label').textContent; }
async function leaf(w) {
  const start = chapter(w);
  const platformCount=w.document.querySelectorAll('.platform-chip').length;
  await card(w);
  if(start==='PLATEFORMES') assert.equal(w.document.querySelectorAll('.platform-chip').length,platformCount+1);
  else assert.notEqual(chapter(w),start,'One precise choice must immediately advance the step');
}
function point(w,target,type,x,y,id=1){
  const event=new w.MouseEvent(type,{bubbles:true,cancelable:true,clientX:x,clientY:y,button:0});
  Object.defineProperty(event,'pointerId',{value:id});target.dispatchEvent(event);
}
(async () => {
  // Every ring stays inside its board, and no cards overlap, including narrow screens.
  for(const width of [320,679,1100]) for(const count of [3,4,8,19,38,58,62,100]) {
    const layout=radialLayout(count,width);
    assert.equal(layout.points.length,count);
    for(const [i,p] of layout.points.entries()) {
      assert.ok(Math.abs(p.x)+layout.cardWidth/2<=layout.width/2);
      assert.ok(Math.abs(p.y)+layout.cardHeight/2<=layout.height/2);
      for(const q of layout.points.slice(0,i)) assert.ok(Math.abs(p.x-q.x)>=layout.cardWidth+11.9 || Math.abs(p.y-q.y)>=layout.cardHeight+11.9,'Cards overlap');
    }
  }
  assert.equal(distanceToRect(5,5,{left:0,top:0,right:10,bottom:10}),0);
  assert.equal(distanceToRect(13,14,{left:0,top:0,right:10,bottom:10}),5);
  for(const dx of [-24,0,24]) assert.equal(swipePosition(dx).index,-1,'The whole central 20% including boundaries is neutral');
  assert.equal(swipePosition(-24.001).index,0);
  assert.equal(swipePosition(24.001).index,1);
  assert.equal(swipePosition(-500).value,0);
  assert.equal(swipePosition(500).value,100);
  let w = dom(); await ready(w);
  const search = w.document.getElementById('program-search');
  const panel = w.document.getElementById('program-search-panel');
  async function searchProgram(query) {
    search.focus(); search.value = query; search.dispatchEvent(new w.Event('input', {bubbles:true}));
    await until(()=>!inFlight && w.document.querySelectorAll('.program-suggestion').length, 'header search results');
  }
  await searchProgram('Avatar');
  assert.ok([...w.document.querySelectorAll('.program-suggestion small')].some(node=>node.textContent.includes('Série')));
  assert.ok([...w.document.querySelectorAll('.program-suggestion small')].some(node=>node.textContent.includes('Film')));
  search.dispatchEvent(new w.KeyboardEvent('keydown', {key:'ArrowDown',bubbles:true}));
  assert.equal(search.getAttribute('aria-activedescendant'), 'program-option-0');
  w.document.getElementById('header-search').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
  await until(()=>!inFlight && w.document.getElementById('detail-content').querySelector('h2'), 'searched detail');
  assert.ok(w.document.getElementById('detail-dialog').open);
  assert.ok(panel.hidden);
  w.document.getElementById('close-detail').click();
  for (const mode of ['home','explore','taste','image','mood']) {
    if(mode==='home') w.document.querySelector('.brand').click();
    else w.document.querySelector(`#mode-switch [data-mode="${mode}"]`).click();
    assert.ok(!search.closest('[hidden]'), `Header search available in ${mode}`);
    await searchProgram('Interstellar');
    search.dispatchEvent(new w.KeyboardEvent('keydown', {key:'Escape',bubbles:true,cancelable:true}));
    assert.ok(panel.hidden);
  }
  await searchProgram('Interstellar');
  w.document.querySelector('.program-suggestion').click();
  await until(()=>!inFlight && w.document.getElementById('detail-content').querySelector('h2'), 'clicked search result');
  assert.match(w.document.getElementById('detail-content').textContent, /Interstellar/);
  w.document.getElementById('close-detail').click();
  search.focus(); search.value='zzzzzzzzzzzzzzzzzz'; search.dispatchEvent(new w.Event('input',{bubbles:true}));
  await until(()=>w.document.getElementById('program-search-status').textContent.includes('Aucun programme'), 'empty header search');
  search.value='Avatar'; search.dispatchEvent(new w.Event('input',{bubbles:true}));
  search.value=''; search.dispatchEvent(new w.Event('input',{bubbles:true}));
  await delay(250); assert.ok(panel.hidden, 'Clearing cancels pending search');
  w.document.querySelector('#mode-switch [data-mode="explore"]').click();
  const ids=[...w.document.querySelectorAll('[id]')].map(e=>e.id);
  assert.equal(ids.length,new Set(ids).size,'HTML IDs must be unique');
  assert.equal(w.document.querySelectorAll('.choice-card').length, 2);
  assert.ok(w.document.getElementById('recommendations').hidden);
  const initialCalls=calls;
  const initialStage=w.document.getElementById('choice-stage');
  assert.equal(w.document.getElementById('swipe-range').value,'50');
  point(w,initialStage,'pointerdown',100,150);
  point(w,initialStage,'pointermove',20,150);
  assert.equal(initialStage.querySelector('.is-target').dataset.choice,'0');
  point(w,initialStage,'pointermove',180,150);
  assert.equal(initialStage.querySelector('.is-target').dataset.choice,'1');
  point(w,initialStage,'pointercancel',180,150);
  assert.equal(initialStage.querySelector('.is-target'),null);
  assert.equal(calls,initialCalls,'Canceled swipe must not choose a card');
  point(w,initialStage,'pointerdown',100,150);
  point(w,initialStage,'pointermove',200,150);
  assert.equal(initialStage.querySelector('.is-target').dataset.choice,'1');
  point(w,initialStage,'pointermove',110,150);
  assert.equal(initialStage.querySelector('.is-target'),null,'Returning to the middle removes every verdict');
  assert.ok(w.document.querySelector('.swipe-slider').classList.contains('in-neutral'));
  point(w,initialStage,'pointerup',110,150);
  initialStage.querySelector('[data-choice="0"]').click();
  assert.equal(calls,initialCalls,'Releasing in the middle after a long drag must not choose');
  await delay(260);
  // Real app pointer handlers, with simulated PointerEvents.
  await act(w, () => {
    const stage=w.document.getElementById('choice-stage');
    const before=[...stage.querySelectorAll('.choice-card')].map(c=>c.style.transform);
    point(w,stage,'pointerdown',100,150);
    point(w,stage,'pointermove',200,150);
    assert.equal(stage.querySelector('.is-target').dataset.choice,'1');
    assert.equal(stage.querySelector('.is-rejected').dataset.choice,'0');
    assert.equal(stage.querySelector('.is-target .verdict-check').tagName.toLowerCase(),'svg');
    assert.deepEqual([...stage.querySelectorAll('.choice-card')].map(c=>c.style.transform),before);
    assert.equal(stage.style.getPropertyValue('--dx'),'');
    point(w,stage,'pointerup',200,150);
  });
  assert.match(w.document.getElementById('breadcrumbs').textContent,/Série/);
  await delay(260);
  assert.equal(chapter(w),'GENRE');
  assert.ok(w.document.querySelectorAll('.radial-card').length>2);
  assert.equal(w.document.querySelectorAll('.radial-card.popular-genre').length,5);
  const genreSearch=w.document.querySelector('.orbit-search input');
  const genreTotal=w.document.querySelectorAll('.radial-card').length;
  const genreSearchCalls=calls;
  genreSearch.value='Drame';genreSearch.dispatchEvent(new w.Event('input',{bubbles:true}));
  assert.ok(w.document.querySelectorAll('.radial-card:not([hidden])').length<genreTotal);
  assert.ok(w.document.querySelectorAll('.radial-card:not([hidden])').length>0);
  genreSearch.value='zzzz-no-match';genreSearch.dispatchEvent(new w.Event('input',{bubbles:true}));
  assert.equal(w.document.querySelector('.orbit-empty').hidden,false);
  genreSearch.value='';genreSearch.dispatchEvent(new w.Event('input',{bubbles:true}));
  assert.equal(w.document.querySelectorAll('.radial-card:not([hidden])').length,genreTotal);
  assert.equal(calls,genreSearchCalls);
  const genreOptions=[...w.document.querySelectorAll('.radial-card')];
  const keyboardCalls=calls;
  w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
  assert.equal(w.document.activeElement,genreOptions[0]);
  w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
  assert.equal(w.document.activeElement,genreOptions[1]);
  assert.equal(calls,keyboardCalls,'Moving keyboard focus must not choose a radial card');
  // Hover points the bow without selecting; dragging from its hub selects on release.
  const genreCard=w.document.querySelector('.radial-card');
  const rect=genreCard.getBoundingClientRect();
  const tx=rect.left+rect.width/2,ty=rect.top+rect.height/2;
  const countBeforeHover=calls;
  point(w,w.document.getElementById('choice-stage'),'pointermove',tx,ty);
  assert.equal(w.document.querySelector('.radial-card.is-target'),genreCard);
  assert.equal(calls,countBeforeHover);
  const hub=w.document.querySelector('.aim-hub');const hr=hub.getBoundingClientRect();
  await act(w,()=>{
    point(w,hub,'pointerdown',hr.left+hr.width/2,hr.top+hr.height/2);
    point(w,w.document.getElementById('choice-stage'),'pointermove',tx,ty);
    assert.ok(w.document.querySelector('.orbit-canvas').style.getPropertyValue('--aim-angle'));
    point(w,w.document.getElementById('choice-stage'),'pointerup',tx,ty);
  });
  assert.equal(chapter(w),'PLATEFORMES');
  assert.equal(w.document.querySelectorAll('.result-card').length,5);
  const beforeResults=[...w.document.querySelectorAll('.result-title')].map(e=>e.textContent);
  await delay(260);
  const totalCards=w.document.querySelectorAll('.radial-card').length;
  assert.equal(totalCards,10);
  assert.equal(w.document.querySelector('.orbit-search input'),null);
  const searchCalls=calls;
  // Releasing the bow in its dead zone cancels instead of selecting a nearby option.
  const h2=w.document.querySelector('.aim-hub');const h2r=h2.getBoundingClientRect();
  point(w,h2,'pointerdown',h2r.left+56,h2r.top+56);
  point(w,w.document.getElementById('choice-stage'),'pointerup',h2r.left+56,h2r.top+56);
  assert.equal(calls,searchCalls);
  point(w,h2,'pointerdown',h2r.left+56,h2r.top+56);
  point(w,w.document.getElementById('choice-stage'),'pointermove',-150,-150);
  point(w,w.document.getElementById('choice-stage'),'pointerup',-150,-150);
  assert.equal(calls,searchCalls,'Release outside every card must cancel');
  await delay(260);
  await leaf(w);
  assert.equal(w.document.querySelectorAll('.platform-chip').length,1);
  assert.equal(w.document.querySelectorAll('.radial-card').length,9);
  await leaf(w);
  assert.equal(w.document.querySelectorAll('.platform-chip').length,2);
  await click(w,'continue-platforms');
  assert.equal(chapter(w),'LANGUE ORIGINALE');
  const stored=w.localStorage.getItem('mauve.discovery.v1');
  // Reload/resume uses actual saved state and the actual HTTP API.
  w.close(); w=dom(stored); await ready(w);
  assert.equal(chapter(w),'LANGUE ORIGINALE');
  assert.ok(w.document.getElementById('breadcrumbs').textContent.includes('Série'));
  await click(w,'back'); assert.equal(chapter(w),'PLATEFORMES');
  assert.equal(w.document.querySelectorAll('.platform-chip').length,2);
  await click(w,'continue-platforms');
  // Finish early and open/close a detailed result.
  await click(w,'finish'); assert.ok(w.document.querySelector('.completion'));
  const n=calls; w.document.querySelector('.result-card').click();
  await until(()=>calls>n && !inFlight && w.document.getElementById('detail-title'),'detail loaded');
  assert.ok(w.document.getElementById('detail-dialog').open);
  assert.ok(w.document.querySelector('.detail-synopsis').textContent.length>0);
  assert.equal(w.document.querySelectorAll('.estimates dt').length,4);
  w.document.getElementById('close-detail').click();
  assert.equal(w.document.getElementById('detail-dialog').open,false);
  // Editing the type chip returns to the first step, clearing later answers.
  await act(w,()=>w.document.querySelector('.crumb').click()); assert.equal(chapter(w),'FORMAT');
  await act(w,()=>w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true})));
  assert.match(w.document.getElementById('breadcrumbs').textContent,/Film/);
  await leaf(w); assert.equal(chapter(w),'PLATEFORMES');
  await click(w,'skip');
  // Every optional step can be skipped; film must never display series status.
  const seen=[];
  while(!w.document.querySelector('.completion')) {
    seen.push(chapter(w)); await click(w,'skip');
    if(seen.length>15) throw new Error('Nonterminating optional journey');
  }
  assert.ok(!seen.includes('STATUT DE LA SÉRIE'));
  assert.ok(seen.includes('AMBIANCE MUSICALE'));
  assert.equal(w.document.querySelectorAll('.result-card').length,5);
  await click(w,'restart'); assert.equal(chapter(w),'FORMAT');
  // Restart during an in-progress card animation must cancel that choice.
  w.testMotion.matches=false;
  w.document.querySelector('[data-choice="0"]').click();
  await click(w,'restart');
  await delay(250);
  assert.equal(chapter(w),'FORMAT');
  w.testMotion.matches=true;
  // A failed HTTP update is visible and retry completes the same selection.
  w.testOffline=true;
  let countBefore=calls;
  w.document.querySelector('[data-choice="0"]').click();
  await until(()=>calls>countBefore && !inFlight && w.document.getElementById('choice-stage').getAttribute('aria-busy')==='false','offline error');
  assert.equal(w.document.getElementById('error').hidden,false);
  assert.match(w.document.getElementById('error-message').textContent,/serveur local/);
  w.testOffline=false;
  await click(w,'retry'); assert.equal(chapter(w),'GENRE');
  // Old binary branch histories resume with all genres and without redundant Back steps.
  w.close();w=dom(JSON.stringify({version:1,state:{answers:{type:'film'},branch:['28','12'],platforms:[],finished:false},history:[{answers:{},branch:[],platforms:[],finished:false},{answers:{type:'film'},branch:['28'],platforms:[],finished:false}]}));
  await ready(w);
  assert.equal(w.document.querySelectorAll('.radial-card').length,19);
  await click(w,'back');assert.equal(chapter(w),'FORMAT');
  // The native range previews while dragging; releasing inside its neutral band cancels.
  let range=w.document.getElementById('swipe-range');
  const sliderCalls=calls;
  point(w,range,'pointerdown',120,10);
  range.value='90';range.dispatchEvent(new w.Event('input',{bubbles:true}));
  assert.equal(w.document.querySelector('.choice-card.is-target').dataset.choice,'1');
  range.value='55';range.dispatchEvent(new w.Event('input',{bubbles:true}));
  assert.equal(w.document.querySelector('.choice-card.is-target'),null);
  point(w,range,'pointerup',120,10);
  assert.equal(calls,sliderCalls);
  await act(w,()=>{
    point(w,range,'pointerdown',120,10);
    range.value='10';range.dispatchEvent(new w.Event('input',{bubbles:true}));
    point(w,range,'pointerup',10,10);
  });
  assert.match(w.document.getElementById('breadcrumbs').textContent,/Film/);
  // A real unique language/genre combination must immediately show the final poster.
  w.close();
  w=dom(JSON.stringify({version:1,state:{answers:{type:'film',genre:'18',platform:null},branch:[],platforms:[],finished:false},history:[]}));
  await ready(w);
  const languageCard=[...w.document.querySelectorAll('.radial-card')].find(c=>c.querySelector('.radial-count').textContent==='1 titres');
  assert.ok(languageCard,'The real catalogue should have at least one unique language in Drama');
  await act(w,()=>languageCard.click());
  assert.ok(w.document.querySelector('.single-result'));
  assert.ok(w.document.getElementById('single-result-title').textContent);
  assert.equal(w.document.querySelectorAll('.choice-card,.radial-card').length,0);
  assert.ok(w.document.getElementById('skip').hidden);
  assert.ok(w.document.getElementById('recommendations').hidden);
  const detailCalls=calls;w.document.querySelector('.single-result .primary-button').click();
  await until(()=>calls>detailCalls&&!inFlight&&w.document.getElementById('detail-title'),'single result detail');
  assert.equal(w.document.getElementById('detail-title').textContent,w.document.getElementById('single-result-title').textContent);
  w.document.getElementById('close-detail').click();
  await click(w,'back');assert.equal(chapter(w),'LANGUE ORIGINALE');
  // A damaged restored state is discarded by the API validation/retry.
  w.close(); w=dom(JSON.stringify({version:1,state:{answers:{bad:'x'}},history:[]})); await ready(w);
  assert.equal(chapter(w),'FORMAT');
  // New landing page, two independent modes, real autocomplete and recommendations.
  w.close();w=dom(null,'home');await ready(w);
  assert.equal(w.document.getElementById('home-view').hidden,false);
  assert.equal(w.document.getElementById('mode-switch').hidden,true);
  w.document.querySelector('.entry-card[data-mode="taste"]').click();
  assert.equal(w.MauveModes.current,'taste');
  assert.equal(w.document.querySelector('#mode-switch [data-mode="taste"]').getAttribute('aria-pressed'),'true');
  for(const [index,query] of ['Interstellar','Inception','Arrival'].entries()) {
    const input=w.document.getElementById(`seed-input-${index}`);
    input.value=query;input.dispatchEvent(new w.Event('input',{bubbles:true}));
    await until(()=>w.document.querySelectorAll(`#seed-suggestions-${index} .seed-suggestion`).length>0,'autocomplete results');
    if(index===1) input.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
    else w.document.querySelector(`#seed-suggestions-${index} .seed-suggestion`).click();
    assert.equal(w.document.querySelectorAll('.seed-slot.has-seed').length,index+1);
    if(index===0) {
      w.document.querySelector('#mode-switch [data-mode="explore"]').click();
      await card(w,0);assert.equal(chapter(w),'GENRE');
      w.document.querySelector('#mode-switch [data-mode="taste"]').click();
      assert.equal(w.document.querySelectorAll('.seed-slot.has-seed').length,1);
    }
  }
  const seedState=JSON.parse(w.localStorage.getItem('mauve.tastes.v1'));
  assert.equal(new Set(seedState.seeds.map(seed=>seed.id)).size,3);
  assert.equal(w.document.getElementById('taste-submit').disabled,false);
  const personalCalls=calls;
  w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}));
  assert.equal(calls,personalCalls,'Explorer keyboard shortcuts must be inactive in Mes goûts');
  await act(w,()=>w.document.getElementById('taste-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true})));
  await until(()=>w.document.querySelectorAll('.taste-result').length===5 && !w.document.getElementById('taste-submit').disabled,'personalized results');
  const recommendations=[...w.document.querySelectorAll('.taste-result')].map(card=>card.dataset.titleId);
  assert.equal(new Set(recommendations).size,5);
  assert.ok(!recommendations.some(id=>seedState.seeds.some(seed=>seed.id===id)));
  assert.ok(w.document.querySelectorAll('.taste-reason').length>=5);
  w.testOffline=true;
  w.document.getElementById('taste-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
  await until(()=>!w.document.getElementById('taste-error').hidden&&!w.document.getElementById('taste-submit').disabled,'personal error');
  w.testOffline=false;
  await act(w,()=>w.document.getElementById('taste-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true})));
  await until(()=>w.document.querySelectorAll('.taste-result').length===5&&!w.document.getElementById('taste-submit').disabled,'personal retry');
  w.document.querySelectorAll('.seed-remove')[2].click();
  assert.equal(w.document.getElementById('taste-results').hidden,true);
  assert.equal(w.document.getElementById('taste-submit').disabled,true);
  const replacement=w.document.getElementById('seed-input-2');
  replacement.value='Interstellar';replacement.dispatchEvent(new w.Event('input',{bubbles:true}));
  await until(()=>w.document.querySelector('#seed-input-2 ~ .seed-search-note').textContent.includes('déjà choisi'),'duplicate input feedback');
  assert.equal(w.document.querySelectorAll('#seed-suggestions-2 .seed-suggestion').length,0);
  replacement.value='Arrival';replacement.dispatchEvent(new w.Event('input',{bubbles:true}));
  await until(()=>w.document.querySelectorAll('#seed-suggestions-2 .seed-suggestion').length>0,'replacement input');
  w.document.querySelector('#seed-suggestions-2 .seed-suggestion').click();
  await act(w,()=>w.document.getElementById('taste-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true})));
  await until(()=>w.document.querySelectorAll('.taste-result').length===5&&!w.document.getElementById('taste-submit').disabled,'new seed results');
  const personalDetail=calls;w.document.querySelector('.taste-result').click();
  await until(()=>calls>personalDetail&&!inFlight&&w.document.getElementById('detail-title'),'personalized detail');
  w.document.getElementById('close-detail').click();
  const explorerSaved=w.localStorage.getItem('mauve.discovery.v1');
  const tastesSaved=w.localStorage.getItem('mauve.tastes.v1');
  w.close();w=dom(explorerSaved,'taste',tastesSaved);await ready(w);
  await until(()=>w.document.querySelectorAll('.taste-result').length===5,'restore personalized results');
  assert.equal(w.document.querySelectorAll('.seed-slot.has-seed').length,3);
  w.document.querySelector('#mode-switch [data-mode="explore"]').click();
  assert.equal(chapter(w),'GENRE');
  assert.match(w.document.getElementById('breadcrumbs').textContent,/Film/);
  w.document.querySelector('#mode-switch [data-mode="taste"]').click();
  w.document.getElementById('restart').click();
  assert.equal(w.document.querySelectorAll('.seed-slot.has-seed').length,0);
  assert.equal(w.document.getElementById('taste-results').hidden,true);
  w.document.querySelector('#mode-switch [data-mode="explore"]').click();assert.equal(chapter(w),'GENRE');
  assert.deepEqual(errors,[]);
  assert.ok(!fs.readFileSync('plateforme/web_assets/style.css','utf8').includes('--dx'));
  console.log(JSON.stringify({status:'passed',httpCalls:calls,checks:['nonoverlapping radial layouts at 320 and 1100 px','unique HTML IDs','stationary swipe cards with check and cross','all genres in one view','bow tracks mouse without selection','drag from bow and release on card','cancel in neutral zone','search all choices without another step','one action per criterion','five live results','multiple platforms','resume after reload','back','finish early','detail with four estimates','edit earlier filter','keyboard selection','skip complete film journey','restart during animation','network error and retry','invalid saved state recovery','single candidate automatic final result','fixed top ten providers without refill','top five genre emphasis','slider central 20 percent cancels even after a long drag','new landing and segmented switch','three film autocomplete with keyboard','separate mode state preservation','five explained recommendations excluding seed films','personal detail dialog','personal reload and scoped reset','personal network error and retry','duplicate film prevention','changing seed invalidates old results'],visualQA:false,initialResults:beforeResults},null,2));
  w.close();
})().catch(error=>{console.error(error);process.exitCode=1});
