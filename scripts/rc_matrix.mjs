// Reproduce the cross-band tables with the same profiles as the web viewer.
import {readFileSync,writeFileSync} from 'node:fs';
import {profiles,budget} from '../frontend/src/rc-budget.js';

const rows=[['carrier_mhz','material_mhz','tx_dbm','margin_db','rate_bps','bandwidth_hz',
  'control_hz','telemetry_hz','threshold_dbm','probe_clear_dbm','probe_min_dbm',
  'probe_change_db','probe_min_headroom_db','grid_points','clear_above_threshold',
  'min_count_one_position','count_above_in_all_13','no_path_at_least_once',
  'spare_bps','max_payload_30s_bytes','min_768kib_s']];
for(const band of [868,915,2400]){
  const field=JSON.parse(readFileSync(new URL('../frontend/src/screen-'+band+'.json',import.meta.url)));
  const ref=field.empty[0].db, sweeps=field.moving.map(row=>row.db);
  const probe=field.probe;
  if(sweeps.length!==13||sweeps.some(row=>row[probe]===null)||ref[probe]===null)
    throw Error('Missing control sample');
  const power=field.scene.radio.tx_power_dbm, margin=10;
  const min=Math.min(...sweeps.map(row=>row[probe]));
  for(const p of profiles){
    const b=budget(p,min,margin);
    const above=v=>Number.isFinite(v)&&v>=b.threshold;
    const count=row=>row.filter(above).length;
    const robust=ref.filter((_,i)=>sweeps.every(row=>above(row[i]))).length;
    const missing=ref.filter((_,i)=>sweeps.some(row=>row[i]===null)).length;
    rows.push([band,field.material_mhz,power,margin,p.rate,p.bw,p.hz,p.telemetry,
        b.threshold.toFixed(4),ref[probe],min,(min-ref[probe]).toFixed(3),b.headroom.toFixed(3),
        ref.length,count(ref),Math.min(...sweeps.map(count)),robust,missing,
        b.spare,64*Math.floor(30*b.spare/592),b.seconds.toFixed(4)]);
  }
}
writeFileSync(new URL('../research/rc-matrix.csv',import.meta.url),rows.map(row=>row.join(',')).join('\n')+'\n');
