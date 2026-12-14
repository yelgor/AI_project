// Orthographic projection for systems without WebGL 2. Shares triangulation
// and wall checks with the GPU renderer and uses only the current time slice.
import {signalSurface} from './signal-surface.js';

export class HeightCanvas {
  constructor(element) {
    this.canvas=document.createElement('canvas');
    this.canvas.className='height-projection';
    element.append(this.canvas);
    this.meshes=[];this.software=true;this.surfaceAmplitude=10;
    new ResizeObserver(()=>this.paint()).observe(element);
  }
  setScene(scene){this.scenario=scene;}
  fit(top=false){this.top=top;this.paint();}
  setTransparent(value){this.transparent=value;this.paint();}
  update(data,layer,step){
    this.data=data;this.layer=layer;this.step=step;
    this.heat=layer.startsWith('reference')?data.reference:data.map;
    this.surfaceStats=null;this.surface=null;
    if(layer.endsWith('height')&&this.heat?.cells?.length){
      const surface=signalSurface(this.heat.cells,step,this.surfaceAmplitude,this.scenario.objects,this.surfaceRange);
      if(surface.triangles){
        this.surface=surface;
        const heights=surface.positions.filter((v,i)=>i%3===2);
        this.surfaceStats={triangles:surface.triangles,minimum_height:Math.min(...heights),maximum_height:Math.max(...heights),
          antenna_z_m:surface.antenna_z_m,source:layer==='reference-height'?'reference':'prediction',
          observation_count:this.heat.observation_count,range_dbm:this.surfaceRange,amplitude:this.surfaceAmplitude};
      }
    }
    this.paint();
  }
  paint(){
    if(!this.data)return;
    const c=this.canvas,w=c.clientWidth,h=c.clientHeight;
    const dpi=Math.min(devicePixelRatio,2);
    c.width=w*dpi;c.height=h*dpi;
    const ctx=c.getContext('2d');ctx.scale(dpi,dpi);
    const poses=this.data.poses||[];
    const project=([x,y,z=0])=>this.top?[x,-y]:[x+.43*y,.34*x-.61*y-.84*z];
    const {positions=[],colors=[]}=this.surface||{};
    const points=[];
    for(let j=0;j<positions.length;j+=3)points.push(positions.slice(j,j+3));
    const walls=this.scenario.objects.filter(o=>o.center[2]+o.size[2]/2>.01).map(o=>{
      const a=Math.cos(o.yaw_rad),b=Math.sin(o.yaw_rad);
      return [[-1,-1],[-1,1],[1,1],[1,-1]].map(([x,y])=>{
        x*=o.size[0]/2;y*=o.size[1]/2;
        return [o.center[0]+a*x-b*y,o.center[1]+b*x+a*y,0];
      });
    });
    const bounds=[...points,...walls.flat(),...(this.heat?.cells||[]).map(v=>v.position_m),
      ...poses.map(p=>p.position),this.scenario.tx.position,this.scenario.robot.position].map(project);
    const xs=bounds.map(p=>p[0]),ys=bounds.map(p=>p[1]);
    const left=Math.min(...xs),right=Math.max(...xs),bottom=Math.max(...ys),top=Math.min(...ys);
    const scale=Math.max(1,Math.min((w-90)/Math.max(5,right-left),(h-238)/Math.max(5,bottom-top)));
    const xy=p=>{const [x,y]=project(p);return [w/2+scale*(x-(right+left)/2),h/2+scale*(y-(top+bottom)/2)];};
    function path(rows,fill,stroke,width=1){
      ctx.beginPath();for(const p of rows)ctx.lineTo(...xy(p));
      if(fill){ctx.closePath();ctx.fillStyle=fill;ctx.fill();}
      if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=width;ctx.stroke();}
    }
    for(const wall of walls)path(wall,this.transparent===false?'#647465':'#b3bda9','#7a907d');
    const shade=t=>'hsl('+Math.min(1,Math.max(0,t))*120+' 63% 49% / 82%)';
    for(let j=0;j<points.length;j+=3){
      path(points.slice(j,j+3),shade((colors[j]+colors[j+1]+colors[j+2])/3),'#31533d65');
    }
    if(!this.surface&&this.layer!=='observations'){
      for(const cell of this.heat?.cells||[]){
        const v=this.layer==='std'?cell.std_db:this.layer==='lower'?cell.lower_dbm:cell.mean_dbm;
        if(!Number.isFinite(v))continue;
        const [x,y]=cell.position_m;
        const r=this.step*.43;
        path([[x-r,y-r],[x+r,y-r],[x+r,y+r],[x-r,y+r]],shade(this.layer==='std'?1-v/30:(v+100)/80));
      }
    }
    function marker(pos,label,color){
      const [x,y]=xy(pos);ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,5,0,Math.PI*2);ctx.fill();
      ctx.font='bold 13px sans-serif';ctx.fillText(label,x+7,y+4);
    }
    for(const row of this.data.observations)marker(row.position_m,'',shade(((row.rssi_dbm??-110)+100)/80));
    path(poses.map(p=>p.position),null,'#143e31',2);
    marker(this.data.observations.at(-1)?.tx_position_m||this.scenario.tx.position,'Tx','#934015');
    marker(this.data.pose?.position||poses.at(-1)?.position||this.scenario.robot.position,'Husky','#153e2d');
  }
}
