import * as THREE from 'three';
import {signalSurface} from './signal-surface.js';
import {MissionView} from './mission-view.js';

const tile = 16;
const colors = Array.from({length:101}, (_,i)=>{
  const a = new THREE.Color(i<50?'#79c88a':'#f5d16a');
  const b = new THREE.Color(i<50?'#f5d16a':'#de7561');
  return a.lerp(b, i<50?i/50:(i-50)/50).getStyle();
});
const color = p=>colors[Math.max(0,Math.min(100,Math.round(p)))];
const rssi = v=>color((-v-35)*100/70);
const xy = (j,w)=>[j%w+.5,Math.floor(j/w)+.5];

export function state(run,t) {
  const {history,frames} = run;
  const i = Math.max(0,history.findLastIndex(r=>r[0]<=t+.0001));
  const f = frames.findLast(s=>s.i<=i);
  return {i,f,h:history[i],ended:i===history.length-1};
}

// The full field is only available as an explicitly selected spectator layer.
export function map(canvas,scene,run,s,layer,allWalls,marker=true) {
  const {w,h,oracle} = scene;
  if(canvas.width!==w*tile){canvas.width=w*tile;canvas.height=h*tile}
  const ctx=canvas.getContext('2d');
  ctx.setTransform(tile,0,0,-tile,0,h*tile);
  ctx.fillStyle='#dce6d4';
  ctx.fillRect(0,0,w,h);
  const cell=(j,c)=>{ctx.fillStyle=c;ctx.fillRect(j%w,Math.floor(j/w),1,1)};
  if(layer==='truth'||allWalls)oracle.forEach((v,j)=>{
    if(v===1)cell(j,'#a8b29f');
    else if(layer==='truth')cell(j,rssi(v));
  });
  const {f,i}=s;
  if(layer!=='truth')f.free.forEach((j,k)=>cell(j,layer==='free'?'#a2d2bc':
    f.loss?color(f.mu[k]*100/48):layer==='risk'?color(f.risk[k]):(layer==='mu'||layer==='height')?rssi(f.mu[k]):color((f.std[k]-5)*100/12)));
  f.walls.forEach(j=>cell(j,'#61766d'));
  ctx.strokeStyle='#274a3413';ctx.lineWidth=.05;ctx.beginPath();
  for(let x=0;x<w;x+=2){ctx.moveTo(x,0);ctx.lineTo(x,h)}
  for(let y=0;y<h;y+=2){ctx.moveTo(0,y);ctx.lineTo(w,y)}
  ctx.stroke();
  function route(path,c,dash=false) {
    if(path.length<2)return;
    ctx.beginPath();ctx.lineJoin='round';ctx.lineCap='round';
    path.forEach(j=>ctx.lineTo(...xy(j,w)));
    ctx.setLineDash(dash?[.9,.65]:[]);
    ctx.strokeStyle='#fffdf3';ctx.lineWidth=.71;ctx.stroke();
    ctx.strokeStyle=c;ctx.lineWidth=.42;ctx.stroke();ctx.setLineDash([]);
  }
  function point(j,c,r) {
    ctx.fillStyle=c;ctx.strokeStyle='#fff';ctx.lineWidth=.22;
    ctx.beginPath();ctx.arc(...xy(j,w),r,0,2*Math.PI);ctx.fill();ctx.stroke();
  }
  route(run.history.slice(0,i+1).map(row=>row[1]),'#16574a');
  if(!s.ended){
    route(f.alt,'#7145aa',true);
    route(f.path.slice(i-f.i),'#d46921');
    if(f.alt.length)point(f.alt.at(-1),'#7145aa',.53);
    if(f.path.length>1)point(f.path.at(-1),'#dc7025',.55);
  }
  point(run.history[0][1],'#e68142',.88);
  if(marker)point(s.h[1],'#154740',1.08);
}

// Self-contained A200 silhouette when the constructor's URDF meshes are unavailable.
export function chassis() {
  const robot=new THREE.Group();
  function part(geometry,color,x,y,z){
    const mesh=new THREE.Mesh(geometry,new THREE.MeshStandardMaterial({color}));
    mesh.position.set(x,y,z);robot.add(mesh);
  }
  part(new THREE.BoxGeometry(.97,.61,.22),0x343f3d,0,0,.24);
  part(new THREE.BoxGeometry(.86,.6,.13),0xe8c332,0,0,.38);
  for(const x of [-.27,.27])for(const y of [-.35,.35]){
    part(new THREE.CylinderGeometry(.17,.17,.14,24),0x222825,x,y,.17);
    part(new THREE.CylinderGeometry(.085,.085,.15,18),0x697372,x,y,.17);
  }
  return robot;
}

export class ReplayView {
  constructor(element) {
    this.element=element;
    this.canvas=document.createElement('canvas');
    this.mode='fit';
    if(!document.createElement('canvas').getContext('webgl2')){
      this.canvas.className='flat';element.append(this.canvas);
      return;
    }
    const v=this.v=new MissionView(element);
    v.scene.children.find(el=>el.isGridHelper||el.type==='GridHelper')?.position.set(14,11.25,.005);
    // Keep the receiver easy to find over a floor more than 30 m wide.
    this.ring=new THREE.Mesh(new THREE.RingGeometry(.69,.80,40),
      new THREE.MeshBasicMaterial({color:'#145441',side:THREE.DoubleSide}));
    this.ring.position.z=.07;
    v.robot.add(this.ring);
    const label=v.tx.children.find(child=>child.isSprite);
    label.material.map.repeat.x=.44;label.material.map.offset.x=.28;
    label.scale.set(3.1,.88,1);
    const proxy=chassis();v.robot.add(proxy);
    if(location.protocol.startsWith('http')){
      v.loadAssets().then(()=>{proxy.visible=false;v.dirty=true}).catch(()=>{
        v.meshes.forEach(mesh=>mesh.visible=false);v.dirty=true;
      });
    }
    new ResizeObserver(()=>this.camera(this.mode)).observe(element);
  }
  change(scene) {
    this.scene=scene;this.last=null;
    if(!this.v)return;
    const v=this.v;
    v.setScene(scene.geometry,false);
    v.clear(v.overlay);
    v.surfaceMesh=null;
    this.relief=new THREE.Group();v.overlay.add(this.relief);this.reliefFrame=null;
    this.texture=new THREE.CanvasTexture(this.canvas);
    this.texture.colorSpace=THREE.SRGBColorSpace;
    this.texture.anisotropy=4;
    const floor=new THREE.Mesh(new THREE.PlaneGeometry(scene.w*.5,scene.h*.5),
      new THREE.MeshBasicMaterial({map:this.texture}));
    const [x,y]=this.center=[(scene.w-11)/4,(scene.h-11)/4];
    floor.position.set(x,y,.015);v.overlay.add(floor);
    for(const wall of v.walls){
      wall.material.opacity=.19;
      wall.children[0].material.opacity=.33;
    }
    this.observed=new THREE.InstancedMesh(new THREE.BoxGeometry(.49,.49,3.5),
      new THREE.MeshStandardMaterial({color:'#889285',transparent:true,opacity:.32,depthWrite:false}),
      scene.w*scene.h);
    this.observed.frustumCulled=false;
    v.overlay.add(this.observed);
    this.camera('fit');
  }
  camera(mode) {
    this.mode=mode;
    const v=this.v;
    if(!v||!this.center||!this.element.clientWidth)return;
    const [x,y]=this.center;
    this.ring.visible=mode!=='close';
    const height=this.element.clientHeight;
    const aspect=this.element.clientWidth/height;
    const pad=Math.min(2,height/Math.max(1,height-165));
    v.orbit.target.set(x,y,1);
    const d=Math.max(47/aspect,38*pad);
    if(mode==='close'){
      v.orbit.target.copy(v.robot.position);v.orbit.target.z=.45;
      v.camera.position.copy(v.orbit.target).add(new THREE.Vector3(1.85,-2.55,1.7));
    }else if(mode==='top'){
      v.camera.position.set(x,y-.001,d+3);
    }else{
      const scale=Math.max(1.34/aspect,pad*.92);
      v.camera.position.set(x+9*scale,y-33*scale,33*scale);
      v.orbit.target.y-=3.1;
    }
    v.orbit.update();v.dirty=true;
  }
  surface(frame) {
    if(frame===this.reliefFrame)return;
    this.reliefFrame=frame;
    this.v.clear(this.relief);this.v.surfaceMesh=null;this.v.tip.hidden=true;
    if(!frame)return;
    const cells=frame.free.map((j,i)=>({
      position_m:[(j%this.scene.w-5)/2,(Math.floor(j/this.scene.w)-5)/2,.85],
      mean_dbm:frame.mu[i]
    }));
    // Grid walls leave a missing row or column, so only adjacent visible samples connect.
    const surface=signalSurface(cells,.5,frame.loss?8:6,[],frame.loss?[0,48]:[-105,-35]);
    if(!surface.triangles)return;
    const geom=new THREE.BufferGeometry();
    geom.setAttribute('position',new THREE.Float32BufferAttribute(surface.positions,3));
    geom.setAttribute('color',new THREE.Float32BufferAttribute(surface.colors.flatMap(
      t=>new THREE.Color(color(100*(frame.loss?t:1-t))).toArray()),3));
    const mesh=new THREE.Mesh(geom,new THREE.MeshBasicMaterial({
      vertexColors:true,transparent:true,opacity:.73,depthWrite:false,side:THREE.DoubleSide
    }));
    mesh.userData.samples=surface.samples;mesh.userData.loss=frame.loss;this.relief.add(mesh);this.v.surfaceMesh=mesh;
    this.relief.add(new THREE.LineSegments(new THREE.WireframeGeometry(geom),
      new THREE.LineBasicMaterial({color:0x284e3f,transparent:true,opacity:.16,depthWrite:false})));
  }
  render(run,s,t,layer,all) {
    const {scene,v}=this;
    const key=[run.policy,s.i,layer,all].join('/');
    if(key!==this.last) {
      map(this.canvas,scene,run,s,layer,all,!v);
      this.decorate?.(this.canvas,s);
      this.last=key;
      if(!v)return;
      this.texture.needsUpdate=true;
      this.surface(layer==='height'?s.f:null);
      v.walls.forEach(w=>w.visible=all||layer==='truth');
      this.observed.visible=!all&&layer!=='truth';
      if(this.observed.visible){
        this.observed.count=s.f.walls.length;
        s.f.walls.forEach((j,k)=>{
          const [x,y]=xy(j,scene.w);
          this.observed.setMatrixAt(k,new THREE.Matrix4().makeTranslation((x-5.5)/2,(y-5.5)/2,1.75));
        });
        this.observed.instanceMatrix.needsUpdate=true;
      }
    }
    if(!v)return;
    const a=run.history[Math.min(s.i,run.history.length-2)]||s.h;
    const b=run.history[s.i+1]||s.h;
    const [x,y]=xy(a[1],scene.w),[u,z]=xy(b[1],scene.w);
    const f=Math.min(1,(t-a[0])/(b[0]-a[0]||1));
    const turn=Math.atan2(z-y,u-x)/2;
    const prev=v.robot.position.clone();
    v.setPose({position:[(x-5.5+f*(u-x))/2,(y-5.5+f*(z-y))/2,.10],
      quaternion_xyzw:[0,0,Math.sin(turn),Math.cos(turn)]});
    if(this.mode==='close'){
      const delta=v.robot.position.clone().sub(prev);
      v.orbit.target.add(delta);v.camera.position.add(delta);
    }
  }
}
