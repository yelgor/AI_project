#!/usr/bin/env python3
"""Start a complete mission in a running Husky/Nav2 scene, with reactive return."""
import argparse
import json
from run_experiments import API


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url',default='http://127.0.0.1:8010')
    p.add_argument('--goal',nargs=2,type=float,required=True,metavar=('X','Y'))
    p.add_argument('--bounds',nargs=4,type=float,required=True,metavar=('XMIN','YMIN','XMAX','YMAX'))
    p.add_argument('--method',choices=('B0','B1','IDW','GPR-zero','GPR-pathloss'),default='B1')
    p.add_argument('--beta',type=float,default=0.)
    p.add_argument('--threshold',type=float,default=-47.)
    p.add_argument('--timeout',type=float,default=180.)
    p.add_argument('--mission-policy',choices=('direct','gpr_cost','learned'),default='direct')
    p.add_argument('--model',default='research/coverage-study/model.json')
    p.add_argument('--no-recovery',action='store_true',help='Keep navigating during weak RSSI; stale-data safety checks remain')
    args=p.parse_args()
    config={'route':[args.goal],'bounds':args.bounds,'continue_mission':True,'method':args.method,
            'beta':args.beta,'q_safe_dbm':args.threshold,'timeout_s':args.timeout,
            'loss_policy':'responsive','monitor_window_s':.5,'stale_s':1.5,'hysteresis_db':1.,
            'degraded_s':.5,'stable_s':1.,'max_sample_travel_m':.5,'require_shadow_loss':False,
            'shadow_goal':None,'grid_step_m':1.5,'save_cir':False,'label':'goal-mission'}
    config.update(mission_policy=args.mission_policy,policy_model=args.model,recovery_enabled=not args.no_recovery)
    result=API(args.url).call('/api/experiments/start',config)
    print(json.dumps(result,indent=2,ensure_ascii=False))
    print('Перегляд: '+args.url.rstrip('/')+'/experiments.html')

if __name__=='__main__':main()
