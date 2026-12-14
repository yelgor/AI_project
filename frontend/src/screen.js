import './style.css';
import './experiments.css';
import './screen.css';
import {chassis} from './exploration-view.js';
import {MissionView} from './mission-view.js';
import {HeightCanvas} from './height-canvas.js';
import {profiles,budget} from './rc-budget.js';
import f24 from './screen-2400.json';
import f86 from './screen-868.json';
import f91 from './screen-915.json';

const fields={2400:f24,868:f86,915:f91};
const $=id=>document.getElementById(id);
const num=(n,d=1)=>Number.isFinite(n)?n.toFixed(d).replace('.',','):'—';
const sign=n=>n==null?'—':(n>0?'+':'')+num(n);
const line=(key,value)=>'<div><span>'+key+'</span><b>'+value+'</b></div>';
const metric=(key,value)=>'<div><small>'+key+'</small><strong>'+value+'</strong></div>';
document.title='Radio Lab · Динаміка RSSI та RC';
$('app').innerHTML=`<header><div class="brand">RADIO<span> LAB</span></div>
<div class="sub">ЕКСПЕРИМЕНТИ · КАНАЛ RC</div><nav>
<a href="/experiments.html">Місія Gazebo</a><a class="selected" href="?mode=screen">Динаміка RSSI</a>
<a href="/inspection.html#motion">Перешкоди в цеху</a><a href="/inspection.html#network">Передача даних</a><a href="/">Конструктор</a></nav></header>
<div class="lab-layout screen"><aside class="mission-panel">
<div class="eyebrow">Сценарій · Sionna RT</div><h2>Рухомий екран</h2>
<p class="hint">Tx і Husky нерухомі. Металевий екран перетинає лінію зв’язку. Кожне положення має власний розрахунок поля.</p>
<label>Несуча частота<select id="band">
<option value="2400">2,4 ГГц</option><option value="868">868 МГц · наближено</option><option value="915">915 МГц · наближено</option></select></label>
<div id="band-limit" class="hint"></div>
<label>Умовний режим RC<select id="rate">${profiles.map((p,i)=>'<option value="'+i+'" '+(i===1?'selected':'')+'>'+p.name+'</option>').join('')}</select></label>
<div class="row"><label>Tx, dBm<select id="power"><option>0</option><option>10</option><option selected>20</option></select></label>
<label>Запас, dB<select id="margin"><option>0</option><option selected>10</option><option>20</option></select></label></div>
<div id="rc-state"></div>
<div id="rc-stats"></div>
<details><summary>Припущення розрахунку</summary>
<p class="hint">Модель спільного каналу в обох напрямках. Коефіцієнт шуму 6 dB, мінімальне SNR 6 dB. Смуга й частота команд залежать від режиму. На службові паузи відведено 20%. Для кожного кадру закладено 10 байтів накладних витрат.</p>
<p class="hint">Команда 16 Б, телеметрія 32 Б. Додаткові дані передаються фрагментами по 64 Б. Повторні спроби не враховано. Режими ілюстративні. Апаратні характеристики та місцеві дозволи треба перевірити окремо.</p></details>
</aside><main class="mission-main"><div class="viewer"><div id="viewport"></div>
<div class="view-toolbar"><button id="fit">Весь світ</button><button id="top">Зверху</button>
<button id="reference">Без екрана</button><button id="moving" class="active">З екраном</button>
<label>Карта<select id="field-type"><option value="reference-height">3D висоти RSSI</option><option value="reference">2D поле</option></select></label>
<button id="fullscreen">На весь екран</button></div>
<div id="indicator" class="source-badge"></div><div id="bar">−100 <i></i> −20 dBm</div>
<div class="hud" id="values"></div></div>
<section class="experiment-status">
<div id="positions"><button class="primary" id="play">Відтворити</button>
<input type="range" id="sweep" min="0" max="12" step="1" value="7" aria-label="Положення екрана">
<b id="coordinate"></b><button id="weakest">Найслабший сигнал</button></div>
<div class="rc-plot"><div><b>RSSI у фіксованій точці</b><div class="hint">Зелена крива — екран у 13 положеннях. Пунктир — без екрана. Помаранчева лінія — поріг RC із запасом.</div><p id="point"></p></div>
<canvas id="scan"></canvas></div>
<div id="services"></div></section></main></div>`;
const view=document.createElement('canvas').getContext('webgl2')?new MissionView($('viewport')):new HeightCanvas($('viewport'));
const offline=!location.protocol.startsWith('http');
if(offline)document.querySelector('header nav').remove();
if(!view.software){
 const proxy=chassis();
 view.robot.add(proxy);
 if(!offline)view.loadAssets().then(()=>{proxy.visible=false;view.dirty=true}).catch(()=>{
   view.meshes.forEach(mesh=>mesh.visible=false);view.dirty=true;
 });
}
view.surfaceRange=[-100,-20];view.surfaceAmplitude=7;
let timer,reference=false;
function stop(){
 clearInterval(timer);timer=null;$('play').textContent='Відтворити';
}
function draw(){
 const band=+$('band').value,profile=profiles[+$('rate').value];
 const data=fields[band],idx=+$('sweep').value,offset=+$('power').value-20;
 const sample=row=>row.db[data.probe]==null?null:row.db[data.probe]+offset;
 const base=sample(data.empty[0]),active=data.moving[idx],field=reference?data.empty[0]:active;
 const value=sample(field);
 const rc=budget(profile,value,+$('margin').value);
 const pos=data.grid[data.probe];
 const scene=structuredClone(data.scene);
 scene.robot.position=[pos[0],pos[1],pos[2]-.7];scene.robot.yaw_rad=Math.PI;
 if(!reference)scene.objects.push({...data.screen,center:[data.screen.center[0],active.y,data.screen.center[2]]});
 const cells=data.grid.map((p,i)=>({position_m:p,mean_dbm:field.db[i]==null?null:field.db[i]+offset}));
 view.setScene(scene,false);
 view.update({reference:{cells},observations:[{position_m:pos,rssi_dbm:value}],poses:[]},$('field-type').value,data.step);
 if(!view.software){
    const wall=view.walls[1];
    if(wall){wall.material.color.set('#da7829');wall.material.opacity=.94}
    view.robot.rotation.z=Math.PI;
    view.line([scene.tx.position,pos],0xcc762a);
    if(!view.meshes.length)view.overlay.add(view.label('Rx · Husky',[...pos.slice(0,2),1.35],'#245940'));
 }
 const passed=cells.filter(c=>c.mean_dbm!==null&&c.mean_dbm>=rc.threshold).length;
 const gap=value==null||base==null?null:value-base;
 $('reference').classList.toggle('active',reference);
 $('moving').classList.toggle('active',!reference);
 $('indicator').textContent='РОЗРАХУНОК SIONNA RT · '+(reference?'БЕЗ ЕКРАНА':'ЕКРАН '+(idx+1)+' / 13')+' · '+cells.length+' ПОЗИЦІЇ';
 $('band-limit').textContent=band<1000?'Для бетону й металу взято сталі параметри на 1 ГГц. Це наближення.':'Матеріали ITU для 2,4 ГГц.';
 $('coordinate').textContent=reference?'Без екрана':'Y = '+num(active.y)+' м';
 $('values').innerHTML=metric('Без екрана',num(base)+' dBm')+metric('Вибраний стан',num(value)+' dBm')+metric('Зміна RSSI',sign(gap)+' dB')+metric('Вище порога RC',passed+' / '+cells.length);
 $('rc-state').textContent=rc.link?'Запас достатній у точці Rx':'Запасу в точці Rx бракує';
 $('rc-state').className=rc.link?'pass':'fail';
 $('rc-stats').innerHTML=line('Смуга',profile.bw/1000+' кГц')+line('Поріг із запасом',num(rc.threshold)+' dBm')+line('Над порогом',sign(rc.headroom)+' dB')+
 line('Бюджет каналу',num(rc.available/1000,2)+' кбіт/с')+line('Команди',num(rc.control/1000,2)+' кбіт/с')+line('Телеметрія',num(rc.status/1000,3)+' кбіт/с')+line('Залишок',num(rc.spare/1000,3)+' кбіт/с');
 $('point').textContent='Rx · X = 3 м, Y = −3,5 м, Z = 0,832 м. '+(reference?'Контрольна геометрія.':gap==null?'Немає розрахованого шляху.':gap<0?'Екран зменшив сигнал.':'Через відбиття сигнал може зрости.');
 const capacity=(name,rate)=>metric(name,!rc.link?'Під порогом':rc.spare>=rate?'Вистачає':'Бракує');
 $('services').innerHTML=capacity('Карта 8 КіБ за 5 с',rc.map)+metric('Звіт 768 КіБ',rc.link?'від '+num(rc.seconds)+' с':'Під порогом')+capacity('Відео 1 Мбіт/с',rc.video);
 chart(data.moving.map(sample),base,rc.threshold,reference?-1:idx);
}
function chart(values,base,threshold,index){
 const canvas=$('scan'),ctx=canvas.getContext('2d');
 const w=canvas.width=1200,h=canvas.height=230;
 const x=i=>90+i*(w-120)/12,y=v=>10+(-20-v)*(h-56)/110;
 ctx.lineWidth=3;ctx.font='21px sans-serif';ctx.fillStyle='#42654d';
 function rule(v,c,dash){ctx.beginPath();ctx.strokeStyle=c;ctx.setLineDash(dash);ctx.moveTo(x(0),y(v));ctx.lineTo(x(12),y(v));ctx.stroke();}
 for(const a of [-30,-70,-110]){rule(a,'#dce6d6',[]);ctx.fillText(a,8,y(a)+7);}
 rule(base,'#697f9a',[12,9]);rule(threshold,'#d3823e',[]);
 ctx.beginPath();ctx.lineWidth=5;ctx.strokeStyle='#235d45';
 let fresh=true;
 values.forEach((v,i)=>{if(v==null){fresh=true;return}ctx[fresh?'moveTo':'lineTo'](x(i),y(v));fresh=false;});
 ctx.stroke();
 values.forEach((v,i)=>{
   ctx.fillStyle=i===index?'#cf582a':'#245940';
   if(v!=null){ctx.beginPath();ctx.arc(x(i),y(v),i===index?11:6,0,2*Math.PI);ctx.fill();}
   if(i%2===0)ctx.fillText(num(-6.5+i/2)+' м',x(i)-36,h-5);
 });
}
for(const id of ['band','rate','power','margin','field-type'])$(id).onchange=draw;
$('sweep').oninput=()=>{stop();reference=false;draw()};
$('reference').onclick=()=>{stop();reference=true;draw()};
$('moving').onclick=()=>{stop();reference=false;draw()};
$('weakest').onclick=()=>{
 stop();reference=false;const data=fields[$('band').value],db=data.moving.map(f=>f.db[data.probe]??-Infinity);
 $('sweep').value=db.indexOf(Math.min(...db));draw();
};
$('fit').onclick=()=>view.fit();$('top').onclick=()=>view.fit(true);
$('fullscreen').onclick=()=>document.fullscreenElement?document.exitFullscreen():document.querySelector('.viewer').requestFullscreen();
$('play').onclick=()=>{
 if(timer)return stop();
 reference=false;$('sweep').value=0;draw();$('play').textContent='Пауза';
 timer=setInterval(()=>{if(+$('sweep').value===12)return stop();$('sweep').value=+$('sweep').value+1;draw()},800);
};
draw();
