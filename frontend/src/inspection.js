import {InspectionWorld} from './inspection-world.js';

const $=id=>document.getElementById(id);
const num=(x,n=1)=>x==null?'—':x.toFixed(n).replace('.',',');
const sec=x=>x==null?'—':num(x)+' с';
const wh=x=>num(x,2)+' Вт·год';
const title={
 tasks:['Інспекція обладнання','Знайти 10 міток, сканувати кожну 5 с у межах 2 м і передати звіт за 30 с. На всю місію з поверненням є 600 с.','Обладнання'],
 relays:['Мобільні ретранслятори','Husky може залишити до двох вузлів. Вузол повинен мати зв’язок із базою напряму або через попередній вузол.','Канал зв’язку'],
 motion:['Зміна середовища','Ворота зачиняються, навантажувач рухається, контейнер змінює місце. Новий скан може змінити шлях.','Стан цеху для глядача'],
 network:['Доставка даних','На карті оператора видно тільки доставлені оновлення. Канал обслуговує звіти, карту та модельний відеопотік.','Черга передачі'],
 energy:['Запас на повернення','Доступна енергія є умовним бюджетом для місії. Запас на об’їзд визначає, коли робот припиняє пошук.','Витрати · Вт·год'],
 results:['Порівняння місій','Порівняйте записи з однаковою геометрією, динамікою і запасом енергії. Оберіть метод у таблиці для перегляду.','Вибраний запис']
};
const policies={off:'Без вузлів',distance:'За відстанню',reactive:'За RSSI',predictive:'За прогнозом GPR'};
const phases={explore:'Пошук нових точок',approach:'Під’їзд до мітки',scan:'Сканування',return:'Повернення на базу'};
const events={found:'Виявлено мітку',report:'Звіт у черзі',scan:'Початок сканування',home:'На базі',relay:'Встановлено вузол',shift:'Зміна сигналу',change:'Зміни на карті',wait:'Перевірка шляху',time:'Резерв часу',done:'Усі об’єкти оглянуто',energy:'Досягнуто резерву',empty:'Бракує енергії',exhausted:'Немає доступної цілі'};
const cues={tasks:['scan','report','found','done'],relays:['relay'],motion:['change','wait','shift'],network:['report','shift'],energy:['energy','empty','home'],results:['home','empty']};
const world=new InspectionWorld($('viewport'));
const viewer=document.querySelector('.viewer');
const names=['scene','policy','dynamic','power'];
let fields,data,scene,run,frames,mode='tasks',t=0,end=0,playing=false,raf=0,previous=0,shown=-1;
const line=(k,v)=>'<div>'+k+'<b>'+v+'</b></div>';
const meter=(v,max)=>'<progress max="'+Math.max(.001,max)+'" value="'+Math.max(0,v)+'"></progress>';
const pair=(a,b)=>'<div><small>'+a+'</small><strong>'+b+'</strong></div>';
const energyKey=s=>s.capacity+'-'+s.margin;
const match=s=>s.seed===+$('scene').value&&s.dynamic===!!+$('dynamic').value;
function configure(){
  scene=data.scenes[$('scene').value];
  run=data.runs.find(({summary:s})=>match(s)&&s.policy===$('policy').value&&energyKey(s)===$('power').value);
  frames=run.frames;end=frames.at(-1).t;
  world.load(scene,run,fields.direct[scene.seed],fields.forecasts[data.runs.indexOf(run)]);$('scrub').max=end;
  choose(mode,false);
}
function comparison(){
  const rows=data.runs.map(r=>r.summary).filter(match);
  $('resultTitle').textContent='Цех №'+scene.seed+' · '+(run.summary.dynamic?'рухомі перешкоди':'статична сцена')+' · '+$('power').selectedOptions[0].text;
  $('rows').replaceChildren();$('profiles').replaceChildren();
  for(const s of rows){
    if(energyKey(s)===$('power').value){
      const row=$('rows').insertRow();
      if(s===run.summary)row.className='selected';
      const b=document.createElement('button');b.textContent=policies[s.policy];
      b.onclick=()=>{$('policy').value=s.policy;configure();choose('relays')};
      row.insertCell().append(b);
      for(const value of [s.inspected+'/10',s.timely+'/10',s.relays,sec(s.weak),sec(s.maxAge),num(s.remaining,2),s.returned?'Так':'Ні'])row.insertCell().textContent=value;
    }
    if(s.policy===run.summary.policy){
      const b=document.createElement('button');if(s===run.summary)b.className='selected';
      b.innerHTML=s.capacity+' Вт·год · '+s.margin+' с<strong>'+s.timely+'/10 вчасно</strong>'+(s.returned?'На базі':'Без повернення')+' · '+sec(s.elapsed)+'<span>Залишок '+wh(s.remaining)+'</span>';
      b.onclick=()=>{$('power').value=energyKey(s);configure();choose('energy')};
      $('profiles').append(b);
    }
  }
}

function choose(next,jump=true){
  if(jump){
    $('relief').value=next==='motion'?'now':'free';
    if(next==='motion')$('walls').checked=true;
  }
  mode=next;shown=-1;
  $('effect').hidden=mode!=='motion';
  if(mode==='motion'){
    const mask=fields.direct[scene.seed].masks;
    const obstruction=frames.findIndex(f=>!f.fade&&f.direct> -119.9&&Object.values(f.objects).some(arr=>mask[arr.join(',')].includes(f.pos)));
    const fade=frames.findIndex(f=>f.fade);
    $('obstruction').disabled=obstruction<0;
    $('fading').disabled=fade<0;
    $('obstruction').onclick=()=>seek(frames[obstruction].t);
    $('fading').onclick=()=>seek(frames[fade].t);
  }
  document.querySelectorAll('[data-mode]').forEach(el=>el.classList.toggle('active',el.dataset.mode===mode));
  [$('title').textContent,$('intro').textContent,$('subtitle').textContent]=title[mode];
  $('results').hidden=mode!=='results';$('network').hidden=mode!=='network';
  viewer.hidden=['results','network'].includes(mode);
  if(mode==='results')comparison();
  $('events').replaceChildren();
  for(const f of frames){
    const ev=f.events.find(e=>cues[mode].includes(e));
    if(!ev)continue;
    const b=document.createElement('button');
    b.innerHTML='<span>'+sec(f.t)+'</span>'+events[ev]+(ev==='scan'?' №'+(f.target+1):'');
    b.dataset.t=f.t;b.onclick=()=>seek(f.t);$('events').append(b);
  }
  $('demo').textContent=mode==='results'?'Відкрити маршрут':'Показати епізод';
  $('legend').innerHTML=(mode==='motion'?[['#c8623f','Ворота'],['#b77c16','Навантажувач'],['#88674d','Контейнер']]:
    [['#b56424','Знайдено'],['#357899','Звіт у черзі'],['#28704c','Вчасно'],['#a14a44','Пізно'],['#67429d','Ретранслятор']])
    .map(([c,label])=>'<div><i style="background:'+c+'"></i>'+label+'</div>').join('');
  if(jump)episode();else seek(0);
}
function episode(){
  const first=fn=>frames.find(fn)?.t??0;
  if(mode==='tasks')seek(first(f=>f.phase==='scan'&&f.progress===2));
  if(mode==='relays')seek(first(f=>f.relays.length===2)||first(f=>f.relays.length)||end/2);
  if(mode==='network')seek(frames.reduce((a,b)=>(a.age??-1)>(b.age??-1)?a:b).t);
  if(mode==='motion')seek(first(f=>f.objects.door)||first(f=>f.events.includes('change'))||end/2);
  if(mode==='energy')seek(first(f=>f.phase==='return')||end);
  if(mode==='results')seek(end);
}
function facts(f){
 const reports=Object.values(f.reports),n=reports.filter(a=>a[1]!=null).length;
 const current=f.source?'R'+f.source:'База';
 const count=Object.keys(f.found).length;
 const which=Object.keys(f.found).map(k=>Number(k)+1);
 let box='',hud='',note='';
 switch(mode){
 case 'results':
 case 'tasks':
  box=line('Знайдено',count+' / 10')+line('Оглянуто',reports.length+' / 10')+line('Доставлено',n+' / 10')+line('У межах 30 с',f.timely+' / 10')+meter(f.timely,10);
  hud=pair('Знайдено',count+' / 10')+pair('Сканування',f.phase==='scan'?f.progress+' / 5 с':'—')+pair('Звіти вчасно',f.timely+' / 10')+pair('Залишок',wh(f.energy));
  note=f.phase==='scan'?'Husky стоїть у межах 2 м від мітки №'+(f.target+1)+'. Після 5 с безперервного огляду у чергу надійде 768 КіБ.':
   'Обстежені точки залишаються на карті. Виявлені мітки за порядком номерів — '+(which.join(', ')||'ще немає')+'.';break;
 case 'relays':
  box=line('Розгорнуто',f.relays.length+' / 2')+line('Активний канал',current)+f.uplink.map((v,i)=>line('R'+(i+1)+' до бази',num(v)+' dBm')).join('')+line('Слабкий сигнал',sec(f.weak));
  hud=pair('Напряму',num(f.direct)+' dBm')+pair('Вибрано',num(f.db)+' dBm')+pair('Виграш',num(f.db-f.direct)+' dB')+pair('Канал',current);
  note=f.events.includes('relay')?'Розгорнуто R'+f.relays.length+'. '+(f.gain?'За оцінкою GPR, покриття може покращитися для '+f.gain+' відомих клітинок.':'Перевіряємо зв’язок вузла з базою.'):'Сигнал через ретранслятор обмежений найслабшою ланкою. На графіку зелений показує вибраний канал, помаранчевий — прямий.';break;
 case 'motion':
  box=line('Ворота',f.objects.door?'Зачинено':'Відчинено')+line('Навантажувач',f.objects.truck?'У цеху':'Немає')+line('Контейнер',f.objects.crate?(f.objects.crate[0]%scene.w<16?'Захід':'Схід'):'Немає')+line('Затухання',f.fade+' dB');
  hud=pair('Вибраний канал',num(f.db)+' dBm')+pair('Зміни карти',frames.slice(0,shown+1).filter(a=>a.events.includes('change')).length)+pair('Шлях',num(f.distance)+' м')+pair('План',Math.max(f.path.length-1,0)+' кр.');
  note=f.events.includes('change')?'Лідар виявив зміну відомої клітинки. Робот оновлює карту та перевіряє маршрут.':f.fade?'Діє тимчасове додаткове затухання. Старі виміри вибувають з моделі за 45 с.':'Глядач бачить стан цеху. Робот дізнається про перешкоди лише у своєму полі огляду.';break;
 case 'network':
  box=line('Невдалі спроби',num(f.loss,2)+'%')+line('Затримка даних',sec(f.delay))+line('Відеопакети',f.video+'%')+meter(f.video,100)+line('Звітів отримано',n)+line('Доставлено вчасно',f.timely);
  hud=pair('RSSI',num(f.db)+' dBm')+pair('Передано',num(f.rate,2)+' Мбіт/с')+pair('Черга',f.queue+' КіБ')+pair('Вік карти',sec(f.age));
  note='Невдалі спроби враховано за весь запис до цього моменту. Швидкість і відеопакети — за попередній крок, затримка — для останньої доставки.';break;
 case 'energy':
  for(const [key,label] of Object.entries({drive:'Рух',turn:'Повороти',sensors:'Сенсори',compute:'Обчислення',radio:'Радіоканал'}))
   box+=line(label,num(f.parts[key],3));
  box+=meter(f.energy,run.summary.capacity);
  hud=pair('Доступно',wh(f.energy))+pair('Резерв',wh(f.reserve))+pair('Пройдено',num(f.distance)+' м')+pair('Оглянуто',reports.length+' / 10');
  note=f.events.includes('energy')?'Резерв на повернення досягнуто. Нові огляди призупинені.':'Зелена крива показує залишок енергії. Помаранчева — оцінку потреби на повернення з додатковим запасом '+run.summary.margin+' с.';break;
 }
 $('facts').innerHTML=box;
 $('delivery').hidden=!['network','tasks'].includes(mode);
 $('receipts').innerHTML=Object.entries(f.reports).map(([k,[a,b]])=>{
    const value=b==null?'у черзі · '+sec(f.t-a):sec(b-a)+(b-a>30?' · пізно':' · вчасно');
    return '<div class="line"><b>№'+(+k+1)+'</b><span>'+value+'</span></div>';
 }).join('')||'<p class="hint">Звітів ще немає</p>';
 $(mode==='network'?'link-hud':'hud').innerHTML=hud;
 const done=shown===frames.length-1;
 $('msg').textContent=done?(run.summary.returned?'Husky повернувся на базу':'Місію зупинено до повернення'):
   (mode==='network'?'Синхронізація карт':mode==='relays'&&f.events.includes('relay')?'Встановлення ретранслятора':phases[f.phase]+(f.target==null?'':' №'+(f.target+1)));
 $('note').textContent=done?(f.events.includes('empty')?'Бракує енергії на наступний крок. Спробуйте профіль із запасом 42 с. ':'')+
    'Оглянуто '+reports.length+' із 10. Оператор отримав '+n+' звітів, з них вчасно '+f.timely+'. Залишок '+wh(f.energy)+'.':note;
 [...$('phase-track').children].forEach((node,i)=>node.classList.toggle('active',i===(done?4:Object.keys(phases).indexOf(f.phase))));
 [...$('events').children].forEach(b=>b.classList.toggle('current',+b.dataset.t===f.t));
}

function chart(){
 const canvas=$('chart'),width=canvas.width=Math.max(480,canvas.clientWidth*2),height=canvas.height=160;
 const ctx=canvas.getContext('2d');
 const power=mode==='energy',network=mode==='network';
 const high=power?run.summary.capacity:network?Math.max(100,run.summary.maxQueue):-15;
 const low=power||network?0:-120;
 const y=x=>20+Math.max(0,Math.min(1,(high-x)/(high-low)))*(height-60),x=t=>105+(width-154)*t/end;
 ctx.font='21px system-ui';ctx.fillStyle='#586b54';
 ctx.fillText(power?'Вт·год':network?'КіБ':'dBm',0,20);
 for(const value of [high,network||power?(high+low)/2:-75,low]){
    ctx.strokeStyle=value===-75?'#c36d36':'#d7e1d1';ctx.setLineDash(value===-75?[7,4]:[]);
    ctx.beginPath();ctx.moveTo(x(0),y(value));ctx.lineTo(x(end),y(value));ctx.stroke();
    ctx.fillText(num(value,Number.isInteger(value)?0:1),26,y(value)+13);
 }
 ctx.setLineDash([]);ctx.lineWidth=3;
 for(const [key,color] of [[power?'energy':network?'queue':'db','#1b5b48'],[power?'reserve':mode==='relays'?'direct':null,'#d2844f']]){
    if(!key)continue;
    ctx.strokeStyle=color;ctx.beginPath();
    if(key==='direct')ctx.setLineDash([9,7]);
    for(let i=0;i<=shown;i++)ctx.lineTo(x(frames[i].t),y(frames[i][key]));
    ctx.stroke();
 }
 ctx.textAlign='center';
 for(let k=0;k<5;k++)ctx.fillText(Math.round(k*end/4)+' с',x(k*end/4),height-3);
 ctx.fillStyle='#ce703e';ctx.fillRect(x(t),0,3,height-26);
}
function impact(f){
 const d=world.field;
 const labels={door:'ворота',truck:'навантажувач',crate:'контейнер'};
 const reason=d.sources.map(name=>labels[name]).join(', ');
 $('impact').innerHTML=line('Статичне поле',num(d.before)+' dBm')+line('Зі змінами',num(d.direct)+' dBm')+
   line('Різниця',num(d.difference)+' dB')+line('Тінь від об’єктів',num(d.affected/4,2)+' м²')+
   '<small>'+(reason?'На промені — '+reason+' ('+d.obstacle+' dB). ':'Промінь до бази вільний від рухомих об’єктів. ')+
   (f.fade?'Додатково '+f.fade+' dB. ':'')+'Межа −120 dBm.</small>';
}
function draw(){
 const i=frames.findLastIndex(f=>f.t<=t+.0001),f=frames[i];
 $('scrub').value=t;$('clock').textContent=num(t)+' / '+sec(end);
 $('play').textContent=playing?'Пауза':t>=end?'Повторити місію':t?'Продовжити':'Відтворити місію';
 if(!viewer.hidden){
    const layer=$('relief').value;
    world.render(i,t,$('walls').checked,$('signal').checked,layer);
    const tag={prediction:'ПРОГНОЗ GPR · ВІДОМА ПЛОЩА',now:'ДЛЯ ГЛЯДАЧА · ПРЯМИЙ КАНАЛ',clear:'ДЛЯ ГЛЯДАЧА · СТАТИЧНИЙ ЕТАЛОН',loss:'ДЛЯ ГЛЯДАЧА · ВТРАТИ'};
    $('source').textContent='ЗАПИС · ЦЕХ '+scene.seed+' · '+(tag[layer]||($('walls').checked?'УСІ СТІНИ ДЛЯ ГЛЯДАЧА':'ЛИШЕ ВИМІРЯНА КАРТА'));
    if(shown!==i){
      $('field-scale').hidden=layer==='free';
      $('field-scale').classList.toggle('loss',layer==='loss');
      $('field-scale').innerHTML=(world.view.v?'Висота · ':'Колір · ')+(layer==='loss'?'0 <i></i> ≥48 dB':'≤−105 <i></i> ≥−35 dBm');
      if(mode==='motion')impact(f);
    }
 }
 if(shown===i)return;
 shown=i;
 if(mode==='network'){
   world.network($('onboard'),i);world.network($('remote'),f.operator);
   $('local-stat').textContent=sec(f.t)+' · '+world.replay.frames[i].free.length+' вільних клітинок';
   $('remote-stat').textContent=f.operator<0?'Очікування першого пакета':sec(frames[f.operator].t)+' · '+world.replay.frames[f.operator].free.length+' вільних клітинок';
 }
 facts(f);chart();
}
function seek(at){
 cancelAnimationFrame(raf);playing=false;t=Math.max(0,Math.min(end,at));draw();
}
function tick(now){
 if(!playing)return;
 t=Math.min(end,t+Math.min(.25,(now-previous)/1000)*parseInt($('speed').value));previous=now;
 if(t>=end)playing=false;
 draw();if(playing)raf=requestAnimationFrame(tick);
}
async function init(){
 async function unpack(id){
   const bytes=Uint8Array.from(atob($(id).textContent.trim()),c=>c.charCodeAt(0));
   return new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).json();
 }
 [data,fields]=await Promise.all([unpack('data'),unpack('fields')]);
 for(const id of names)$(id).onchange=()=>{const at=t,done=t===end;configure();seek(done?end:at)};
 for(const b of document.querySelectorAll('[data-mode]'))b.onclick=()=>choose(b.dataset.mode);
 $('play').onclick=()=>{
   if(playing)return seek(t);
   if(t>=end)t=0;
   playing=true;previous=performance.now();raf=requestAnimationFrame(tick);
 };
 $('demo').onclick=()=>mode==='results'?choose('tasks'):episode();
 $('zero').onclick=()=>seek(0);$('end').onclick=()=>seek(end);
 $('scrub').oninput=e=>seek(+e.target.value);
 $('signal').onchange=draw;
 $('walls').onchange=()=>{
   if(!$('walls').checked&&!['free','prediction'].includes($('relief').value))$('relief').value='prediction';
   shown=-1;draw();
 };
 $('relief').onchange=()=>{
   if(!['free','prediction'].includes($('relief').value))$('walls').checked=true;
   shown=-1;draw();
 };
 if(!world.view.v)for(const option of $('relief').options)option.text=option.text.replace('3D ·','2D ·');
 for(const id of ['fit','top','close']){
    $(id).hidden=!world.view.v;$(id).onclick=()=>world.view.camera(id);
 }
 $('full').onclick=()=>document.fullscreenElement?document.exitFullscreen():viewer.requestFullscreen();
 document.onfullscreenchange=()=>{$('full').textContent=document.fullscreenElement?'Згорнути':'На весь екран'};
 $('csv').onclick=()=>{
   const rows=data.runs.map(r=>r.summary),keys=Object.keys(rows[0]);
   const csv=[keys,...rows.map(s=>keys.map(k=>s[k]))].map(r=>r.join(',')).join('\n');
   const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv'}));
   a.download='inspection.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
 };
 if(location.protocol==='file:')document.querySelectorAll('nav a').forEach(a=>a.hidden=true);
 const toolbar=document.querySelector('.view-toolbar');
 new ResizeObserver(()=>{
    $('source').style.top=$('legend').style.top=toolbar.offsetHeight+24+'px';
    if(run)chart();
 }).observe(toolbar);
 configure();
 const requested=location.hash.slice(1);
 if(Object.hasOwn(title,requested))choose(requested);
 else seek(58);
}
init().catch(err=>{$('intro').textContent='Помилка запису · '+err.message;console.error(err)});
