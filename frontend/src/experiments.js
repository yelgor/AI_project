import {MissionView} from './mission-view.js';
import {HeightCanvas} from './height-canvas.js';
import './style.css';
import './experiments.css';

const $=id=>document.getElementById(id);
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const campaignModes={starting:'Підготовка',running:'Виконується',finishing:'Збереження і зупинка',completed:'Завершено',failed:'Помилка',cancelled:'Зупинено',interrupted:'Перервано'};
const reasons={'Coverage-aware waypoint selected':'Проміжну ціль обрано за доступними радіопоказами та перевірено Nav2.','RSSI restored; replan the original mission waypoint':'Зв’язок відновлено; плануємо продовження початкової місії.','Original mission goal reached':'Кінцевої цілі місії досягнуто.','Stopped verification timed out; return conservatively':'Сигнал не відновився стабільно за час перевірки. Повертаємось до безпечної точки.','First weak raw RSSI: brake before confirming loss':'Перший слабкий показ: рух зупиняється. Перевіряємо, чи падіння тримається заданий час.','Weak RSSI confirmed while braking':'Втрату підтверджено. Чекаємо виміряної зупинки Husky перед поверненням.','Short RSSI dip cleared; resume outbound motion':'Сигнал стабільно відновився під час перевірки; продовжуємо маршрут.','RSSI proxy stable above q_safe':'Сигнал стабільно перевищує встановлений поріг. Робот зупинений.','RSSI below configured threshold':'Сигнал нижчий за поріг протягом заданого часу.','Select reachable recovery target':'Nav2 виконує повернення до обраної досяжної точки.','Autonomous preconfigured survey waypoint':'Husky рухається до наступної точки маршруту.','Paired replay: identical pre-degradation observation history':'Повернення зі спільної контрольної точки радіотіні.','Experiment timeout':'Час експерименту вичерпано. Робот зупинений.','No reachable safe target under the selected method':'Метод не знайшов досяжної цілі з достатнім сигналом. Робот зупинений.'};
const modes={MISSION_COMPLETE:'Кінцеву ціль місії досягнуто',TELEOP:'Ручний рух і збір вимірювань',SURVEY:'Рух за маршрутом',LINK_SUSPECT:'Слабкий сигнал · гальмування й перевірка',LINK_DEGRADED:'Підготовка повернення · очікування зупинки',RECOVERY:'Автономне повернення',RECOVERED_WAIT:'Зв’язок відновлено · робот зупинений',FAILED:'Експеримент завершено з помилкою',CANCELLED:'Зупинено оператором',INTERRUPTED:'Запуск перервано'};
document.querySelector('#app').innerHTML=`<header><div class="brand">RADIO<span> LAB</span></div><div class="sub">HUSKY · ВІДНОВЛЕННЯ ЗВ’ЯЗКУ</div><nav><button data-tab="live" class="active">Місія</button><button data-tab="batch">Серія експериментів</button><button data-tab="replay">Записи</button><a href="/experiments.html?mode=screen" id="dynamic-lab">Динаміка RSSI та RC</a><a href="/inspection.html">Інспекція</a><a href="/exploration.html">Розвідка цеху ↗</a><a href="/research.html">Модель і перевірки ↗</a><a href="/">Конструктор світу ↗</a></nav></header>
<div class="lab-layout"><aside class="mission-panel">
<section id="live-panel"><p class="eyebrow">Сценарій</p><h2>За перешкоду — і назад</h2><p class="hint">Tx залишається на базі. Приймач Rx закріплений на Husky. Після втрати сигналу робот сам шукає шлях відновлення.</p>
<label>Середовище<select id="mission-select"></select></label><label>Як рухатися<select id="drive-mode"><option value="auto">Автоматичний проїзд за перешкоду</option><option value="manual">Я керую Husky · WASD</option></select></label>
<div class="row"><label>Метод<select id="method"><option>B0</option><option>B1</option><option>IDW</option><option>GPR-zero</option><option selected>GPR-pathloss</option></select></label><label>β<input id="beta" type="number" value="1" min="0" max="5" step=".5"></label></div>
<label>Реакція на сигнал<select id="response-profile"><option value="responsive" selected>Швидка · гальмувати при першому падінні</option><option value="benchmark">Порівняльна · до контрольної радіотіні</option></select></label><p id="response-hint" class="hint">Покази кожні 0.25 s; перший слабкий показ зупиняє рух, 0.5 s підтверджує втрату.</p><button id="start-mission" class="primary launch">▶ Запустити місію</button><button id="stop-mission" class="launch danger">■ Зупинити рух і експеримент</button>
<p id="startup" class="hint">Одна кнопка готує світ, Gazebo, навігацію й запис.</p>
<details><summary>Налаштування експерименту</summary><label>Поріг відновлення RSSI, dBm<input id="threshold" type="number" value="-47"></label><label>Час підтвердження втрати, s<input id="degraded" type="number" value="0.5" min="0" step=".25"></label><label>Стабільний зв’язок, s<input id="stable" type="number" value="1" min=".1"></label><label>Шум моделі GPR, dB<select id="model-noise"><option value="2">2 · baseline серія</option><option value="8">8 · підібрано на validation</option></select></label><label><input id="save-cir" type="checkbox"> Зберігати повний CIR</label><p class="hint">Без CIR зберігаються точні RSSI/SNR, число шляхів, поза й рішення. Обчислення Sionna не підміняються інтерполяцією.</p></details>
<div class="drive"><span></span><button data-drive="forward">↑</button><span></span><button data-drive="left">↶</button><button id="brake">■</button><button data-drive="right">↷</button><span></span><button data-drive="back">↓</button></div><p class="hint">У ручному режимі утримуй WASD / стрілки. Space — аварійна зупинка.</p>
<details><summary>Відкрити вікно Gazebo</summary><p class="hint">Фізику обчислює Gazebo. Тут показані його world pose й joint states. Для штатного desktop-клієнта на Linux:</p><code>bash scripts/gazebo_gui.sh</code></details></section>
<section id="batch-panel" hidden><p class="eyebrow">Датасет</p><h2>Серія реальних проїздів</h2><p class="hint">Кожен епізод виконується в Gazebo. Воркери ізольовані ROS domain / Gazebo partition. Повторні проїзди використовують уже завантажений світ.</p><div class="row"><label>Епізодів<input id="runs" type="number" value="100" min="1" max="10000"></label><label>Воркерів<select id="workers"><option>1</option><option selected>2</option><option>3</option><option>4</option></select></label></div><label>Методи<select id="batch-method"><option value="qualified" selected>B0 / B1 / IDW / GPR-pathloss · β 0 та 1</option><option value="B1">B1 · контрольна серія</option><option value="all">Усі, включно з діагностичним GPR-zero</option><option value="GPR-pathloss">GPR-pathloss · β 0 та 1</option></select></label><label>Протокол<select id="batch-protocol"><option value="full">Повні місії: рух → радіотінь → повернення</option><option value="paired">Парні повернення з однакової радіотіні</option></select></label><p class="hint">Парний протокол спочатку збирає історію до втрати для кожної сцени. Далі кожне повернення з цього стану виконується в Gazebo.</p><button id="start-batch" class="primary launch">▶ Запустити серію</button><button id="cancel-batch" class="launch">Зупинити серію</button><progress id="batch-progress" max="100" value="0"></progress><p id="batch-summary">Серію ще не запущено</p><label>Спостерігати за воркером<select id="watch-worker"><option value="">Основна місія</option><option value="0">Воркер 1</option><option value="1">Воркер 2</option><option value="2">Воркер 3</option><option value="3">Воркер 4</option></select></label><div id="worker-summary"></div><div id="batch-download"></div><p class="hint">П’ять сімейств сцен × два Tx. Звіти містять усі невдачі, час підготовки, траєкторії та RSSI. Незавершену серію можна продовжити нижче.</p><label>Перервана серія<input id="resume-id" placeholder="ID серії зі звіту або термінала"></label><button id="resume-batch">Продовжити серію</button><div id="quality-summary"></div></section>
<section id="replay-panel" hidden><p class="eyebrow">Відтворення</p><h2>Записи з Gazebo</h2><p class="hint">Це окремий режим перегляду. Відкриття запису не запускає робот і не змінює живу місію.</p><button id="refresh-runs">Оновити список</button><label>Пошук записів<input id="run-filter" placeholder="Сцена, метод або ID"></label><label>Еталонна карта після експерименту<select id="reference-select"><option value="">Прихована</option></select></label><p class="hint">Окрема Sionna grid для оцінки. Доступна лише у replay; робот її не використовує.</p><div id="selected-record"></div><div id="runs-list"></div></section>
</aside><main class="mission-main"><div class="viewer"><div id="viewport"></div><div class="view-toolbar"><button id="fit">Весь світ</button><button id="robot-close">Husky крупно</button><button id="top">Зверху</button><button id="map-fullscreen">На весь екран</button><button id="map-stop">■ Стоп</button><button id="surface-toggle">3D карта сигналу</button><label><input id="transparent" type="checkbox" checked> Прозорі перешкоди</label><select id="layer"><option value="observations">Вимірювання RSSI</option><option value="mean">Прогноз карти · плоско</option><option value="height" selected>3D висоти RSSI · прогноз</option><option value="std">Невизначеність GPR</option><option value="lower">μ − βσ</option><option value="reference" disabled>Еталон · плоско</option><option value="reference-height" disabled>3D висоти RSSI · еталон</option></select><label id="surface-scale-control" hidden>Висота графіка<select id="surface-scale"><option value="5">Низька</option><option value="10" selected>Збільшена</option><option value="16">Максимальна</option></select></label><label id="surface-sensitivity-control">Чутливість<select id="surface-sensitivity"><option value="80">Повна шкала</option><option value="40" selected>Посилена · ±20 dB</option><option value="20">Висока · ±10 dB</option></select></label></div><div id="signal-height-legend" hidden><b>RSSI → висота</b><div><span id="surface-high">−27 dBm · вище</span><i></i><span id="surface-low">−67 dBm · нижче</span></div></div><a id="preview-run" class="source-badge" hidden></a><div id="source-badge" class="source-badge">Підготовлений сценарій</div><div id="map-scale" class="map-scale">Червоний: −100 dBm · Зелений: −20 dBm</div><div class="hud"><div><small>Приймач на Husky</small><strong id="rssi">—</strong><span> dBm</span></div><div><small>Лінія до Tx</small><strong id="visibility">—</strong></div><div><small>Дані</small><strong id="samples">0</strong><span> вимірювань</span></div></div><div id="preparing" class="preparing" hidden>Готуємо симуляцію…</div></div>
<div class="experiment-status"><div id="phase-track"><span data-phase="drive">1 · Рух</span><span data-phase="loss">2 · Втрата</span><span data-phase="return">3 · Повернення</span><span data-phase="done">4 · Відновлено</span></div><h2 id="mode">Оберіть сценарій і запустіть місію</h2><p id="explanation">Колірні точки — отримані вимірювання. Помаранчевий маршрут — план Nav2.</p><div class="replay-controls" id="replay-controls" hidden><button id="play">▶ Відтворити</button><button id="replay-reset">З початку</button><input id="timeline" type="range" min="0" max="1" step="any"><span id="replay-time">0 s</span></div><p id="link-status" class="hint"></p><canvas id="chart" aria-label="RSSI у часі"></canvas><details><summary>Рішення, метрики й технічні дані</summary><pre id="details"></pre></details></div><div id="message" role="status"></div></main></div>`;
const canRender3D=!!document.createElement('canvas').getContext('webgl2');
const view=canRender3D?new MissionView($('viewport')):new HeightCanvas($('viewport'));
if(view.software)$('robot-close').hidden=true;
let example=null;
async function prepareExample(){
 const {examples}=await api('/api/research');
 const {cohort,experiment_id}=examples.gpr_demo;
 const archive=await api('/api/research/runs/'+encodeURIComponent(cohort)+'/'+encodeURIComponent(experiment_id));
 const map=archive.timeline.findLast(row=>row.kind==='map'&&row.cells.length);
 if(!map)return;
 // This object is only for an explicitly labelled example on the idle page.
 // Never add its readings to atTime(), a live session, or the experiment archive.
 const observations=archive.timeline.filter(row=>row.kind==='observation'&&row.sequence<=map.sequence).map(row=>row.measurement);
 example={map,observations,scenario:archive.scenario,config:archive.manifest.config};
 $('preview-run').href='/experiments.html?'+new URLSearchParams({evidence:cohort,run:experiment_id,layer:'height'});
 $('preview-run').textContent='Відкрити цей запис Gazebo';
 if(preview&&tab==='live')render();
}
function isMatchingExample(scene){
 return example&&scene.name===example.scenario.name&&
   ['objects','tx','rx'].every(k=>JSON.stringify(scene[k])===JSON.stringify(example.scenario[k]));
}
new ResizeObserver(([entry])=>{$('source-badge').style.top=$('preview-run').style.top=(entry.contentRect.height+26)+'px';$('signal-height-legend').style.top=(entry.contentRect.height+61)+'px';}).observe(document.querySelector('.view-toolbar'));
let referenceRows=null,referenceStep=1,archiveRuns=[],customPreparing=false,customCancelled=false;
let tab='live',state=null,spec=null,record=null,recordId=null,timeValue=0,playing=false,preview=true,polling=false,busy=false,campaign=null,assetsLoading=false,lastArchiveRefresh=0,requestGeneration=0,recordSource=null;
async function api(path,data){const response=await fetch(path,{method:data===undefined?'GET':'POST',headers:{'Content-Type':'application/json'},body:data===undefined?undefined:JSON.stringify(data)});const result=await response.json();if(!response.ok)throw Error(result.error||response.statusText);return result;}
function message(text,error=false){$('message').textContent=text;$('message').className=error?'error':'';}
async function action(fn){if(busy)return;busy=true;try{await fn();}catch(error){message(error.message,true);}finally{busy=false;}}
function chooseTab(value){held.clear();requestGeneration++;recordSource=null;$('selected-record').innerHTML='';referenceRows=null;referenceAvailable(false);tab=value;playing=false;for(const t of ['live','batch','replay'])$(t+'-panel').hidden=value!==t;document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===value));$('replay-controls').hidden=value!=='replay';if(value==='replay'){preview=false;record=null;recordId=null;$('source-badge').textContent='ЗАПИС · оберіть запуск';$('mode').textContent='Оберіть запис';refreshRuns().catch(e=>message(e.message,true));}else{record=null;recordId=null;preview=value==='live'&&!state?.experiment&&state?.robot_status!=='running';poll().catch(e=>message(e.message,true));}}
for(const button of document.querySelectorAll('[data-tab]'))button.onclick=()=>chooseTab(button.dataset.tab);
$('fit').onclick=()=>view.fit();$('top').onclick=()=>view.fit(true);$('robot-close').onclick=()=>{view.orbit.target.copy(view.robot.position);view.camera.position.copy(view.robot.position).add({x:3,y:-4,z:2.8});view.orbit.update();};
$('transparent').onchange=()=>view.setTransparent($('transparent').checked);$('layer').onchange=render;
$('surface-toggle').onclick=()=>{$('layer').value=$('layer').value==='reference-height'?'reference':$('layer').value==='height'?'mean':referenceRows&&$('layer').value==='reference'?'reference-height':'height';render();if($('layer').value.endsWith('height'))view.fit();};
$('surface-sensitivity').onchange=()=>{render();view.fit();};
$('map-fullscreen').onclick=()=>action(async()=>{if(document.fullscreenElement)await document.exitFullscreen();else await document.querySelector('.viewer').requestFullscreen();});
document.addEventListener('fullscreenchange',()=>{$('map-fullscreen').textContent=document.fullscreenElement?'Згорнути':'На весь екран';});
$('surface-scale').onchange=()=>{view.surfaceAmplitude=Number($('surface-scale').value);render();view.fit();};
$('method').onchange=()=>{$('beta').disabled=!$('method').value.startsWith('GPR');if($('beta').disabled)$('beta').value=0;};$('method').onchange();
$('mission-select').onchange=()=>action(async()=>{if($('mission-select').value==='current'){const latest=await api('/api/state');spec={id:'current',scene:structuredClone(latest.scenario),config:{}};$('drive-mode').value='manual';}else spec=await api('/api/missions/'+$('mission-select').value);if(!state?.robot_pose){preview=true;view.setScene(spec.scene);}render();});
function responseConfig(){return $('response-profile').value==='responsive'?{loss_policy:'responsive',monitor_window_s:.5,stale_s:1.5,hysteresis_db:1,max_sample_travel_m:.5,require_shadow_loss:false}:{loss_policy:'anchor',monitor_window_s:2,stale_s:8,hysteresis_db:1};}
$('response-profile').onchange=()=>{$('degraded').value=$('response-profile').value==='responsive'?.5:1;$('response-hint').textContent=$('response-profile').value==='responsive'?'Покази 0.25 s; перший слабкий показ гальмує. Повернення після 0.5 s підтвердження й фактичної зупинки.':'Покази 0.5 s, фільтр 2 s; втрата 1 s та досягнення контрольної радіотіні. Для порівняння зі старими серіями.';};
$('start-mission').onclick=()=>action(async()=>{$('start-mission').disabled=true;if($('mission-select').value==='current'){await startCurrentScene();return;}preview=false;record=null;recordId=null;render();$('start-mission').disabled=true;await api('/api/mission/start',{mission:$('mission-select').value,manual:$('drive-mode').value==='manual',response_profile:$('response-profile').value,config:{...responseConfig(),method:$('method').value,beta:Number($('beta').value),q_safe_dbm:Number($('threshold').value),degraded_s:Number($('degraded').value),stable_s:Number($('stable').value),save_cir:$('save-cir').checked,noise_db:Number($('model-noise').value)}});preview=false;record=null;recordId=null;message('Готуємо світ і Husky. Повторно натискати запуск не потрібно.');await poll();});
async function startCurrentScene(){
 customPreparing=true;customCancelled=false;preview=false;render();
 try{
  const latest=await api('/api/state'),scene=structuredClone(latest.scenario);scene.rx.mode='husky';if($('response-profile').value==='responsive')scene.radio.period_s=.25;
  await api('/api/session/prepare',{scene,reuse:true});
  const deadline=Date.now()+90000;let ready=false;
  while(Date.now()<deadline){if(customCancelled)throw Error('Запуск зупинено');state=await api('/api/state');render();if(state.error)throw Error(state.error);if(state.robot_status==='running'&&state.navigation.ready&&state.measurement){ready=true;break;}await new Promise(resolve=>setTimeout(resolve,250));}
  if(!ready)throw Error('Gazebo/Nav2 не підготувався. Перевірте логи.');if(customCancelled)throw Error('Запуск зупинено');
  const floor=scene.objects.filter(o=>o.center[2]+o.size[2]/2<=.01).sort((a,b)=>b.size[0]*b.size[1]-a.size[0]*a.size[1])[0];
  let bounds=[-10,-10,10,10],step=1.5;
  if(floor){const c=Math.abs(Math.cos(floor.yaw_rad)),t=Math.abs(Math.sin(floor.yaw_rad)),w=Math.min(84,c*floor.size[0]+t*floor.size[1]),h=Math.min(84,t*floor.size[0]+c*floor.size[1]);bounds=[floor.center[0]-w/2,floor.center[1]-h/2,floor.center[0]+w/2,floor.center[1]+h/2];step=Math.max(1.5,Math.min(3,Math.ceil(Math.max(w,h)/28*10)/10));}
  await api('/api/experiments/start',{...responseConfig(),method:$('method').value,beta:Number($('beta').value),q_safe_dbm:Number($('threshold').value),degraded_s:Number($('degraded').value),stable_s:Number($('stable').value),noise_db:Number($('model-noise').value),save_cir:$('save-cir').checked,route:[],shadow_goal:null,require_shadow_loss:false,label:scene.name+'-manual',bounds,grid_step_m:step});
  if(customCancelled)await api('/api/mission/stop',{});else message('Власна сцена готова. Керуйте Husky: WASD. При стійкому падінні RSSI увімкнеться автономне повернення.');
  record=null;recordId=null;
 }finally{customPreparing=false;await poll();}
}
async function stopMotion(){customCancelled=true;held.clear();if(tab==='batch')await api('/api/campaign/stop',{});await api('/api/mission/stop',{});message('Рух зупинено');await poll();}
$('stop-mission').onclick=()=>stopMotion().catch(e=>message(e.message,true));$('brake').onclick=$('stop-mission').onclick;$('map-stop').onclick=$('stop-mission').onclick;
$('start-batch').onclick=()=>action(async()=>{const method=$('batch-method').value;campaign=await api('/api/campaign/start',{protocol:$('batch-protocol').value,runs:Number($('runs').value),workers:Number($('workers').value),methods:method==='all'?['B0','B1','IDW','GPR-zero','GPR-pathloss']:method==='qualified'?['B0','B1','IDW','GPR-pathloss']:[method],betas:[0,1]});$('watch-worker').value='0';record=null;recordId=null;preview=false;
 message('Серія запущена. Перегляд воркера 1 увімкнено.');});
$('batch-method').onchange=()=>{$('runs').value=$('batch-method').value==='all'?140:100;};
$('resume-batch').onclick=()=>action(async()=>{campaign=await api('/api/campaign/start',{resume:$('resume-id').value.trim()});message('Продовжуємо незавершені індекси. Уже записані результати зберігаються.');});
$('cancel-batch').onclick=()=>action(async()=>{await api('/api/campaign/stop',{});message('Завершуємо поточні проїзди й зупиняємо воркери');});
$('watch-worker').onchange=()=>{record=null;recordId=null;preview=false;poll().catch(e=>message(e.message,true));};
async function refreshRuns(){archiveRuns=await api('/api/experiments');renderRuns();}
function renderRuns(){const q=$('run-filter').value.toLowerCase();const rows=archiveRuns.filter(r=>[r.config.label,r.config.method,r.experiment_id,r.status].join(' ').toLowerCase().includes(q));$('runs-list').innerHTML=rows.map(r=>`<article class="run"><b>${esc(r.config.label)} · ${esc(r.config.method)} / β ${r.config.beta}</b><span>${esc(modes[r.status]||r.status)}</span><small>${esc(r.experiment_id)}</small><button data-record="${r.experiment_id}">Відтворити в 3D</button>${r.status==='running'?'':`<a href="/api/experiments/${r.experiment_id}.zip" download>Завантажити ZIP</a>`}</article>`).join('');}
$('refresh-runs').onclick=()=>action(refreshRuns);$('run-filter').oninput=renderRuns;
async function loadRecord(id,source=null){
 const generation=++requestGeneration;
 const prefix=source?'/api/research/runs/'+encodeURIComponent(source)+'/':'/api/experiments/';
 const result=await api(prefix+encodeURIComponent(id));if(generation!==requestGeneration)return;
 record=result;recordId=id;recordSource=source;timeValue=record.timeline.at(-1)?.sim_time_s||0;view.setScene(record.scenario);
 referenceRows=null;referenceAvailable(false);
 $('selected-record').innerHTML=tab==='replay'?`<article class="run"><b>${esc(record.manifest.config.label)} · ${esc(record.manifest.config.method)} / β ${record.manifest.config.beta}</b><small>${source?'Архів звіту · симуляція · без імпорту':'Локальний запис'} · ${esc(id)}</small><span>${esc(modes[record.manifest.status]||record.manifest.status)}</span><a href="${prefix+encodeURIComponent(id)}.zip" download>Завантажити цей запис · ZIP</a></article>`:'';
 if(tab==='replay')await refreshReferences();if(generation===requestGeneration)render();
}
async function refreshReferences(){
 if(recordSource==='responsive-demo'){$('reference-select').innerHTML='<option value="">Для нового протоколу еталон ще не зібрано</option>';return;}
 if(recordSource){$('reference-select').innerHTML='<option value="">Прихована</option><option value="evidence">Архівна Sionna-сітка · тільки оцінювання</option>';return;}
 const selected=recordId,rows=await api('/api/datasets');if(selected!==recordId||recordSource)return;
 const field=record?.manifest.radio_field_sha256;$('reference-select').innerHTML='<option value="">Прихована</option>'+rows.filter(r=>r.kind==='grid'&&r.status==='completed'&&r.radio_field_sha256===field).map(r=>`<option value="${r.dataset_id}">${r.dataset_id} · ${r.sample_count} позицій</option>`).join('');
}
function referenceAvailable(value){
 for(const option of document.querySelectorAll('#layer option'))if(option.value.startsWith('reference'))option.disabled=!value;
 if(!value&&$('layer').value.startsWith('reference'))$('layer').value=$('layer').value==='reference-height'?'height':'mean';
}
$('reference-select').onchange=()=>action(async()=>{
 const id=$('reference-select').value;if(!id){referenceRows=null;referenceAvailable(false);render();return;}
 const selected=recordId,source=recordSource,ref=await api(id==='evidence'&&source?'/api/research/references/'+encodeURIComponent(source)+'/'+encodeURIComponent(selected):'/api/datasets/'+encodeURIComponent(id));
 if(selected!==recordId||source!==recordSource||tab!=='replay')return;
 if(ref.manifest.radio_field_sha256!==record.manifest.radio_field_sha256)throw Error('Еталон належить іншому RF-полю');
 const z=record.timeline.find(e=>e.kind==='observation')?.measurement.position_m[2]??.83228;
 referenceRows=ref.measurements.filter(r=>r.rssi_dbm!==null&&Math.abs(r.position_m[2]-z)<.1).map(r=>({position_m:r.position_m,mean_dbm:r.rssi_dbm}));
 if(!referenceRows.length)throw Error('Еталон не містить зрізу на висоті антени');
 referenceStep=ref.manifest.parameters.step_m||ref.manifest.parameters.step?.[0]||1;referenceAvailable(true);
 $('layer').value=$('layer').value==='height'?'reference-height':'reference';render();
});
$('runs-list').onclick=e=>{const button=e.target.closest('[data-record]');if(button)action(()=>loadRecord(button.dataset.record));};
$('worker-summary').onclick=e=>{const button=e.target.closest('[data-record]');if(button){chooseTab('replay');action(()=>loadRecord(button.dataset.record));}};
$('timeline').oninput=()=>{timeValue=Number($('timeline').value);playing=false;render();};$('play').onclick=()=>{if(!record)return;playing=!playing;if(timeValue>=Number($('timeline').max))timeValue=Number($('timeline').min);};
$('replay-reset').onclick=()=>{if(!record)return;timeValue=record.timeline[0]?.sim_time_s||0;playing=false;render();};
function atTime(){const data={poses:[],observations:[],map:null,target:null,packet:null,goals:0,mode:'TELEOP'};if(!record)return data;const t=tab==='replay'?timeValue:Infinity;for(const row of record.timeline){if(row.sim_time_s>t)continue;if(row.kind==='pose')data.poses.push(row.pose);if(row.kind==='observation')data.observations.push(row.measurement);if(row.kind==='packet_model')data.packet=row.metrics;if(row.kind==='goal_reached')data.goals++;if(row.kind==='map')data.map=row;if(row.kind==='mode'){data.mode=row.mode;data.reason=row.reason;}if(row.kind==='target'||row.kind==='route')data.target=row.target;}return data;}
function drawChart(observations,config){const canvas=$('chart'),rect=canvas.getBoundingClientRect(),scale=Math.min(devicePixelRatio,2);canvas.width=Math.round(rect.width*scale);canvas.height=Math.round(rect.height*scale);const ctx=canvas.getContext('2d');ctx.scale(scale,scale);const w=rect.width,h=rect.height;ctx.fillStyle='#fafbf7';ctx.fillRect(0,0,w,h);const lo=-110,hi=-10,y=value=>h-15-(value-lo)/(hi-lo)*(h-30);const q=config?.q_safe_dbm??-47;ctx.strokeStyle='#cc8b61';ctx.setLineDash([5,4]);ctx.beginPath();ctx.moveTo(0,y(q));ctx.lineTo(w,y(q));ctx.stroke();ctx.setLineDash([]);ctx.font='11px sans-serif';ctx.fillStyle='#7b674e';ctx.fillText(`Поріг ${q} dBm`,8,y(q)-5);if(!observations.length)return;const first=observations[0].available_at_sim_time_s,last=Math.max(first+1,observations.at(-1).available_at_sim_time_s);ctx.beginPath();let started=false;for(const row of observations){const value=row.monitor_rssi_dbm??row.rssi_dbm;if(value===null)continue;const x=(row.available_at_sim_time_s-first)/(last-first)*w;if(started)ctx.lineTo(x,y(value));else{ctx.moveTo(x,y(value));started=true;}}ctx.strokeStyle='#26735d';ctx.lineWidth=2;ctx.stroke();}
function render(){
 $('map-stop').disabled=tab==='replay';
 const data=atTime();const replay=tab==='replay';
 $('preview-run').hidden=true;
 $('source-badge').hidden=false;
 if(replay&&!record){
   if(view.scenario)view.update(data,'observations',1);
   $('map-scale').textContent='Оберіть запис, щоб показати карту на його часовій шкалі.';
   $('signal-height-legend').hidden=true;
   $('source-badge').textContent='ЗАПИС · оберіть запуск';
   $('samples').textContent='0';$('rssi').textContent=$('visibility').textContent='—';
   drawChart([],null);return;
 }
 if(replay&&referenceRows)data.reference={cells:referenceRows};data.shadowGoal=(replay?record?.manifest.config:preview?spec?.config:state?.experiment?.config)?.shadow_goal;if(!replay&&state?.mission?.manual&&!data.shadowGoal)data.shadowGoal=record?.manifest.shadow_preflight?.goal||spec?.config.shadow_goal;$('map-scale').textContent=$('layer').value==='std'?'Невизначеність: зелений σ=0 · червоний σ≥30 dB':'RSSI: червоний −100 dBm · зелений −20 dBm';const scenario=replay?record?.scenario:preview?spec?.scene:state?.scenario;if(!scenario)return;view.setScene(scenario);
 const demo=tab==='live'&&preview&&!record&&!customPreparing&&!state?.experiment&&state?.robot_status!=='running'&&
   $('mission-select').value==='shadow'&&isMatchingExample(scenario);
 if(demo){data.map=example.map;data.observations=example.observations;data.pose=example.observations.at(-1)?.robot_pose;}
 $('preview-run').hidden=!demo;
 const pose=!replay&&!preview?state?.robot_pose:null;if(pose)data.pose=pose;const q=demo?example.config.q_safe_dbm:record?.manifest.config.q_safe_dbm??state?.experiment?.config.q_safe_dbm??Number($('threshold').value),width=Number($('surface-sensitivity').value);view.surfaceRange=width===80?[-100,-20]:[q-width/2,q+width/2];$('surface-low').textContent=view.surfaceRange[0]+' dBm · нижче';$('surface-high').textContent=view.surfaceRange[1]+' dBm · вище';view.update(data,$('layer').value,$('layer').value.startsWith('reference')?referenceStep:demo?example.config.grid_step_m:record?.manifest.config.grid_step_m||1);
 const heightLayer=$('layer').value==='height'||$('layer').value==='reference-height';$('surface-scale-control').hidden=!heightLayer;$('surface-sensitivity-control').hidden=!heightLayer;$('signal-height-legend').hidden=!heightLayer;$('surface-toggle').classList.toggle('active',heightLayer);
 $('surface-toggle').textContent=heightLayer?'Перейти в 2D':'3D висоти RSSI';
 if(demo&&view.surfaceStats)view.surfaceStats.source='example';
 if(heightLayer){const z=view.surfaceStats?.antenna_z_m;const available=view.surfaceStats?.triangles;
 $('map-scale').textContent=available?`${$('layer').value==='reference-height'?'ЕТАЛОН · лише оцінювання':`ПРОГНОЗ · ${data.map?.display_method||'за історією'}`} · Z антени ${z.toFixed(2)} m · висота графіка = RSSI · шкала ${view.surfaceRange[0]}…${view.surfaceRange[1]} dBm`:data.map?.cells?.length?'Сітка розріджена. Видно лише наявні точки прогнозу.':replay?'На цьому кроці ще немає прогнозу. Перейдіть до першого виміру.':'Карта з’явиться після перших вимірювань. Запустіть місію або відкрийте запис.';}
 const measurement=replay||demo?data.observations.at(-1):!preview?state?.measurement:null;const exp=replay?record?.manifest:state?.experiment;const mode=replay?data.mode:state?.experiment?.mode;
 $('rssi').textContent=measurement?.rssi_dbm==null?'—':measurement.rssi_dbm.toFixed(1);$('visibility').textContent=measurement?.selected_link==='relay'?'Через ретранслятор':measurement?.line_of_sight===false?'За перешкодою':measurement?.line_of_sight===true?'Пряма видимість':'—';$('samples').textContent=replay||demo?data.observations.length:state?.experiment?.observation_count||0;
 $('source-badge').textContent=replay?`ЗАПИС · ${$('layer').value.startsWith('reference')?'ЕТАЛОН ПІСЛЯ ЕКСПЕРИМЕНТУ':recordId||'оберіть запуск'}`:preview?'ПЕРЕГЛЯД СЦЕНАРІЮ':state?.robot_pose?`LIVE · Gazebo t=${state.robot_pose.sim_time_s.toFixed(1)} s · Husky A200 + Rx`:'GAZEBO · очікування запуску';
 if(demo){
   $('source-badge').textContent='ПРИКЛАД · АРХІВ GPR · '+data.map.observation_count+' ВИМІРІВ';
   $('map-scale').textContent='Приклад до запуску · '+$('map-scale').textContent;
 }
 if(tab==='batch'&&$('watch-worker').value!=='')$('source-badge').textContent='ВОРКЕР '+(Number($('watch-worker').value)+1)+' · '+$('source-badge').textContent;
 if(view.software)$('map-scale').textContent+=' · Проєкція без WebGL';
 const preparing=!replay&&(customPreparing||state?.mission?.status==='starting');$('preparing').hidden=!preparing;$('preparing').textContent=state?.mission?.phase==='validating_shadow'?'Перевіряємо радіотінь через Sionna RT…':state?.mission?.phase==='waiting_for_nav2_and_radio'?'Gazebo запущений. Чекаємо Nav2 і перше вимірювання…':'Завантажуємо світ і готуємо Husky…';
 $('start-mission').disabled=preparing||state?.experiment?.status==='running';$('mission-select').disabled=$('start-mission').disabled;const locked=$('start-mission').disabled;if(locked&&state?.experiment?.status==='running'&&state?.experiment?.config){$('method').value=state.experiment.config.method;$('beta').value=state.experiment.config.beta;}for(const id of ['response-profile','method','drive-mode','threshold','degraded','stable','model-noise','save-cir'])$(id).disabled=locked;$('drive-mode').disabled=locked||$('mission-select').value==='current';$('beta').disabled=locked||!$('method').value.startsWith('GPR');
 $('startup').textContent=state?.mission?.error||(!replay&&state?.navigation?.ready?'Gazebo і Nav2 готові. Антена Rx рухається разом із Husky.':'Підготовка виконується автоматично після запуску місії.');
 $('mode').textContent=replay&&!record?'Оберіть запис':preparing?'Підготовка місії':modes[mode]||'Оберіть сценарій і запустіть місію';
 const reason=replay?data.reason:state?.experiment?.reason;$('explanation').textContent=reasons[reason]||reason|| (mode==='RECOVERY'?'Керування передане Nav2. Ціль обрана за отриманими радіовимірюваннями.':mode==='SURVEY'?'Робот збирає вимірювання й рухається до радіотіні.':'Tx нерухомий; Rx — на роботі. Помаранчева лінія показує план Nav2.');
 if(demo){
   $('mode').textContent='Приклад карти з архіву Gazebo';
   $('explanation').textContent='Карта, графік і показники взяті з одного запису GPR. Після запуску їх замінять нові виміри.';
 }
 const phase=['RECOVERED_WAIT','MISSION_COMPLETE'].includes(mode)?'done':mode==='RECOVERY'?'return':['LINK_SUSPECT','LINK_DEGRADED'].includes(mode)?'loss':'drive';document.querySelectorAll('[data-phase]').forEach(node=>node.classList.toggle('active',node.dataset.phase===phase));
 $('details').textContent=JSON.stringify({method:exp?.config?.method,beta:exp?.config?.beta,target:data.target||state?.experiment?.target,goals_reached:data.goals,packet_model:data.packet,metrics:exp?.metrics,preparation:state?.preparation,error:state?.error},null,2);
 if(record){const first=record.timeline[0]?.sim_time_s||0,last=record.timeline.at(-1)?.sim_time_s||first;$('timeline').min=first;$('timeline').max=Math.max(first+.1,last);$('timeline').value=timeValue;$('replay-time').textContent=(timeValue-first).toFixed(1)+' s';}
 const cfg=exp?.config;const last=data.observations.at(-1);$('link-status').textContent=cfg?`RSSI: ${last?.rssi_dbm==null?'—':last.rssi_dbm.toFixed(1)} dBm · фільтр: ${last?.monitor_rssi_dbm==null?'—':last.monitor_rssi_dbm.toFixed(1)} dBm · втрата < ${(cfg.q_safe_dbm-cfg.hysteresis_db).toFixed(1)} dBm / ${cfg.degraded_s} s · відновлення ≥ ${cfg.q_safe_dbm} dBm / ${cfg.stable_s} s · ${cfg.loss_policy==='responsive'?'швидка реакція':'контрольна радіотінь'}`:'';
 if(data.packet)$('link-status').textContent+=` · модель пакетів: доставлено ${data.packet.delivered}, черга ${data.packet.queued}, втрачено ${data.packet.dropped} · цілі ${data.goals}/${cfg?.route?.length||0}`;
 drawChart(data.observations,demo?example.config:record?.manifest.config||state?.experiment?.config);
}
async function poll(){if(polling)return;polling=true;const sourceTab=tab;try{
 const worker=tab==='batch'?$('watch-worker').value:'';try{state=await api(worker!==''?'/api/campaign/worker/'+worker+'/state':'/api/state');}catch(error){if(worker==='')throw error;
  const latest=await api('/api/campaign/state');
  if(tab!==sourceTab)return;
  if(['starting','running'].includes(latest?.status)&&Number(worker)<latest.workers){
    $('source-badge').textContent='ВОРКЕР '+(Number(worker)+1)+' · ПІДГОТОВКА';
    return;
  }
  $('watch-worker').value='';state=await api('/api/state');message('Воркер завершено. Його проїзди доступні в записах.');}
 if(sourceTab!==tab)return;if(tab==='batch'&&worker!==$('watch-worker').value&&$('watch-worker').value!=='')return;if(state?.experiment?.experiment_id||state?.robot_pose&&state.robot_status==='running')preview=false;
 if(!view.software&&!assetsLoading&&view.meshes.length!==6){assetsLoading=true;view.loadAssets().then(()=>render()).catch(e=>message(e.message)).finally(()=>assetsLoading=false);}
 if(tab!=='replay'&&!preview){const id=state.experiment?.experiment_id;if(id&&recordId!==id)await loadRecord(id);else if(id&&record&&record.manifest.status==='running'){const update=await api('/api/experiments/'+id+'?after='+(record.timeline.at(-1)?.sequence??-1));if(tab!==sourceTab||recordId!==id||!record)return;record.manifest=update.manifest;record.timeline.push(...update.timeline);}else if(!id){record=null;recordId=null;}}
 render();
 if(tab==='batch'){
  campaign=await api('/api/campaign/state');if(campaign){if(!$('resume-id').value)$('resume-id').value=campaign.campaign_id;$('quality-summary').textContent=campaign.quality?`Усі спроби: ${campaign.quality.successes}/${campaign.quality.attempts}. 95% інтервал: ${(100*campaign.quality.wilson_95_descriptive[0]).toFixed(1)}–${(100*campaign.quality.wilson_95_descriptive[1]).toFixed(1)}%. Повтори в одних світах залежні.`:'';$('batch-progress').max=campaign.total;$('batch-progress').value=campaign.completed;$('batch-summary').textContent=`${campaign.phase==='collecting_histories'?`Підготовка історій ${campaign.sources_completed}/${campaign.sources_total} · `:''}${campaign.completed}/${campaign.total} · відновлено ${campaign.successes} · невдалих ${campaign.failures} · ${campaignModes[campaign.status]||campaign.status}`;$('start-batch').disabled=['starting','running','finishing'].includes(campaign.status);$('worker-summary').innerHTML=campaign.recent.slice().reverse().map(r=>`<article class="run"><b>${esc(r.config.label)} · ${esc(r.config.method)}</b><span>${esc(modes[r.status]||r.status)}</span>${r.experiment_id?`<button data-record="${r.experiment_id}">Переглянути проїзд</button>`:''}</article>`).join('');$('batch-download').innerHTML=['starting','running','finishing'].includes(campaign.status)?'':`<a href="/api/campaigns/${campaign.campaign_id}.zip" download>↓ Датасет серії та звіти ZIP</a>`;}
 }
 }finally{polling=false;}}
const held=new Set(),keys={KeyW:'forward',ArrowUp:'forward',KeyS:'back',ArrowDown:'back',KeyA:'left',ArrowLeft:'left',KeyD:'right',ArrowRight:'right'};
async function release(){held.clear();if(tab!=='live')return;try{await api('/api/robot/control',{linear:0,angular:0});}catch{}}
for(const button of document.querySelectorAll('[data-drive]')){button.onpointerdown=e=>{button.setPointerCapture(e.pointerId);held.add(button.dataset.drive);};for(const name of ['pointerup','pointercancel','lostpointercapture'])button.addEventListener(name,()=>{held.delete(button.dataset.drive);if(!held.size)release();});}
window.addEventListener('keydown',e=>{if(tab==='replay')return;if(['INPUT','TEXTAREA','SELECT'].includes(document.activeElement?.tagName))return;if(e.code==='Space'){e.preventDefault();stopMotion().catch(e=>message(e.message,true));return;}if(tab!=='live')return;if(keys[e.code]){e.preventDefault();held.add(keys[e.code]);}});window.addEventListener('keyup',e=>{if(keys[e.code]){held.delete(keys[e.code]);if(!held.size)release();}});window.addEventListener('blur',release);
setInterval(()=>{if(held.size&&tab==='live')api('/api/robot/control',{linear:(held.has('forward')?.5:0)-(held.has('back')?.5:0),angular:(held.has('left')?.8:0)-(held.has('right')?.8:0)}).catch(e=>{held.clear();message(e.message,true);});},100);
const params=new URLSearchParams(location.search);
if(['B0','B1','IDW','GPR-zero','GPR-pathloss'].includes(params.get('method'))){$('method').value=params.get('method');$('method').onchange();if(!$('beta').disabled&&params.has('beta'))$('beta').value=Math.max(0,Math.min(5,Number(params.get('beta'))||0));}
const missions=await api('/api/missions');$('mission-select').innerHTML=missions.map(m=>`<option value="${m.id}">${esc(m.title)}</option>`).join('')+'<option value="current">Поточна сцена конструктора · WASD</option>';spec=await api('/api/missions/shadow');view.setScene(spec.scene);render();
if(['mean','std','lower','observations','height'].includes(params.get('layer')))$('layer').value=params.get('layer');
if(params.has('run')){
 chooseTab('replay');
 await action(async()=>{
  const source=params.get('evidence');if(source&&!['baseline-100','gpr-tuned-20','navigation-30','demo','gpr-demo','responsive-demo'].includes(source))throw Error('Невідома серія архівних записів');
  await loadRecord(params.get('run'),source);
  if(['mean','std','lower','observations','height'].includes(params.get('layer')))$('layer').value=params.get('layer');
  if(params.get('phase')==='first-map'){const firstMap=record.timeline.find(e=>e.kind==='map');if(firstMap)timeValue=firstMap.sim_time_s;}
  if(params.get('phase')==='decision'){const decision=record.timeline.find(e=>e.kind==='target')||record.timeline.find(e=>e.kind==='map');if(decision)timeValue=decision.sim_time_s;}
  render();
 });
}
await poll();
if(!params.has('run')&&preview)prepareExample().catch(()=>{ $('startup').textContent='Для перегляду карти запустіть місію або відкрийте запис.'; });
setInterval(()=>poll().catch(e=>message(e.message,true)),400);setInterval(()=>{if(playing&&record){timeValue=Math.min(Number($('timeline').max),timeValue+.2);if(timeValue>=Number($('timeline').max))playing=false;render();}},100);
window.experimentLab={getReplay:()=>record,atTime,getSurfaceStats:()=>view.surfaceStats,getMeshCount:()=>view.meshes.length,getState:()=>state,getTab:()=>tab,robotPosition:()=>view.robot?.position.toArray(),receiverPosition:()=>view.receiverPosition?.()};
