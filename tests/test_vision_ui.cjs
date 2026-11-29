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
  let frameRequests=[], frameQueue=[], frameActive=0, maxFrameActive=0;
  const item={id:'movie:27205',titre:'Inception',annee:2010,type:'film',poster_url:null};
  const response=data=>({ok:true,json:async()=>data});
  w.fetch=async(url,options)=> {
    if(url==='/api/identify') {
      if(holdScene) return new Promise(resolve=>{releaseScene=()=>resolve(response({notice:'Résultat ancien',matches:[]}));});
      if(sceneFailure) return {ok:false,json:async()=>({error:'Modèle indisponible'})};
      return response({notice:'Quatre groupes uniquement',matches:[{movie:'inception',score:.9,items:[item],notice:null}]});
    }
    if(url==='/api/emotion') return response({emotion:'sad'});
    if(url==='/api/analyze-frame') {
      frameRequests.push(JSON.parse(options.body)); frameActive++; maxFrameActive=Math.max(maxFrameActive,frameActive);
      return new Promise(resolve=>frameQueue.push(data=>{frameActive--;resolve(data.error?{ok:false,json:async()=>data}:response(data));}));
    }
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
  // A controlled camera and delayed API replies verify real server-driven progress.
  // No physical camera is opened by this test.
  Object.defineProperties($('camera-video'), {
    videoWidth:{configurable:true,value:640}, videoHeight:{configurable:true,value:480},
    readyState:{configurable:true,value:4}
  });
  w.HTMLCanvasElement.prototype.getContext=()=>({drawImage(){}});
  w.HTMLCanvasElement.prototype.toDataURL=()=> 'data:image/jpeg;base64,eA==';
  async function camera() {
    cameraResolve=null; $('camera-start').click(); await until(()=>cameraResolve);
    cameraResolve({getTracks:()=>[{stop:()=>stops++}]}); await until(()=>!$('camera-capture').hidden);
    $('camera-capture').click(); await until(()=>frameQueue.length);
  }
  const reply=(count,status='collecting',extra={})=>frameQueue.shift()({session_id:'a'.repeat(32),cible:15,captures_valides:count,status,emo_instantanee:'happy',...extra});
  await camera();
  assert.equal($('frame-progress').hidden,false);
  assert.equal($('frame-track').getAttribute('aria-valuenow'),'0','A pending request must not advance progress');
  assert.equal($('frame-track').children.length,15);
  assert.equal($('camera-capture').disabled,true);
  assert.equal(frameRequests.at(-1).reset,true);
  reply(0,'no_face'); await until(()=>$('frame-progress').dataset.state==='waiting');
  assert.equal($('frame-track').getAttribute('aria-valuenow'),'0');
  assert.match($('frame-status').textContent,/Aucun visage/);
  await until(()=>frameQueue.length);
  assert.equal(frameRequests.at(-1).session_id,'a'.repeat(32));
  assert.equal(frameRequests.at(-1).reset,false);
  for(let count=1;count<=15;count++) {
    reply(count,count===15?'done':'collecting',count===15?{emotion:'happy',films:[item]}:{});
    await until(()=>$('frame-track').getAttribute('aria-valuenow')===String(count));
    assert.equal($('frame-track').querySelectorAll('.is-complete').length,count);
    if(count<15) await until(()=>frameQueue.length);
  }
  await until(()=>$('camera-stage').hidden);
  assert.equal(maxFrameActive,1,'Frames must be processed sequentially');
  assert.equal($('frame-progress').dataset.state,'done');
  assert.equal($('mood-choice').value,'happy');
  assert.match($('mood-status').textContent,/Confirme ton humeur/);
  assert.equal($('mood-results').children.length,0,'Recommendations still require confirmation');
  assert.equal($('face-preview').hidden,false);
  assert.equal($('face-file').disabled,false);
  // Leaving the mode must discard a late result and release the camera.
  await camera(); const releaseLate=frameQueue.shift(); const stopsBefore=stops;
  choose('image'); releaseLate({session_id:'b'.repeat(32),cible:15,captures_valides:15,status:'done',emotion:'sad'});
  await pause(); assert.equal(stops,stopsBefore+1); assert.equal($('frame-progress').hidden,true);
  assert.equal($('mood-choice').value,'happy'); assert.equal(frameQueue.length,0);
  // Stopping manually leaves the actual partial count visible and allows retry.
  choose('mood'); await camera(); reply(1); await until(()=>frameQueue.length);
  const releaseStopped=frameQueue.shift(); $('camera-stop').click();
  releaseStopped({session_id:'a'.repeat(32),cible:15,captures_valides:2,status:'collecting'});
  await pause(); assert.equal($('frame-track').getAttribute('aria-valuenow'),'1');
  assert.equal($('frame-progress').dataset.state,'stopped');
  assert.match($('frame-status').textContent,/interrompue/);
  assert.equal($('camera-start').disabled,false);
  // Server errors stop capture and restore controls without inventing progress.
  await camera(); frameQueue.shift()({error:'Modèle indisponible'});
  await until(()=>!$('mood-error').hidden);
  assert.equal($('frame-track').getAttribute('aria-valuenow'),'0');
  assert.equal($('camera-stage').hidden,true); assert.equal($('face-file').disabled,false);
  $('restart').click(); assert.equal($('frame-progress').hidden,true);
  await until(()=>$('choice-stage').getAttribute('aria-busy')==='false');
  assert.deepEqual(errors,[]);dom.window.close();
  process.stdout.write(JSON.stringify({status:'passed',checks:['four modes','image results','model error and retry control','stale result cancellation','emotion suggestion confirmation','real mood API results','late camera permission cleanup','15 server-confirmed animated steps','no-face pause','one frame request at a time','scan result confirmation','scan cancellation and late results','manual stop and retry','scan error cleanup','reset']},null,2)+'\n');
})().catch(e=>{process.stderr.write(e.stack+'\n');process.exitCode=1;});
