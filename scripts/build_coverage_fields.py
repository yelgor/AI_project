#!/usr/bin/env python3
"""Generate new static multi-geometry evaluation grids with Sionna RT.

Each field runs in a fresh process to isolate the native solver. Full fields are
oracle data for simulator measurement/reward and offline evaluation only.
"""
import argparse
import copy
import hashlib
import importlib.metadata
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from app.datasets import field_hash
from app.missions import mission
from app.scenario import normalize, validate_position

# Fixed before collection. The fields with a/b share exactly one geometry.
LAYOUTS=[(3.4,4.0,-.3,-.4,0.),(4.0,3.4,.2,.3,0.),(4.4,3.6,-.2,.1,.12),
         (3.6,4.6,.1,-.2,-.12),(4.6,4.2,.3,0.,.08),(3.8,3.6,-.4,.2,-.08),
         (3.5,4.4,.4,.1,.1),(4.2,3.8,-.1,-.3,-.1),(4.8,3.5,.15,.25,.05),
         (3.7,4.8,-.25,-.15,-.05),(4.25,4.35,.35,-.1,.14),(3.55,3.75,-.35,.35,-.14)]
HEIGHT=.83228


def scene_for(index,variant):
    scene=copy.deepcopy(mission('shadow',0)['scene']); w,h,x,y,yaw=LAYOUTS[index-1]
    block=next(o for o in scene['objects'] if o['id']=='shadow-building')
    block.update(center=[x,y,2.],size=[w,h,4.],yaw_rad=yaw)
    # An additional obstacle varies by geometry; Tx variants do not change it.
    scene['objects'].append({'id':'annex','label':'annex','center':[6.,3.+.08*index,1.4],
        'size':[1.0,1.0+.03*index,2.8],'material':'brick' if index%2 else 'concrete',
        'thickness_m':.2,'yaw_rad':0.})
    scene['name']=f'coverage{index:02d}-{variant}'
    if variant=='b':scene['tx']['position']=[-5.,-2.8,1.8]
    scene['radio']['solver'].update(max_depth=3,samples_per_src=10000,max_num_paths_per_src=10000,seed=42)
    return normalize(scene)


def worker(index,variant,output):
    from app.radio import Radio
    scene=scene_for(index,variant);radio=Radio(scene);rows=[];skipped=0
    try:
        for y in range(-6,7):
            for x in range(-7,8):
                pos=[float(x),float(y),HEIGHT]
                try:validate_position(scene,pos)
                except ValueError:skipped+=1;continue
                sample=radio.sample(pos,include_paths=False)
                rows.append({'position_m':pos,'rssi_dbm':sample['rssi_dbm'],
                    'snr_db':sample['snr_db'],'path_count':sample['path_count']})
    finally:radio.close()
    field=scene['name'];manifest={'format_version':1,'dataset_id':field,'kind':'grid','status':'completed',
        'radio_field_sha256':field_hash(scene),'parameters':{'bounds':[-7,-6,7,6],
            'step_m':1.,'heights_m':[HEIGHT],'evaluation_only':True,'controller_training':False},
        'sample_count':len(rows),'skipped_count':skipped,'error_count':0,
        'software':{n:importlib.metadata.version(n) for n in ('sionna-rt','mitsuba','drjit','numpy')},
        'python':platform.python_version(), 'generator_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'limitations':['grid samples only; no robot body in radio scene','Sionna RT finite ray budgets']}
    with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(field+'/manifest.json',json.dumps(manifest,indent=2,allow_nan=False)+'\n')
        z.writestr(field+'/scenario.json',json.dumps(scene,indent=2,allow_nan=False)+'\n')
        z.writestr(field+'/measurements.jsonl',''.join(json.dumps(r,allow_nan=False)+'\n' for r in rows))
    print(json.dumps({'field':field,'samples':len(rows),'skipped':skipped}),flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=Path('research/coverage-fields.zip'))
    p.add_argument('--indices',type=int,nargs='+',default=list(range(1,13)))
    p.add_argument('--worker',nargs=3,metavar=('INDEX','VARIANT','OUTPUT'))
    args=p.parse_args()
    if args.worker:
        index,variant,output=args.worker;worker(int(index),variant,output);return
    if any(i<1 or i>len(LAYOUTS) for i in args.indices) or len(set(args.indices))!=len(args.indices):
        p.error('indices must be unique and within the predefined layouts')
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temp=args.output.with_suffix('.partial.zip')
    try:
        with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_STORED) as archive:
            for i in args.indices:
                for variant in ('a','b'):
                    name=f'coverage{i:02d}-{variant}';scratch=args.output.parent/(name+'.tmp.zip')
                    try:
                        subprocess.run([sys.executable,__file__,'--worker',str(i),variant,str(scratch)],check=True)
                        archive.write(scratch,'generated/reference/'+name+'.zip')
                    finally:scratch.unlink(missing_ok=True)
        temp.replace(args.output)
    finally:temp.unlink(missing_ok=True)

if __name__=='__main__':main()
