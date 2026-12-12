#!/usr/bin/env python3
"""Causal, discrete research prototype using archived Sionna samples, not Gazebo/Nav2."""
import argparse
import csv
import hashlib
import importlib.metadata
import json
import math
import os
from pathlib import Path
import platform
import sys
import time
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.radio_maps import RadioMap
from scripts.audit_radio_routes import read_reference, graph

ARCHIVE = Path('examples/experiments/shadow-benchmark/baseline-100.zip')
SPLITS = {'train': ('shadow','office','warehouse'), 'validation': ('district',), 'test': ('courtyard',)}
METHODS = ('geometric', 'reactive', 'gpr_cost', 'learned')
SOURCE_FILES = ('scripts/grid_mission_study.py','scripts/audit_radio_routes.py','app/radio_maps.py',
                'app/navigation.py','app/scenario.py','app/datasets.py')
CONFIG = {'start': [4.,-5.], 'goal': [-3.,5.], 'height_m': .83228, 'clearance_m': .5,
          'q_dbm': -47., 'step_s': 2., 'max_steps': 45, 'gpr_noise_db': 8., 'beta': 0.5,
          'radio_cost': .7, 'reward_goal': 50., 'reward_fail': -20., 'reward_progress': 1.,
          'reward_step': -1., 'reward_no_link': -2., 'reward_revisit': -.05,
          'history_cap': 30}


class World:
    def __init__(self, archive, field, cfg):
        self.field=field; self.config=cfg
        manifest, scene, rows, digest = read_reference(archive,field)
        self.reference_sha256=digest; self.field_sha256=manifest['radio_field_sha256']
        geometry=sorted((o['center'],o['size'],o['yaw_rad']) for o in scene['objects'])
        self.geometry_sha256=hashlib.sha256(json.dumps(geometry,separators=(',',':')).encode()).hexdigest()
        self.tx=scene['tx']['position']; self.step=float(manifest['parameters']['step_m'])
        rows, self.coords, lookup, ei, ej=graph(scene,rows,cfg['height_m'],self.step,cfg['clearance_m'])
        # Oracle values are held exclusively by the environment. Policies receive
        # observations assembled after a measurement at the current cell.
        self._radio=[r['rssi_dbm'] for r in rows]
        self.start=lookup[tuple(cfg['start'])]; self.goal=lookup[tuple(cfg['goal'])]
        self.neighbors=[[] for _ in rows]
        for i,j in zip(ei,ej): self.neighbors[i].append(j)
        self.neighbors=[sorted(v) for v in self.neighbors]
        graph_matrix=csr_matrix((np.ones(len(ei))*self.step,(ei,ej)),shape=(len(rows),len(rows)))
        self.dist=dijkstra(graph_matrix,indices=self.goal,directed=False)
        if not math.isfinite(self.dist[self.start]): raise ValueError('Goal is geometrically unreachable: '+field)

    def sample(self, index):
        return self._radio[index]


class PublicWorld:
    """Geometry and transmitter metadata exposed to a decision maker, no RF oracle."""
    def __init__(self, world):
        for key in ('field','config','tx','step','coords','start','goal','neighbors','dist'):
            setattr(self,key,getattr(world,key))


def posterior(world, observed, current):
    points=[[x,y,world.config['height_m']] for x,y in world.coords]
    model=RadioMap('GPR-pathloss',world.tx,noise_db=world.config['gpr_noise_db']).fit(observed[-world.config['history_cap']:])
    mean,std=model.predict(points)
    # With no finite readings all cells are explicitly unknown.
    if mean[0] is None:
        return np.full(len(points),-80.),np.full(len(points),40.)
    return np.asarray(mean),np.asarray(std)


def choose(world, method, state, weights=None):
    """Only state (available history and GPR), static geometry and policy weights."""
    cur=state['index']; options=world.neighbors[cur]; d=world.dist; cfg=world.config
    if not options: return None,'no_geometric_neighbor'
    if method=='reactive' and state['recovering']:
        # Follow the actual trajectory backwards towards the last measured good cell.
        trail=state['return_trail']
        if trail: return trail[-1],'return_to_measured_good'
    if method in ('geometric','reactive'):
        return min(options,key=lambda j:(d[j],j)),'shortest_geometry'
    mu,sigma=state['mu'],state['sigma']; q=cfg['q_dbm']; visits=state['visits']
    if method=='gpr_cost':
        # Replan a global shortest route on GPR lower confidence bound; geometry only.
        lower=mu-cfg['beta']*sigma
        risk=np.clip((q-lower)/20.,0.,3.)
        ii=[];jj=[];vv=[]
        for i,nb in enumerate(world.neighbors):
            for j in nb:
                ii.append(i);jj.append(j);vv.append(world.step*(1+cfg['radio_cost']*risk[j]))
        matrix=csr_matrix((vv,(ii,jj)),shape=(len(d),len(d)))
        _,prev=dijkstra(matrix,indices=cur,return_predecessors=True)
        v=world.goal
        if prev[v]<0:return None,'unreachable'
        while prev[v]!=cur: v=int(prev[v])
        return int(v),'gpr_cost_replan'
    if method!='learned':raise ValueError('Unknown policy')
    last=state['last_signal']; current_signal=-80. if last is None else last
    candidates=[]
    for j in options:
        # Includes geometry, direction/progress, posterior mean/uncertainty,
        # visited/observed mask, current/recent signal, age, outage and budget.
        recent=state['recent']
        recent_mean=np.mean(recent) if recent else -80.
        features=np.array([(d[cur]-d[j])/world.step, np.clip((mu[j]-q)/20,-3,3),
            min(sigma[j]/40,2), min(visits[j],5)/5, float(j in state['measured']),
            np.clip((current_signal-q)/20,-3,3)*(d[cur]-d[j])/world.step,
            np.clip((recent_mean-q)/20,-3,3)*np.clip((mu[j]-q)/20,-3,3),
            min(state['age'],10)/10*min(sigma[j]/40,2),
            min(state['outage'],10)/10*np.clip((mu[j]-q)/20,-3,3),
            state['remaining']/cfg['max_steps']*(d[cur]-d[j])/world.step])
        candidates.append((float(np.dot(weights,features)), -j,j))
    return max(candidates)[2], 'learned_waypoint'


def episode(world, method, weights=None, keep_trace=False):
    public=PublicWorld(world)
    cfg=world.config; cur=world.start; visits=np.zeros(len(world.coords),dtype=int)
    history=[]; measured=set(); recent=[]; trail=[]; recovering=False; return_trail=[]
    outage=longest=total_bad=returns=replans=0; reward=0.; trace=[]; age=0; last_signal=None
    # Each fresh episode starts with no history; current cell is measured first.
    for t in range(cfg['max_steps']+1):
        value=world.sample(cur); visits[cur]+=1; measured.add(cur)
        if value is not None:
            age=0; last_signal=value; recent=(recent+[value])[-4:]
            history.append({'position_m':[*world.coords[cur],cfg['height_m']], 'rssi_dbm':value})
        else: age+=1
        bad=value is None or value<cfg['q_dbm']
        outage=outage+1 if bad else 0
        if cur==world.goal:
            reward+=cfg['reward_goal']; status='success'
            trace.append({'step':t,'position_m':world.coords[cur],'rssi_dbm':value,'mode':'goal','action':None,'reward_total':reward})
            break
        if t==cfg['max_steps']:
            reward+=cfg['reward_fail'];status='timeout'
            trace.append({'step':t,'position_m':world.coords[cur],'rssi_dbm':value,'mode':'timeout','action':None,'reward_total':reward})
            break
        if method=='reactive':
            if bad and not recovering:
                # Position history includes the last good point; a missing good
                # point cannot be invented as a target.
                good_idx=next((i for i in range(len(trail)-1,-1,-1) if trail[i][1]),None)
                if good_idx is not None:
                    return_trail=[p for p,_ in trail[good_idx:]][::-1]
                    recovering=True;returns+=1
            elif not bad and recovering:
                recovering=False; return_trail=[]; trail=[]
        state={'index':cur,'visits':visits,'measured':measured,'last_signal':last_signal,
               'recent':recent,'age':age,'outage':outage,'remaining':cfg['max_steps']-t,
               'recovering':recovering,'return_trail':return_trail}
        if method in ('gpr_cost','learned'):
            state['mu'],state['sigma']=posterior(public,history,cur)
        nxt,action=choose(public,method,state,weights)
        if nxt is None:
            reward+=cfg['reward_fail'];status='unreachable'
            trace.append({'step':t,'position_m':world.coords[cur],'rssi_dbm':value,'mode':'failed','action':action,'reward_total':reward})
            break
        if method=='reactive' and recovering and return_trail:
            return_trail.pop()
        elif method=='reactive': trail.append((cur,not bad))
        replans+=1
        # Signal at the departure point represents the following time interval.
        total_bad+=int(bad);longest=max(longest,outage)
        increment=cfg['reward_progress']*(world.dist[cur]-world.dist[nxt])+cfg['reward_step']
        increment+=cfg['reward_no_link']*int(bad)+cfg['reward_revisit']*int(visits[nxt]>0)
        reward+=increment
        trace.append({'step':t,'time_s':t*cfg['step_s'],'position_m':world.coords[cur],
                      'rssi_dbm':value,'mode':'return' if recovering else 'mission',
                      'action':action,'next_position_m':world.coords[nxt],
                      'available_measurements':len(history),'outage_steps':outage,'reward_total':reward})
        cur=nxt
    steps=t
    result={'field':world.field,'method':method,'status':status,'success':status=='success',
            'time_s':steps*cfg['step_s'],'path_length_m':steps*world.step,
            'outage_s':total_bad*cfg['step_s'],'longest_outage_s':longest*cfg['step_s'],
            'returns':returns,'replans':replans,'additional_measurements':0,
            'measurements':t+1,'exploration_cost_m':0.,
            'excess_path_m':max(0.,steps*world.step-world.dist[world.start]),'reward':round(float(reward),6)}
    return result,trace if keep_trace else None


def default_fields(split):
    return [family+'-'+suffix for family in SPLITS[split] for suffix in ('a','b')]


def validate_splits(splits):
    # The field suffix identifies the Tx variant; the prefix names a geometry.
    families={}
    for split,fields in splits.items():
        if not fields:raise ValueError('Empty split: '+split)
        for field in fields:
            if '-' not in field:raise ValueError('Fields must have geometry-variant names')
            family=field.rsplit('-',1)[0]
            if family in families and families[family]!=split:
                raise ValueError('Geometry occurs in multiple splits: '+family)
            families[family]=split


def train(args):
    cfg=dict(CONFIG); cfg['max_steps']=args.max_steps
    splits={s:getattr(args,s+'_fields') or default_fields(s) for s in SPLITS}
    validate_splits(splits)
    train_worlds=[World(args.archive,f,cfg) for f in splits['train']]
    validation=[World(args.archive,f,cfg) for f in splits['validation']]
    if {w.geometry_sha256 for w in train_worlds} & {w.geometry_sha256 for w in validation}:
        raise ValueError('Train and validation contain the same geometry')
    rng=np.random.default_rng(args.seed)
    center=np.array([2.,.3,-.2,-1.,0.,0.,0.,0.,0.,0.]);scale=np.ones(len(center))*.6
    best=None; log=[]
    for generation in range(args.generations):
        candidates=[center.copy()]+[center+rng.normal(size=len(center))*scale for _ in range(args.population-1)]
        scores=[]
        for weights in candidates:
            results=[episode(w,'learned',weights)[0]['reward'] for w in train_worlds]
            scores.append(float(np.mean(results)))
        order=np.argsort(scores)[::-1]; elite=np.array([candidates[i] for i in order[:max(2,args.population//3)]])
        center=elite.mean(axis=0);scale=np.maximum(.1,elite.std(axis=0))
        # Validation chooses among the generation winners, never test.
        candidate=candidates[order[0]]
        val=float(np.mean([episode(w,'learned',candidate)[0]['reward'] for w in validation]))
        log.append({'generation':generation,'train_reward':scores[order[0]],'validation_reward':val})
        if best is None or val>best[0]:best=(val,candidate.copy(),generation)
        print(json.dumps(log[-1]),flush=True)
    model={'format_version':1,'algorithm':'cross_entropy_linear_waypoint_policy',
           'weights':best[1].tolist(),'selected_generation':best[2], 'seed':args.seed,
           'population':args.population,'generations':args.generations,'configuration':cfg,
           'splits':splits,'validation_mean_reward':best[0], 'training_log':log,
           'python':platform.python_version(),'versions':{x:importlib.metadata.version(x) for x in ('numpy','scipy','scikit-learn')},
           'source_sha256':{name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in SOURCE_FILES},
           'references':{w.field:w.reference_sha256 for w in train_worlds+validation},
           'training_geometry_sha256':sorted({w.geometry_sha256 for w in train_worlds+validation})}
    args.model.parent.mkdir(parents=True,exist_ok=True);args.model.write_text(json.dumps(model,indent=2)+'\n')


def evaluate(args):
    model=json.loads(args.model.read_text());cfg=dict(model['configuration'])
    validate_splits(model['splits'])
    if model['source_sha256']!={name:hashlib.sha256(Path(name).read_bytes()).hexdigest() for name in SOURCE_FILES}:
        raise ValueError('Model source hash differs')
    if (args.start or args.goal) and not args.fields:
        raise ValueError('Start/goal overrides require explicit --fields and are custom evaluations')
    if args.start:cfg['start']=args.start
    if args.goal:cfg['goal']=args.goal
    fields=args.fields or model['splits'][args.split]
    worlds=[World(args.archive,field,cfg) for field in fields]; weights=np.array(model['weights'])
    if not args.fields and args.split=='test' and any(w.geometry_sha256 in model['training_geometry_sha256'] for w in worlds):
        raise ValueError('Test geometry matches a train or validation geometry')
    args.output.mkdir(parents=True,exist_ok=True);rows=[]
    for world in worlds:
        for method in METHODS:
            result,trace=episode(world,method,weights,True);rows.append(result)
            with (args.output/(world.field+'-'+method+'.jsonl')).open('w') as out:
                for row in trace:out.write(json.dumps(row,allow_nan=False)+'\n')
            print(json.dumps(result),flush=True)
    with (args.output/'episodes.csv').open('w',newline='') as out:
        writer=csv.DictWriter(out,fieldnames=rows[0].keys(),lineterminator='\n');writer.writeheader();writer.writerows(rows)
    summary={'split':'custom' if args.fields else args.split,'configuration':cfg,'model_sha256':hashlib.sha256(args.model.read_bytes()).hexdigest(),
             'reference_sha256':{w.field:w.reference_sha256 for w in worlds},'episodes':rows,
             'limitations':['Sionna archived grid lookup, not live Sionna','grid motion, not Nav2 or Gazebo',
                            'transmitter variants share a geometry','one deterministic start and goal per field']}
    (args.output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',type=Path,default=ARCHIVE)
    sub=p.add_subparsers(dest='command',required=True)
    t=sub.add_parser('train');t.add_argument('--seed',type=int,default=42);t.add_argument('--population',type=int,default=6)
    t.add_argument('--generations',type=int,default=2);t.add_argument('--max-steps',type=int,default=45)
    for split in SPLITS:t.add_argument('--'+split+'-fields',nargs='+',help='Fields named geometry-Txvariant')
    t.add_argument('--model',type=Path,required=True);t.set_defaults(func=train)
    e=sub.add_parser('evaluate');e.add_argument('--split',choices=('train','validation','test'),required=True)
    e.add_argument('--fields',nargs='+',help='Explicit fields in the archive; report as custom, never as held-out test')
    e.add_argument('--start',type=float,nargs=2,help='Custom start (requires --fields)')
    e.add_argument('--goal',type=float,nargs=2,help='Custom goal (requires --fields)')
    e.add_argument('--model',type=Path,required=True);e.add_argument('--output',type=Path,required=True);e.set_defaults(func=evaluate)
    args=p.parse_args()
    if args.command=='train' and (args.population<3 or args.generations<1 or args.max_steps<1):p.error('population >= 3, generations and max-steps >= 1')
    args.func(args)

if __name__=='__main__':main()
