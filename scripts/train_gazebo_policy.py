#!/usr/bin/env python3
"""Train a waypoint policy on actual Gazebo/Nav2/Sionna missions, sequentially."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys
import zipfile
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app.coverage_planner import load_policy
from scripts.run_coverage_campaign import scene_only,make_trial
from scripts.run_experiments import API,run_trial


def score_record(manifest,archive,goal):
    """Use only recorded Gazebo poses, acquired Sionna RSSI and elapsed sim time."""
    metrics=manifest.get('metrics',{})
    with zipfile.ZipFile(archive) as z:
        names=[n for n in z.namelist() if n.endswith('/timeline.jsonl')]
        if len(names)!=1:raise ValueError('No unique timeline in physical episode')
        events=[json.loads(line) for line in z.read(names[0]).splitlines()]
    poses=[e['pose']['position'][:2] for e in events if e['kind']=='pose']
    observations=[e for e in events if e['kind']=='observation']
    if not poses or not observations or any(k not in metrics for k in ('duration_sim_s','outage_s','path_length_m')):
        raise ValueError('Episode lacks pose, radio observations or timing metrics')
    progress=math.dist(poses[0],goal)-math.dist(poses[-1],goal)
    elapsed=float(metrics['duration_sim_s']);outage=float(metrics['outage_s']);length=float(metrics['path_length_m'])
    if not all(math.isfinite(v) and v>=0 for v in (elapsed,outage,length)):
        raise ValueError('Invalid recorded physical metrics')
    success=bool(metrics.get('success'))
    # The terminal term dominates time/outage at the supported mission budgets,
    # so a quick failure cannot beat an expensive successful mission.
    reward=(5000. if success else -5000.)+progress-.5*elapsed-outage-.05*length
    return {'reward':reward,'success':success,'progress_m':progress,'duration_sim_s':elapsed,
            'outage_s':outage,'path_length_m':length,'observations':len(observations)}


def train(args):
    base_path=Path(args.base).resolve();output=args.output.resolve()
    if not base_path.is_relative_to(ROOT) or not output.is_relative_to(ROOT):
        raise ValueError('Model and output must be inside the checkout')
    template,base_sha=load_policy(str(base_path.relative_to(ROOT)))
    split=template['splits']
    default_train=[];seen=set()
    for field in split['train']:
        family=field.rsplit('-',1)[0]
        if family not in seen:default_train.append(field);seen.add(family)
        if len(default_train)==2:break
    train_fields=args.train_fields or default_train
    val_fields=args.validation_fields or split['validation'][:1]
    train_geo={f.rsplit('-',1)[0] for f in train_fields};val_geo={f.rsplit('-',1)[0] for f in val_fields}
    test_geo={f.rsplit('-',1)[0] for f in split['test']}
    if train_geo & val_geo or (train_geo|val_geo)&test_geo:
        raise ValueError('Physical training/validation geometries must be disjoint from test')
    if not set(train_fields)<=set(split['train']) or not set(val_fields)<=set(split['validation']):
        raise ValueError('Physical fields must remain in the model declared split')
    if len(train_geo)<2:raise ValueError('Physical training needs at least two geometries')
    case=next((c for c in template['cases'] if c['id']==args.case),None)
    if case is None:raise ValueError('Case must be declared before training')
    fields={name:scene_only(args.archive,name) for name in train_fields+val_fields}
    def geometry(scene):
        boxes=sorted((o['center'],o['size'],o['yaw_rad']) for o in scene['objects'])
        return hashlib.sha256(json.dumps(boxes,separators=(',',':')).encode()).hexdigest()
    train_hashes={geometry(fields[name][0]) for name in train_fields}
    val_hashes={geometry(fields[name][0]) for name in val_fields}
    # Test geometry is allowed, but scene_only never reads its radio samples.
    test_hashes={geometry(scene_only(args.archive,name)[0]) for name in split['test']}
    if train_hashes & val_hashes or (train_hashes|val_hashes)&test_hashes:
        raise ValueError('Physical train/validation/test share an identical geometry')
    output.mkdir(parents=True,exist_ok=True)
    attempts_file=output/'physical-attempts.jsonl';config_file=output/'training-config.json'
    run_config={'base_model_sha256':base_sha,'seed':args.seed,'population':args.population,
        'generations':args.generations,'initial_sigma':args.initial_sigma,'train_fields':train_fields,
        'validation_fields':val_fields,'case':case,'timeout_s':args.timeout,'recovery':args.recovery,
        'references':{name:fields[name][1] for name in fields},
        'trainer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if attempts_file.exists():
        if not args.resume:raise ValueError('Use a fresh output directory or --resume')
        if not config_file.exists() or json.loads(config_file.read_text())!=run_config:
            raise ValueError('Resume configuration or source differs from the original run')
        previous=[json.loads(line) for line in attempts_file.read_text().splitlines() if line]
    else:
        if args.resume:raise ValueError('No saved attempts to resume')
        config_file.write_text(json.dumps(run_config,indent=2)+'\n');previous=[]
    candidate_root=ROOT/'.runtime'/'models';candidate_root.mkdir(parents=True,exist_ok=True)
    run_id=hashlib.sha256(str(output).encode()).hexdigest()[:10]
    api=API(args.url);rng=np.random.default_rng(args.seed)
    center=np.array(template['weights'],dtype=float);scale=np.full(len(center),args.initial_sigma)
    history=[];best=None
    def run(weights,field,generation,candidate,phase):
        model=copy.deepcopy(template);model['weights']=weights.tolist()
        relative=f'.runtime/models/physical-{run_id}-{generation:03d}-{candidate:03d}-{phase}.json'
        content=json.dumps(model,indent=2)+'\n'
        (ROOT/relative).write_text(content)
        candidates_dir=output/'candidates';candidates_dir.mkdir(exist_ok=True)
        (candidates_dir/Path(relative).name).write_text(content)
        candidate_sha=hashlib.sha256(content.encode()).hexdigest()
        matching=[row for row in previous if row.get('phase')==phase and row.get('field')==field and
                  row.get('generation')==generation and row.get('candidate')==candidate and
                  row.get('candidate_sha256')==candidate_sha and 'reward' in row]
        if matching:
            row=matching[-1]
            if not (output/(row['experiment_id']+'.zip')).is_file():
                raise ValueError('Cannot resume: a recorded physical episode archive is missing')
            print('Reusing recorded physical episode '+row['experiment_id'],flush=True)
            return row
        scene,digest=fields[field]
        trial=make_trial(scene,field,case,'learned',relative,args.timeout,phase)
        # In continue mode the policy replans at each waypoint even during a
        # short outage. Reactive mode uses the existing return state machine.
        trial['config']['recovery_enabled']=args.recovery=='reactive'
        try:
            result=run_trial(api,trial,'B1',0,0,output,reuse=False,ready_timeout=120)
            identity=result.get('experiment_id');archive=output/(str(identity)+'.zip')
            if not identity or not archive.exists():raise RuntimeError(result.get('reason','No physical episode archive'))
            measured=score_record(result,archive,case['goal'])
            row={'phase':phase,'generation':generation,'candidate':candidate,'field':field,
                 'experiment_id':identity,'status':result['status'],'reference_sha256':digest,
                 'candidate_sha256':candidate_sha,
                 'software':result.get('software',{}),'navigation_software':result.get('navigation_software',{}),**measured}
        except Exception as error:
            row={'phase':phase,'generation':generation,'candidate':candidate,'field':field,
                 'status':'SETUP_OR_RUN_FAILED','reason':str(error),'reference_sha256':digest}
            with attempts_file.open('a') as f:f.write(json.dumps(row)+'\n')
            raise RuntimeError('Physical training stopped; failed attempt saved: '+str(error)) from error
        with attempts_file.open('a') as f:f.write(json.dumps(row,allow_nan=False)+'\n')
        previous.append(row)
        print(json.dumps(row),flush=True);return row
    for generation in range(args.generations):
        candidates=[center.copy()]+[center+rng.normal(size=len(center))*scale for _ in range(args.population-1)]
        scores=[]
        for index,weights in enumerate(candidates):
            scores.append(float(np.mean([run(weights,f,generation,index,'train')['reward'] for f in train_fields])))
        order=np.argsort(scores)[::-1];elite=np.array([candidates[i] for i in order[:max(2,args.population//3)]])
        center=elite.mean(axis=0);scale=np.maximum(.05,elite.std(axis=0))
        winner=int(order[0]);candidate=candidates[winner]
        val=float(np.mean([run(candidate,f,generation,winner,'validation')['reward'] for f in val_fields]))
        history.append({'generation':generation,'candidate':winner,'train_reward':scores[winner],'validation_reward':val,
                        'candidate_scores':scores})
        if best is None or val>best[0]:best=(val,candidate.copy(),generation,winner)
    final=copy.deepcopy(template);final['weights']=best[1].tolist()
    final['physical_training']={'source':'Gazebo Husky / Nav2 / Sionna RT online','base_model_sha256':base_sha,
        'seed':args.seed,'population':args.population,'generations':args.generations,'initial_sigma':args.initial_sigma,
        'train_fields':train_fields,'validation_fields':val_fields,'heldout_test_fields':split['test'],
        'case':case,'timeout_s':args.timeout,'recovery_behavior':args.recovery,
        'selected_generation':best[2],'selected_candidate':best[3],
        'training_log':history,'reward':'5000 success else -5000 + distance progress - 0.5*sim_seconds - outage_seconds - 0.05*path_metres',
        'attempts_file':'physical-attempts.jsonl','trainer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (output/'model.json').write_text(json.dumps(final,indent=2,allow_nan=False)+'\n')
    print('Physical training completed:',output/'model.json',flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--url',default='http://127.0.0.1:8010')
    p.add_argument('--archive',type=Path,default=Path('research/coverage-fields.zip'))
    p.add_argument('--base',default='research/coverage-study/model.json');p.add_argument('--output',type=Path,required=True)
    p.add_argument('--train-fields',nargs='+');p.add_argument('--validation-fields',nargs='+')
    p.add_argument('--case',default='short-gap');p.add_argument('--seed',type=int,default=911)
    p.add_argument('--population',type=int,default=3);p.add_argument('--generations',type=int,default=1)
    p.add_argument('--initial-sigma',type=float,default=.35);p.add_argument('--timeout',type=float,default=60.)
    p.add_argument('--recovery',choices=('continue','reactive'),default='continue')
    p.add_argument('--resume',action='store_true',help='Resume a matching interrupted training run')
    args=p.parse_args()
    if args.population<3 or args.generations<1 or not .01<=args.initial_sigma<=3 or not 5<=args.timeout<=1800:
        p.error('Invalid training budget')
    train(args)

if __name__=='__main__':main()
