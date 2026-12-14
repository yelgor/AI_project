import * as THREE from 'three';
import {ReplayView,map} from './exploration-view.js';

import {directField,displayFrame} from './inspection-field.js';

const colors={door:'#c8623f',truck:'#b77c16',crate:'#88674d'};
export function loadFrames(scene,run){
  const grid=new Int8Array(scene.w*scene.h).fill(-1);
  const history=[],frames=[];
  for(const [i,s] of run.frames.entries()){
    history.push([s.t,s.pos,s.db]);
    for(const [j,v] of s.delta)grid[j]=v;
    const free=[],walls=[];
    grid.forEach((v,j)=>{if(v===0)free.push(j);if(v===1)walls.push(j)});
    frames.push({i,alt:[],path:s.path,free,walls});
  }
  return {history,frames,policy:JSON.stringify(run.summary)};
}

function stamp(canvas,scene,run,i,showWorld,signal){
  const ctx=canvas.getContext('2d'),s=run.frames[i],w=scene.w;
  const xy=j=>[j%w+.5,Math.floor(j/w)+.5];
  ctx.save();
  if(signal){
    for(const f of run.frames.slice(0,i+1)){
      const [x,y]=xy(f.pos);
      ctx.fillStyle=f.db< -75?'#c15437':'#1b6b50';ctx.beginPath();ctx.arc(x,y,.32,0,Math.PI*2);ctx.fill();
    }
  }
  if(showWorld)for(const [name,cells] of Object.entries(s.objects)){
    ctx.fillStyle=colors[name];
    for(const j of cells)ctx.fillRect(j%w,Math.floor(j/w),1,1);
  }
  function pin(j,label,color,r=1.04) {
    ctx.save();ctx.translate(...xy(j));ctx.scale(1,-1);
    ctx.beginPath();ctx.arc(0,0,r,0,Math.PI*2);ctx.fillStyle=color;ctx.fill();
    ctx.strokeStyle='#fff';ctx.lineWidth=.15;ctx.stroke();
    ctx.font='bold 1.25px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';
    ctx.fillStyle='#fff';ctx.fillText(label,0,.07);ctx.restore();
  }
  for(const [tag,j] of Object.entries(s.found)){
    const report=s.reports[tag];
    const c=!report?'#b56424':report[1]==null?'#357899':report[1]-report[0]>30?'#a14a44':'#28704c';
    pin(j,String(Number(tag)+1),c);
  }
  s.relays.forEach((j,k)=>pin(j,'R'+(k+1),'#67429d',1.22));
  if(s.phase==='scan'){
    const [x,y]=xy(s.found[s.target]);
    ctx.beginPath();ctx.arc(x,y,1.44,-Math.PI/2,-Math.PI/2+Math.PI*2*(s.progress+1)/5);
    ctx.lineWidth=.3;ctx.strokeStyle='#d37925';ctx.stroke();
  }
  ctx.restore();
}

function box(group,size,x,y,z,color){
  const mesh=new THREE.Mesh(new THREE.BoxGeometry(...size),new THREE.MeshStandardMaterial({color}));
  mesh.position.set(x,y,z);group.add(mesh);return mesh;
}

export class InspectionWorld{
  constructor(element) {
    this.view=new ReplayView(element);
    this.view.decorate=(canvas,s)=>stamp(canvas,this.scene,this.run,s.i,this.all,this.signal);
  }
  load(scene,run,radio,forecast){
    this.radio=radio;this.forecast=forecast;this.key=null;this.index=-1;
    this.scene=scene;this.run=run;this.replay=loadFrames(scene,run);
    this.view.change(scene);
    if(!this.view.v)return;
    const group=this.group=new THREE.Group();
    this.view.v.overlay.add(group);
    this.assets={};
    for(const kind of ['door','crate','truck','r1','r2']){
      const g=this.assets[kind]=new THREE.Group();group.add(g);
      if(kind==='truck'){
        box(g,[.84,.62,.42],0,0,.34,0xe4a327);
        box(g,[.52,.56,.48],-.06,0,.76,0x39524b);
        box(g,[.68,.69,.08],-.06,0,1.04,0xe4a327);
        for(const y of [-.2,.2]){
          box(g,[.08,.07,.96],.38,y,.52,0x303938);
          box(g,[.5,.08,.06],.59,y,.1,0x303938);
        }
        for(const x of [-.24,.24])for(const y of [-.32,.32]){
          const tire=new THREE.Mesh(new THREE.CylinderGeometry(.14,.14,.1,12),new THREE.MeshStandardMaterial({color:0x27332d}));
          tire.position.set(x,y,.16);g.add(tire);
        }
      }else if(kind.startsWith('r')){
        box(g,[.23,.23,1.9],0,0,.95,0x635197);
        const tip=new THREE.Mesh(new THREE.OctahedronGeometry(.44),new THREE.MeshStandardMaterial({color:0x7242b5}));
        tip.position.z=2.12;g.add(tip);
      }else{
        const h=kind==='door'?2.8:1.4;
        box(g,[1,1,h],0,0,h/2,colors[kind]);
        box(g,[1.02,1.02,.08],0,0,h*.62,0xf2be85);
      }
    }
    this.beam=new THREE.Line(new THREE.BufferGeometry(),new THREE.LineDashedMaterial({color:0x7037ae,dashSize:.36,gapSize:.16}));
    group.add(this.beam);
  }
  network(canvas,i){
    if(i<0){
      canvas.width=this.scene.w*16;canvas.height=this.scene.h*16;
      const c=canvas.getContext('2d');c.fillStyle='#e3e9de';c.fillRect(0,0,canvas.width,canvas.height);return;
    }
    map(canvas,this.scene,this.replay,{i,f:this.replay.frames[i],ended:true,h:this.replay.history[i]},'free',false);
    stamp(canvas,this.scene,this.run,i,false,false);
  }
  render(i,t,all,signal,layer){
    const view=this.view,run=this.replay,s=this.run.frames[i];
    if(this.signal!==signal)view.last=null;
    this.all=all;this.signal=signal;
    const key=i+'/'+layer;
    if(this.key!==key){
      if(this.index!==i)this.field=directField(this.radio,s);
      this.index=i;this.key=key;view.last=null;
      this.frame=displayFrame(run.frames[i],this.field,layer,this.forecast[i]);
    }
    view.render(run,{i,f:this.frame,ended:i===run.frames.length-1,h:run.history[i]},t,layer==='free'?'free':'height',all);
    if(!view.v)return;
    const xy=j=>[(j%this.scene.w-5)/2,(Math.floor(j/this.scene.w)-5)/2];
    const assets=this.assets;
    for(const [name,g] of Object.entries(assets)){
      const isRelay=name.startsWith('r');
      const cells=isRelay?s.relays.slice(+name[1]-1,+name[1]):s.objects[name];
      g.visible=!!cells?.length&&(all||isRelay);
      if(!g.visible)continue;
      const points=cells.map(xy);
      const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
      g.position.set((Math.min(...xs)+Math.max(...xs))/2,(Math.min(...ys)+Math.max(...ys))/2,0);
      if(name==='door')g.scale.set(.5*cells.length,.48,1);
      if(name==='truck'){
        const prev=this.run.frames[i-1]?.objects.truck?.[0]??cells[0];
        if(prev!==cells[0])g.rotation.z=prev>cells[0]?Math.PI:0;
      }
    }
    this.beam.visible=!!s.source;
    if(s.source){
      const pts=[new THREE.Vector3(...xy(s.relays[s.source-1]),2.1),view.v.robot.position.clone().add(new THREE.Vector3(0,0,.75))];
      this.beam.geometry.setFromPoints(pts);this.beam.geometry.computeBoundingSphere();this.beam.computeLineDistances();
    }
  }
}
