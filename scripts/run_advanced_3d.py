#!/usr/bin/env python3
"""Run one real Gazebo/Nav2/Sionna advanced mission in a cluttered scene."""
import argparse
import copy
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app.navigation import free
from app.scenario import normalize
from scripts.run_coverage_campaign import scene_only,make_trial
from scripts.run_experiments import API,run_trial


def hard_scene(field,layout):
    scene,_=scene_only(ROOT/'research/coverage-fields.zip',field)
    boxes=[(-5.,0.,.7,3.),(-5.,-5.4,2.,.5),(-2.,-5.2,.8,1.1),
           (1.,-5.5,.8,.8),(6.,-.5,.8,2.),(-3.,5.8,1.5,.6),
           (1.,5.8,1.2,.6),(5.,5.8,1.2,.6)]
    for i,(x,y,w,h) in enumerate(boxes):
        if layout==2:x+=.25 if i%2 else -.25
        scene['objects'].append({'id':f'clutter-{i}','label':f'Склад {i+1}',
            'center':[x,y,1.25],'size':[w,h,2.5],'yaw_rad':0.,
            'material':'metal' if i%3==0 else 'concrete','thickness_m':.2})
    scene['name']=f'hard-district-{layout}-{field}'
    return normalize(scene)


def trial_spec(field,layout,mode,timeout,policy='gpr_cost',enforce=False,priority_order=False,mission='survey'):
    scene=hard_scene(field,layout)
    start=[-7.,4.] if mission=='survey' else [5.,-5.]
    route=([[-5.,4.,0.],[-3.,4.,0.],[-1.,5.,1.57079632679]] if mission=='survey' else
           [[4.,-3.,1.57079632679],[4.,3.,1.57079632679],[-3.,4.,3.14159265359]])
    case={'id':'advanced-multigoal','start':start, 'goal':route[-1][:2]}
    for point in [start]+[p[:2] for p in route]:
        if not free(scene,*point,.56):raise ValueError(f'Blocked mission point: {point}')
    trial=make_trial(scene,field,case,'gpr_cost' if policy=='gpr_strict' else policy,'research/coverage-3d/model.json',timeout,'test')
    trial['config']['mission_policy']=policy
    trial['name']=f'hard-district-{layout}-{mode}'
    # The final target's requested heading follows the last northbound segment.
    trial['route']=route
    cfg=trial['config'];cfg.update(packet_model=True,packet_seed=911,
        outage_budget_s=20.,continuous_outage_budget_s=10.,enforce_outage_budget=enforce,
        stale_s=3.5,max_sample_travel_m=1.0,
        uncertainty_beta=1.,exploration_every=3 if mode=='explore' else 0)
    if mode in ('dynamic','relay','explore'):
        cfg['tx_changes']=[{'at_s':5.,'position':[-6.,-3.,1.5]}]
    if mode in ('relay','explore'):cfg['relay_position']=[-4.,3.,1.5]
    if priority_order:
        trial['route']=[trial['route'][2],trial['route'][0],trial['route'][1]]
        cfg.update(goal_order='priority_nearest',goal_priorities=[1,3,2])
    return trial


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url',default='http://127.0.0.1:8010')
    p.add_argument('--field',default='coverage11-a');p.add_argument('--layout',type=int,choices=(1,2),default=1)
    p.add_argument('--mode',choices=('static','dynamic','relay','explore'),default='explore')
    p.add_argument('--mission',choices=('survey','traverse'),default='survey')
    p.add_argument('--policy',choices=('direct','gpr_cost','gpr_strict','learned'),default='gpr_cost')
    p.add_argument('--enforce-outage',action='store_true')
    p.add_argument('--outage-budget',type=float,default=20.)
    p.add_argument('--continuous-budget',type=float,default=10.)
    p.add_argument('--priority-order',action='store_true')
    p.add_argument('--timeout',type=float,default=150.);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if args.output.exists() and any(args.output.iterdir()):p.error('Use a fresh output directory to preserve prior attempts')
    args.output.mkdir(parents=True,exist_ok=True)
    trial=trial_spec(args.field,args.layout,args.mode,args.timeout,args.policy,args.enforce_outage,args.priority_order,args.mission)
    trial['config'].update(outage_budget_s=args.outage_budget,continuous_outage_budget_s=args.continuous_budget)
    api=API(args.url)
    try:result=run_trial(api,trial,'B1',0,0,args.output,reuse=False,ready_timeout=120)
    except Exception as error:
        result={'status':'SETUP_FAILED','reason':str(error),'config':trial['config'],'scene':trial['scene']}
        try:api.call('/api/robot/stop',{})
        except Exception as cleanup_error:result['cleanup_warning']=str(cleanup_error)
    (args.output/'result.json').write_text(json.dumps(result,indent=2,allow_nan=False)+'\n')
    print(json.dumps({'status':result.get('status'),'experiment_id':result.get('experiment_id'),'reason':result.get('reason'),'metrics':result.get('metrics')},ensure_ascii=False),flush=True)
    if result.get('status') in ('RUN_FAILED','SETUP_FAILED'):raise SystemExit(1)

if __name__=='__main__':main()
