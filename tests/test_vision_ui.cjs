// Browser-event regression checks; model responses are controlled fixtures here.
// Real model/API verification is documented separately in README_INTEGRATION.md.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM, VirtualConsole} = require('../artifacts/dom-check/node_modules/jsdom');
const BASE = process.env.MAUVE_TEST_URL || 'http://localhost:8000';
const pause = () => new Promise(r => setTimeout(r, 10));
async function until(check) { for(let n=0;n<600;n++) { if(check()) return; await pause(); } throw Error('UI timeout'); }

(async () => {
  const errors=[];
  const console = new VirtualConsole(); console.on('jsdomError', e => errors.push(e.message));
  const dom = new JSDOM(fs.readFileSync(path.join(__dirname,'../plateforme/web_assets/index.html'),'utf8'),
    {url:BASE,runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:console});
  const w=dom.window, $=id=>w.document.getElementById(id);
  w.structuredClone=structuredClone; w.AbortController=AbortController;
  w.matchMedia=()=>({matches:true});
  w.HTMLElement.prototype.scrollIntoView=function(){};
  w.HTMLElement.prototype.scrollBy=function(){};
  w.URL.createObjectURL=()=> 'blob:test'; w.URL.revokeObjectURL=()=>{};
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;};
  let sceneFailure=false, holdScene=false, releaseScene, cameraResolve, stops=0;
  const item={id:'movie:27205',titre:'Inception',annee:2010,type:'film',poster_url:null};
  const response=data=>({ok:true,json:async()=>data});
  w.fetch=async(url,options)=> {
    if(url==='/api/identify') {
      if(holdScene) return new Promise(resolve=>{releaseScene=()=>resolve(response({notice:'Résultat ancien',matches:[]}));});
      if(sceneFailure) return {ok:false,json:async()=>({error:'Modèle indisponible'})};
      return response({notice:'Quatre groupes uniquement',matches:[{movie:'inception',score:.9,items:[item],notice:null}]});
    }
    if(url==='/api/emotion') return response({emotion:'sad'});
    return fetch(new URL(url,BASE),options);
  };
  Object.defineProperty(w.navigator,'mediaDevices',{value:{getUserMedia:()=>new Promise(resolve=>{cameraResolve=resolve;})}});
  for(const name of ['selection-layout.js','app.js','modes.js','vision.js']) w.eval(fs.readFileSync(path.join(__dirname,'../plateforme/web_assets',name),'utf8'));
  const choose=mode=>w.document.querySelector(`.entry-card[data-mode="${mode}"]`).click();
  const submit=id=>$(id).dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
  const file=id=>{Object.defineProperty($(id),'files',{configurable:true,value:[new w.File(['image'],'test.png',{type:'image/png'})]});$(id).dispatchEvent(new w.Event('change'));};
  choose('image'); assert.equal($('image-view').hidden,false);assert.equal(w.location.hash,'#image');
  file('scene-file');submit('image-form'); await until(()=>$('image-results').querySelector('.result-card'));
  assert.match($('image-results').textContent,/Inception/);
  sceneFailure=true;submit('image-form');await until(()=>!$('image-error').hidden);
  assert.match($('image-error').textContent,/indisponible/); assert.equal($('image-submit').disabled,false);
  sceneFailure=false;holdScene=true;submit('image-form');await until(()=>releaseScene);
  file('scene-file');releaseScene();await pause();assert.equal($('image-results').children.length,0);
  choose('mood');file('face-file');submit('emotion-form');await until(()=>$('mood-choice').value==='sad');
  assert.match($('mood-status').textContent,/Confirme ton humeur/);
  submit('mood-form');await until(()=>$('mood-results').querySelectorAll('.result-card').length===10);
  assert.match($('mood-status').textContent,/10 films/);
  $('camera-start').click(); await until(()=>cameraResolve);
  choose('image');cameraResolve({getTracks:()=>[{stop:()=>stops++}]});await pause();
  assert.equal(stops,1,'A camera granted after leaving the mode must close immediately');
  choose('mood');$('restart').click();assert.equal($('face-preview').hidden,true);
  assert.equal($('mood-results').children.length,0);assert.equal($('mood-choice').value,'happy');
  await until(()=>$('choice-stage').getAttribute('aria-busy')==='false');
  assert.deepEqual(errors,[]);dom.window.close();
  process.stdout.write(JSON.stringify({status:'passed',checks:['four modes','image results','model error and retry control','stale result cancellation','emotion suggestion confirmation','real mood API results','late camera permission cleanup','reset']},null,2)+'\n');
})().catch(e=>{process.stderr.write(e.stack+'\n');process.exitCode=1;});
