import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {budget,profiles} from '../src/rc-budget.js';
import {signalSurface} from '../src/signal-surface.js';
import {directField,displayFrame} from '../src/inspection-field.js';

test('matched snapshots, screen, carrier, projected surface and probe',()=>{
 let points;
 for(const [band,ref,weak] of [[868,-29.998,-59.168],[915,-36.949,-59.765],[2400,-42.267,-80.029]]){
  const d=JSON.parse(readFileSync(new URL('../src/screen-'+band+'.json',import.meta.url),'utf8'));
  assert.equal(d.scene.radio.frequency_hz,band*1e6);
  assert.equal(d.material_mhz,Math.max(1000,band));
  assert.equal(d.grid.length,644);assert.equal(d.moving.length,13);
  assert.deepEqual(d.grid[d.probe],[3,-3.5,.83228]);
  points??=d.grid;assert.deepEqual(d.grid,points);
  for(const row of [...d.empty,...d.moving]){
    assert.equal(row.db.length,644);
    assert.ok(row.db.every(a=>a===null||Number.isFinite(a)));
    const obstacles=row.y==null?d.scene.objects:[...d.scene.objects,{...d.screen,center:[d.screen.center[0],row.y,d.screen.center[2]]}];
    const mesh=signalSurface(d.grid.map((p,i)=>({position_m:p,mean_dbm:row.db[i]})),d.step,7,obstacles);
    assert.ok(mesh.triangles>900);
  }
  assert.equal(d.empty[0].db[d.probe],ref);
  assert.equal(Math.min(...d.moving.map(r=>r.db[d.probe])),weak);
 }
});
test('RC payload, threshold and exact spare capacity',()=>{
 for(const [i,spare] of [2144,34000,175840].entries()){
   const b=budget(profiles[i],-80);
   assert.equal(b.spare,spare);assert.equal(b.link,true);
   assert.equal(b.spare>=b.map,i>0);assert.ok(b.seconds>30);assert.ok(b.spare<b.video);
   assert.equal(budget(profiles[i],b.threshold).link,true);
   assert.equal(budget(profiles[i],b.threshold-.01).link,false);
   assert.equal(budget(profiles[i],null).link,false);
 }
 assert.equal(budget(profiles[2],-100.029).link,false);
});
test('loss counts each distinct object once and respects the display floor',()=>{
 const d=directField({static:[-42,null,-109,-80],masks:{'5,6':[0,2,3],'1':[0]}},
     {objects:{door:[5,6],truck:[1]},pos:0,fade:24});
 assert.deepEqual(d.loss,[56,11,40]);assert.equal(d.difference,56);
 assert.equal(d.affected,3);assert.equal(d.lost,1);
 const known={free:[0,2],walls:[1]};
 assert.deepEqual(displayFrame(known,d,'prediction',btoa(String.fromCharCode(156,22))).mu,[-42,-109]);
 assert.deepEqual(displayFrame(known,d,'loss').mu,[56,11,40]);
});
