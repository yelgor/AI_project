#!/usr/bin/env python3
"""Run paired complete missions in a prepared Gazebo/Nav2 + Sionna stack."""
import argparse
import copy
import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app.datasets import field_hash
from scripts.run_experiments import API,run_trial

POLICIES=('direct','reactive','gpr_cost','learned')


def scene_only(archive,field):
    """Read geometry and manifest, never read the oracle measurements."""
    with zipfile.ZipFile(archive) as package:
        matches=[n for n in package.namelist() if n.endswith('/reference/'+field+'.zip')]
        if len(matches)!=1:raise ValueError('Reference field missing or ambiguous')
        payload=package.read(matches[0])
    with zipfile.ZipFile(io.BytesIO(payload)) as ref:
        def read(suffix):
            names=[n for n in ref.namelist() if n.endswith('/'+suffix)]
            if len(names)!=1:raise ValueError('Invalid scene archive')
            return json.loads(ref.read(names[0]))
        scene=read('scenario.json');manifest=read('manifest.json')
    if manifest.get('radio_field_sha256')!=field_hash(scene):raise ValueError('RF hash mismatch')
    return scene,hashlib.sha256(payload).hexdigest()


def make_trial(scene,field,case,policy,model_path,timeout,split='pilot'):
    if policy not in POLICIES:raise ValueError('Unknown policy')
    scene=copy.deepcopy(scene);scene['robot']['position']=[*case['start'],.3]
    scene['robot']['yaw_rad']=0.;scene['rx']['mode']='husky';scene['radio']['period_s']=.25
    config={'continue_mission':True,'mission_policy':policy if policy in ('gpr_cost','learned') else 'direct',
        'policy_model':model_path,'recovery_enabled':policy=='reactive',
        'q_safe_dbm':-47.,'loss_policy':'responsive','monitor_window_s':.5,'stale_s':1.5,
        'hysteresis_db':1.,'degraded_s':.5,'stable_s':1.,'max_sample_travel_m':.5,
        'timeout_s':timeout,'bounds':[-7,-6,7,6],'grid_step_m':1.,'save_cir':False,
        'require_shadow_loss':False,'shadow_goal':None}
    return {'name':field+'-'+case['id']+'-'+policy,'world':'shadow','scene':scene,
            'route':[case['goal']],'config':config,'split':split}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--url',default='http://127.0.0.1:8010')
    p.add_argument('--archive',type=Path,default=Path('research/coverage-fields.zip'))
    p.add_argument('--model',default='research/coverage-study/model.json')
    p.add_argument('--field',default='coverage11-a');p.add_argument('--case',default='passages')
    p.add_argument('--policies',nargs='+',choices=POLICIES,default=POLICIES)
    p.add_argument('--repeats',type=int,default=1);p.add_argument('--timeout',type=float,default=180.)
    p.add_argument('--output',type=Path,required=True);args=p.parse_args()
    if not 1<=args.repeats<=100:p.error('repeats must be 1..100')
    model_path=Path(args.model).resolve()
    if not model_path.is_relative_to(ROOT.resolve()):p.error('Model must be in the checkout')
    model=json.loads(model_path.read_text());case=next((c for c in model['cases'] if c['id']==args.case),None)
    if not case:p.error('Case is not declared in the model')
    scene,reference_hash=scene_only(args.archive,args.field)
    split=next((key for key,fields in model['splits'].items() if args.field in fields),'pilot')
    args.output.mkdir(parents=True,exist_ok=True)
    if (args.output/'attempts.jsonl').exists():p.error('Output already has attempts; choose a new directory')
    api=API(args.url);results=[]
    for repeat in range(args.repeats):
        for policy in args.policies:
            trial=make_trial(scene,args.field,case,policy,str(model_path.relative_to(ROOT)),args.timeout,split)
            try:
                result=run_trial(api,trial,'B1',0,repeat,args.output,reuse=False,ready_timeout=120)
            except Exception as error:
                result={'status':'SETUP_FAILED','reason':str(error),'metrics':{},'config':trial['config']}
            result.update(evaluation_policy=policy,repeat=repeat,field=args.field,case=args.case)
            results.append(result)
            with (args.output/'attempts.jsonl').open('a') as f:f.write(json.dumps(result,allow_nan=False)+'\n')
    (args.output/'summary.json').write_text(json.dumps({'field':args.field,'case':case,'reference_sha256':reference_hash,
        'model_sha256':hashlib.sha256(model_path.read_bytes()).hexdigest(),'attempts':results},indent=2,allow_nan=False)+'\n')
    keys=('field','case','evaluation_policy','repeat','experiment_id','status','reason','success',
          'duration_sim_s','outage_s','longest_outage_s','path_length_m','return_count','replans',
          'observation_count','additional_measurements','exploration_cost_m')
    with (args.output/'attempts.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=keys,lineterminator='\n');writer.writeheader()
        for result in results:
            row={**result,**result.get('metrics',{})};writer.writerow({key:row.get(key) for key in keys})
    print('Saved attempts, including failures, to',args.output)

if __name__=='__main__':main()
