#!/usr/bin/env python3
"""Train/evaluate waypoint policy on predeclared Sionna fields and mission cases."""
import argparse
import csv
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import sys
import numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.grid_mission_study import CONFIG, METHODS, SOURCE_FILES, World, episode, validate_splits

CASES=[{'id':'passages','start':[7.,-6.],'goal':[-2.,6.]},
       {'id':'short-gap','start':[-7.,4.],'goal':[-1.,5.]},
       {'id':'south-route','start':[4.,-5.],'goal':[-3.,5.]},
       {'id':'shadow-goal','start':[5.,-5.],'goal':[4.,3.]}]
SPLITS={'train':[f'coverage{i:02d}-{v}' for i in range(1,9) for v in ('a','b')],
        'validation':[f'coverage{i:02d}-{v}' for i in (9,10) for v in ('a','b')],
        'test':[f'coverage{i:02d}-{v}' for i in (11,12) for v in ('a','b')]}


def load_cases(path):
    cases=json.loads(path.read_text()) if path else CASES
    if not isinstance(cases,list) or not cases:raise ValueError('Cases must be a nonempty list')
    ids=set()
    for case in cases:
        if set(case)!={'id','start','goal'} or not case['id'].replace('-','').isalnum() or case['id'] in ids:
            raise ValueError('Invalid or duplicate case')
        if any(len(case[k])!=2 or not all(np.isfinite(v) for v in case[k]) for k in ('start','goal')):
            raise ValueError('Case points must be finite XY pairs')
        ids.add(case['id'])
    return cases


def worlds(archive, fields, cfg, cases):
    result=[]
    for field in fields:
        for case in cases:
            task=dict(cfg,start=case['start'],goal=case['goal'])
            result.append((case['id'],World(archive,field,task)))
    return result


def source_hashes():return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in SOURCE_FILES}


def train(args):
    split=json.loads(args.splits.read_text()) if args.splits else SPLITS
    if set(split)!={'train','validation','test'}:raise ValueError('Need train, validation and test splits')
    validate_splits(split);cases=load_cases(args.cases);cfg=dict(CONFIG,max_steps=args.max_steps)
    train_set=worlds(args.archive,split['train'],cfg,cases)
    validation=worlds(args.archive,split['validation'],cfg,cases)
    train_geo={w.geometry_sha256 for _,w in train_set};val_geo={w.geometry_sha256 for _,w in validation}
    if train_geo & val_geo:raise ValueError('Train and validation geometries overlap')
    rng=np.random.default_rng(args.seed);center=np.array([2.,.3,-.2,-1.,0.,0.,0.,0.,0.,0.]);scale=np.ones(10)*.6
    best=None;log=[]
    for generation in range(args.generations):
        candidates=[center.copy()]+[center+rng.normal(size=10)*scale for _ in range(args.population-1)]
        scores=[float(np.mean([episode(w,'learned',candidate)[0]['reward'] for _,w in train_set])) for candidate in candidates]
        order=np.argsort(scores)[::-1];elite=np.array([candidates[i] for i in order[:max(2,args.population//3)]])
        center=elite.mean(axis=0);scale=np.maximum(.1,elite.std(axis=0))
        candidate=candidates[order[0]]
        val=float(np.mean([episode(w,'learned',candidate)[0]['reward'] for _,w in validation]))
        log.append({'generation':generation,'train_reward':scores[order[0]],'validation_reward':val})
        if best is None or val>best[0]:best=(val,candidate.copy(),generation)
        print(json.dumps(log[-1]),flush=True)
    model={'format_version':1,'algorithm':'cross_entropy_linear_waypoint_policy','weights':best[1].tolist(),
        'selected_generation':best[2],'seed':args.seed,'population':args.population,'generations':args.generations,
        'configuration':cfg,'splits':split,'cases':cases,'validation_mean_reward':best[0],'training_log':log,
        'python':platform.python_version(),'versions':{x:importlib.metadata.version(x) for x in ('numpy','scipy','scikit-learn')},
        'source_sha256':source_hashes(),'trainer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'references':{w.field:w.reference_sha256 for _,w in train_set+validation},
        'training_geometry_sha256':sorted(train_geo|val_geo)}
    args.model.parent.mkdir(parents=True,exist_ok=True);args.model.write_text(json.dumps(model,indent=2)+'\n')


def evaluate(args):
    model=json.loads(args.model.read_text());validate_splits(model['splits'])
    if model['source_sha256']!=source_hashes() or model['trainer_sha256']!=hashlib.sha256(Path(__file__).read_bytes()).hexdigest():
        raise ValueError('Model source hashes differ')
    tasks=worlds(args.archive,model['splits'][args.split],model['configuration'],model['cases'])
    if args.split=='test' and any(w.geometry_sha256 in model['training_geometry_sha256'] for _,w in tasks):
        raise ValueError('Held-out geometry occurs in training or validation')
    args.output.mkdir(parents=True,exist_ok=True);rows=[]
    for case,world in tasks:
        for method in METHODS:
            row,trace=episode(world,method,np.array(model['weights']),True)
            row={'case':case,**row};rows.append(row)
            with (args.output/f'{world.field}-{case}-{method}.jsonl').open('w') as f:
                for event in trace:f.write(json.dumps(event,allow_nan=False)+'\n')
            print(json.dumps(row),flush=True)
    with (args.output/'episodes.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=rows[0].keys(),lineterminator='\n');writer.writeheader();writer.writerows(rows)
    summary={'split':args.split,'model_sha256':hashlib.sha256(args.model.read_bytes()).hexdigest(),
        'fields':{w.field:{'reference_sha256':w.reference_sha256,'geometry_sha256':w.geometry_sha256} for _,w in tasks},
        'cases':model['cases'],'episodes':rows,
        'limitations':['Sionna grid lookups; not live radio','grid motion, not Gazebo/Nav2',
                       'two transmitter variants per geometry are dependent']}
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',type=Path,default=Path('research/coverage-fields.zip'))
    sub=p.add_subparsers(dest='command',required=True)
    t=sub.add_parser('train');t.add_argument('--model',type=Path,required=True);t.add_argument('--cases',type=Path)
    t.add_argument('--splits',type=Path);t.add_argument('--seed',type=int,default=137)
    t.add_argument('--population',type=int,default=8);t.add_argument('--generations',type=int,default=4)
    t.add_argument('--max-steps',type=int,default=45);t.set_defaults(func=train)
    e=sub.add_parser('evaluate');e.add_argument('--model',type=Path,required=True);e.add_argument('--split',choices=('train','validation','test'),required=True)
    e.add_argument('--output',type=Path,required=True);e.set_defaults(func=evaluate)
    args=p.parse_args()
    if args.command=='train' and (args.population<3 or args.generations<1 or args.max_steps<1):p.error('Invalid training budget')
    args.func(args)

if __name__=='__main__':main()
