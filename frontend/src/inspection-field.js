// The direct field is a spectator-only counterfactual, evaluated at fixed XY.
export function directField(data, frame) {
  const {masks,static:baseline}=data;
  const penalty=new Uint8Array(baseline.length);
  const sources=[];
  for(const [key,cells] of Object.entries(frame.objects)){
    const mask=masks[cells.join(',')];
    if(!mask)throw Error('Unknown obstacle footprint');
    if(mask.includes(frame.pos))sources.push(key);
    for(const j of mask)penalty[j]+=16;
  }
  const free=[],now=[],clear=[],loss=[];
  let affected=0,lost=0;
  baseline.forEach((v,j)=>{
    if(v===null)return;
    const base=Math.max(-120,v);
    const db=Math.max(-120,v-penalty[j]-frame.fade);
    free.push(j);clear.push(base);now.push(db);loss.push(base-db);
    if(penalty[j]&&base>Math.max(-120,v-penalty[j]))affected++;
    if(base>=-75&&db< -75)lost++;
  });
  const here=free.indexOf(frame.pos);
  return {free,now,clear,loss,affected,lost,sources,
    before:clear[here],direct:now[here],difference:loss[here],obstacle:penalty[frame.pos]};
}

export function displayFrame(known,field,layer,forecast){
  if(layer==='free')return known;
  if(layer==='prediction'){
    const mu=Array.from(atob(forecast),c=>c.charCodeAt(0)/2-120);
    if(mu.length!==known.free.length)throw Error('Forecast grid mismatch');
    return {...known,mu};
  }
  return {...known,free:field.free,walls:[],mu:field[layer],loss:layer==='loss'};
}
