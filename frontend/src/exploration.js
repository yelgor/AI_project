import {ReplayView, state, map} from './exploration-view.js';

const $=id=>document.getElementById(id);
const num=(x,n=2)=>x.toFixed(n).replace('.',',');
const pct=x=>num(x)+'%';
const labels={
  frontier:'Найближча межа',reactive:'Відступ за RSSI',predictive:'GPR · обхід',
  survey:'Огляд без прогнозу',vantage:'Огляд + GPR'
};
const explanations={
  frontier:'Обирає близьку межу відкритої території. Враховує сигнал тільки в спільному резерві на повернення.',
  reactive:'Повертається на останню надійну позицію після слабкого виміру та виключає відомі слабкі точки.',
  predictive:'Попередня стратегія відкидає клітинки з ризиком від 87%. У разі вичерпання доступних напрямків повертається раніше.',
  survey:'Оцінює невідому площу в межах огляду лідара. Уникає вже виміряних слабких точок. Прогноз на карті показано для аналізу.',
  vantage:'Порівнює, скільки невідомих клітинок можна побачити з кожної позиції, враховує довжину шляху, ризик уздовж нього та в самій точці огляду.'
};
const reasons={
  view:'Обрано точку огляду',frontier:'Рух до межі відомої карти',probe:'Перевірка прогнозу',
  predict:'Рух за прогнозом GPR',avoid:'Обхід ділянки високого ризику',retreat:'Відступ після слабкого виміру',
  home:'Повернення до бази',reserve:'Резерв на повернення',complete:'Обстеження завершено',risk_limit:'Досягнуто межі ризику'
};
const view=new ReplayView($('viewport'));
const viewer=document.querySelector('.viewer');
const datasets=Array.from(document.querySelectorAll('script[data-limit]'));
let data,scene,run,t=0,max=0,playing=false,comparison=false,version=0,previous=0,choices=[];
if(location.protocol==='file:')document.querySelectorAll('nav a').forEach(a=>a.hidden=true);
if(!view.v)$('layer').querySelector('[value=height]').remove();
if(!view.v)for(const id of ['fit','close','top','view'])$(id).hidden=true;
for(const el of datasets.slice().sort((a,b)=>a.dataset.limit-b.dataset.limit))
  $('limit').add(new Option(el.dataset.limit+' с',el.dataset.limit));
for(const [policy,title] of Object.entries(labels))$('method').add(new Option(title,policy));
$('method').value='vantage';

async function load(){
  const request=++version;
  playing=false;
  const record=datasets.find(x=>x.dataset.limit===$('limit').value);
  const bytes=Uint8Array.from(atob(record.textContent.trim()),c=>c.charCodeAt(0));
  const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  const next=await new Response(stream).json();
  if(request!==version)return;
  const wanted=scene?.seed??41;
  data=next;
  $('scene').replaceChildren(...data.scenes.map(s=>new Option('Цех №'+s.seed,s.seed)));
  if(data.scenes.some(s=>s.seed===wanted))$('scene').value=String(wanted);
  $('limits').innerHTML='<div>Час із поверненням<b>'+data.budget+' с</b></div><div>Поріг RSSI<b>'+data.threshold+' dBm</b></div>';
  setScene();
}

function setScene(){
  scene=data.scenes.find(s=>String(s.seed)===$('scene').value);
  view.change(scene);
  $('ctitle').textContent='Цех №'+scene.seed+' · до '+data.weakLimit+' с нижче '+data.threshold+' dBm';
  $('ranking').replaceChildren();$('maps').replaceChildren();$('results').replaceChildren();
  for(const {policy:p,summary:s} of scene.runs) {
    const rank=document.createElement('button');
    rank.className='rank';rank.dataset.policy=p;
    rank.innerHTML='<div>'+labels[p]+'<b>'+pct(s.coverage)+'</b></div><i><span style="width:'+s.coverage+'%"></span></i>';
    const mini=document.createElement('button');
    mini.dataset.policy=p;
    mini.innerHTML=labels[p]+'<canvas></canvas><small></small>';
    mini.onclick=rank.onclick=()=>{$('method').value=p;choose(t)};
    $('ranking').append(rank);$('maps').append(mini);
    const tr=$('results').insertRow();tr.dataset.policy=p;
    for(const value of [labels[p],pct(s.coverage),num(s.elapsed,1),num(s.distance,1),num(s.outage),num(s.longest),s.status==='returned'?'Так':'Ні'])
      tr.insertCell().textContent=value;
  }
  const average=p=>data.scenes.reduce((a,s)=>a+s.runs.find(r=>r.policy===p).summary.coverage,0)/data.scenes.length;
  $('analysis').textContent='Середня відкрита площа за всіма картами ('+data.scenes.length+') за цього ліміту становить '+pct(average('vantage'))+' для огляду з GPR, '+pct(average('survey'))+' для огляду без прогнозу та '+pct(average('predictive'))+' для попереднього GPR. Карти показують поточний час, таблиця — результат після завершення кожного запису.';
  const result=p=>scene.runs.find(r=>r.policy===p).summary;
  const delta=result('vantage').coverage-result('survey').coverage;
  $('difference').textContent='Вплив прогнозу на огляд у цьому цеху '+(delta>0?'+':'')+num(delta)+' в. п. Час слабкого сигналу з прогнозом '+num(result('vantage').outage)+' с, без нього '+num(result('survey').outage)+' с.';
  choose(0);
}

function choose(at){
  run=scene.runs.find(r=>r.policy===$('method').value);
  document.querySelectorAll('[data-policy]').forEach(el=>el.classList.toggle('selected',el.dataset.policy===run.policy));
  $('explain').textContent=explanations[run.policy];
  choices=run.frames.filter(f=>f.alt.length&&f.path.length).map(f=>run.history[f.i][0]);
  $('avoid').disabled=!choices.length;
  $('avoid').title=choices.length?'Перейти до наступного розходження маршрутів':'Для цього методу окремий варіант шляху не записувався';
  max=comparison?Math.max(...scene.runs.map(r=>r.history.at(-1)[0])):run.history.at(-1)[0];
  $('scrub').max=max;
  seek(at);
}

function tab(compare){
  comparison=compare;viewer.hidden=compare;$('comparison').hidden=!compare;
  $('mission').classList.toggle('active',!compare);$('compare').classList.toggle('active',compare);
  choose(t);
}

function chart(){
  const canvas=$('chart'),w=canvas.width=2*Math.max(200,canvas.clientWidth),h=canvas.height=160;
  const ctx=canvas.getContext('2d');
  const y=v=>10+Math.max(0,Math.min(120,(-15-v)*1.15));
  const x=sec=>100+(w-125)*sec/(max||1);
  ctx.font='21px system-ui';ctx.fillStyle='#637b60';
  ctx.fillText('dBm',6,21);
  for(const v of [-40,data.threshold,-110]){
    ctx.strokeStyle=v===data.threshold?'#c16a42':'#dee7db';
    ctx.setLineDash(v===data.threshold?[9,8]:[]);
    ctx.beginPath();ctx.moveTo(x(0),y(v));ctx.lineTo(x(max),y(v));ctx.stroke();
    ctx.fillText(String(v),9,y(v)+5);
  }
  ctx.setLineDash([]);ctx.strokeStyle='#225f4e';ctx.lineWidth=3;ctx.beginPath();
  for(const [time,,db] of run.history){
    if(time>t+.0001)break;
    ctx.lineTo(x(time),y(db));
  }
  ctx.stroke();
  ctx.fillStyle='#cb723d';ctx.fillRect(x(t)-1,1,3,h-26);
  ctx.fillStyle='#637b60';ctx.textAlign='center';
  for(let k=0;k<=4;k++)ctx.fillText(Math.round(k*max/4)+' с',Math.min(w-32,x(k*max/4)),h-3);
}

function legend(){
  const layer=$('layer').value;
  $('view').classList.toggle('active',layer==='height');
  $('walls').disabled=layer==='truth';
  const [lo,hi]=layer==='risk'?['0%','100%']:layer==='std'?['5 dB','17 dB']:['−35','−105 dBm'];
  $('legend').innerHTML=(layer==='free'?'':$('layer').selectedOptions[0].text+'<i></i><div>'+lo+'<span>'+hi+'</span></div>')+
    '<p><b>━</b> Пройдений шлях</p><p><b style="color:#d46921">━</b> План руху</p><p><b style="color:#7145aa">┅</b> <span id="alt-label">Базовий варіант</span></p><section id="plan" hidden></section>';
}

function draw(){
  const s=state(run,t),{f,h,ended}=s;
  const options=!ended&&f.options;
  $('alt-label').textContent=run.policy==='vantage'?'Огляд без прогнозу':'Найближча межа';
  $('alt-label').parentElement.hidden=ended||!f.alt.length;
  $('plan').hidden=!options;
  if(options){
    $('plan').innerHTML='<strong>Оцінка перед рухом</strong><div>GPR<b>Огляд · ризик</b></div>'+
      options.map((choice,i)=>'<div><b class="route-'+i+'">'+(i?'Вимк.':'Увімк.')+'</b><span>'+choice.gain+' кл. · '+choice.peak+'%</span></div>').join('');
  }
  $('scrub').value=t;$('clock').textContent=num(t,1)+' / '+num(max,1)+' с';
  $('play').textContent=playing?'Пауза':t>=max?'Повторити місію':t?'Продовжити':'Відтворити місію';
  $('area').textContent=pct(h[5]);$('db').textContent=num(h[2],1);
  $('db').style.color=h[2]<data.threshold?'#b64e31':'';
  $('weak').textContent=num(h[4],1)+' / '+data.weakLimit+' с';$('dist').textContent=num(h[3],1)+' м';
  const phase=ended?3:f.reason==='retreat'?1:['reserve','home','risk_limit','complete'].includes(f.reason)?2:0;
  [...$('phase-track').children].forEach((node,i)=>node.classList.toggle('active',i===phase));
  const returned=run.summary.status==='returned';
  $('msg').textContent=labels[run.policy]+' · '+(ended?(returned?'Husky на базі':'Місію зупинено'):(reasons[f.reason]||f.reason));
  $('note').textContent=ended?'Відкрито '+pct(h[5])+' вільної площі. Найдовший слабкий сигнал тривав '+num(run.summary.longest)+' с.':
    f.reason==='retreat'?'RSSI впав нижче порога. Husky повертається до останньої точки зі стійким сигналом.':
    f.reason==='reserve'?'Наступний крок міг вичерпати резерв. Husky повертається вже виміряним шляхом.':
    options?'З GPR очікуємо побачити '+options[0].gain+' нових клітинок, піковий ризик уздовж шляху '+options[0].peak+'%. Для огляду без прогнозу — '+options[1].gain+' клітинок і '+options[1].peak+'%.':
    f.alt.length?'Помаранчевий шлях веде до обраної цілі. Фіолетовий показує, куди вела б стратегія найближчої межі.':
    explanations[run.policy];
  if(comparison) {
    [...$('maps').children].forEach((node,i)=>{
      const r=scene.runs[i],a=state(r,t);
      const key=[scene.seed,r.policy,data.weakLimit,a.i].join('/');
      if(node.dataset.key===key)return;
      node.dataset.key=key;
      map(node.querySelector('canvas'),scene,r,a,'free',true);
      node.querySelector('small').textContent=pct(a.h[5])+' · '+(a.ended&&r.summary.status==='returned'?'на базі':num(a.h[4],1)+' с нижче порога');
    });
  } else {
    const layer=$('layer').value;
    $('source').textContent='ЗАПИС · ЦЕХ '+scene.seed+' · '+(layer==='truth'?'ЕТАЛОН ДЛЯ ГЛЯДАЧА':$('walls').checked?'УСІ СТІНИ ДЛЯ ГЛЯДАЧА':'ВИДИМА КАРТА')+(!view.v?' · 2D':'');
    view.render(run,s,t,layer,$('walls').checked);
  }
  chart();
}

function seek(at){
  playing=false;t=Math.min(max,Math.max(0,at));draw();
}
function tick(ts){
  if(!playing)return;
  t=Math.min(max,t+Math.min(.25,(ts-previous)/1000)*parseInt($('speed').value));
  previous=ts;if(t>=max)playing=false;
  draw();if(playing)requestAnimationFrame(tick);
}
$('play').onclick=()=>{
  if(playing)return seek(t);
  if(t>=max)t=0;
  playing=true;previous=performance.now();requestAnimationFrame(tick);
};
$('zero').onclick=()=>seek(0);$('end').onclick=()=>seek(max);
$('scrub').oninput=e=>seek(+e.target.value);
$('scene').onchange=setScene;
$('method').onchange=()=>choose(t);
$('layer').onchange=()=>{legend();draw()};
$('walls').onchange=draw;
$('limit').onchange=()=>load().catch(failed);
$('mission').onclick=()=>tab(false);$('compare').onclick=()=>tab(true);
$('avoid').onclick=()=>{
  if(comparison)tab(false);
  seek(choices.find(at=>at>t+.002)??choices[0]);
};
for(const id of ['fit','close','top'])$(id).onclick=()=>view.camera(id);
$('view').onclick=()=>{
  $('layer').value=$('layer').value==='height'?'risk':'height';
  $('layer').onchange();
};
$('full').onclick=()=>document.fullscreenElement?document.exitFullscreen():viewer.requestFullscreen();
document.onfullscreenchange=()=>{$('full').textContent=document.fullscreenElement?'Вийти з повного екрана':'На весь екран'};
const toolbar=document.querySelector('.view-toolbar');
new ResizeObserver(()=>{
  $('legend').style.top=$('source').style.top=toolbar.offsetHeight+24+'px';
  if(run)chart();
}).observe(toolbar);
function failed(error){
  $('source').textContent='Помилка завантаження запису · '+error.message;console.error(error);
}
$('limit').value=datasets[0].dataset.limit;
legend();
load().then(()=>{
  if(scene.seed===41&&data.weakLimit===20)seek(choices.find(at=>at>=84)??0);
}).catch(failed);
