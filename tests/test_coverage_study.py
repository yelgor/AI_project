import json
import argparse
from pathlib import Path
import sys
import tempfile
import zipfile
import unittest
from unittest.mock import patch

from app.coverage_planner import CoverageGraph, decision, load_policy
from scripts.build_coverage_fields import scene_for
from scripts.run_coverage_campaign import scene_only, make_trial
from scripts import run_coverage_campaign
from scripts.train_coverage_policy import CASES
from scripts.train_gazebo_policy import score_record
from scripts import train_gazebo_policy
from app.datasets import field_hash


class CoverageStudyTests(unittest.TestCase):
    def test_new_model_is_loadable_and_policy_has_no_field_oracle(self):
        model,digest=load_policy('research/coverage-study/model.json')
        scene=scene_for(11,'a');graph=CoverageGraph(scene,[-7,-6,7,6],[-2,6],model,.83228)
        self.assertFalse(hasattr(graph,'_radio'))
        self.assertFalse(hasattr(graph,'sample'))
        rows=[{'position_m':[7,-6,.83228],'rssi_dbm':-39.,'available_at_sim_time_s':0.}]
        result=decision(graph,'learned',rows,[7,-6,.13],0.,90.,[[7,-6]],set(),model['weights'])
        self.assertFalse(result['final']);self.assertEqual(result['observation_count'],1)
        self.assertEqual(len(digest),64)

    def test_live_trials_share_scene_and_never_parse_oracle(self):
        calls=[];original=zipfile.ZipFile.read
        def track(package,name,*args,**kwargs):
            calls.append(str(name));return original(package,name,*args,**kwargs)
        with patch.object(zipfile.ZipFile,'read',track):
            scene,_=scene_only(Path('research/coverage-fields.zip'),'coverage11-a')
        self.assertFalse(any('measurements' in n for n in calls))
        case=next(c for c in CASES if c['id']=='passages')
        trials=[make_trial(scene,'coverage11-a',case,p,'research/coverage-study/model.json',180,'test')
                for p in ('direct','reactive','gpr_cost','learned')]
        self.assertEqual([t['config']['recovery_enabled'] for t in trials],[False,True,False,False])
        self.assertEqual([t['config']['mission_policy'] for t in trials],['direct','direct','gpr_cost','learned'])
        self.assertTrue(all(t['scene']==trials[0]['scene'] and t['route']==trials[0]['route'] for t in trials))

    def test_all_declared_cases_are_connected_for_each_geometry(self):
        model,_=load_policy('research/coverage-study/model.json')
        for index in range(1,13):
            a=scene_for(index,'a');b=scene_for(index,'b')
            self.assertEqual(a['objects'],b['objects'])
            self.assertNotEqual(field_hash(a),field_hash(b))
            for case in CASES:
                graph=CoverageGraph(a,[-7,-6,7,6],case['goal'],model,.83228)
                start=graph.nearest(case['start'])
                self.assertEqual(graph.coords[start],tuple(case['start']))
                self.assertTrue(__import__('math').isfinite(graph.dist[start]))

    def test_campaign_persists_setup_failures_and_successes(self):
        with tempfile.TemporaryDirectory() as tmp:
            output=Path(tmp)/'run'
            argv=['run_coverage_campaign.py','--output',str(output)]
            outcomes=[RuntimeError('setup failed')]+[
                {'status':'MISSION_COMPLETE','metrics':{'success':True},'config':{}} for _ in range(3)]
            with patch.object(sys,'argv',argv),patch.object(run_coverage_campaign,'run_trial',side_effect=outcomes):
                run_coverage_campaign.main()
            rows=[json.loads(line) for line in (output/'attempts.jsonl').read_text().splitlines()]
            self.assertEqual(len(rows),4)
            self.assertEqual(rows[0]['status'],'SETUP_FAILED')
            self.assertIn('setup failed',(output/'attempts.csv').read_text())
            self.assertEqual(len(json.loads((output/'summary.json').read_text())['attempts']),4)

    def test_physical_training_reward_uses_recorded_pose_radio_and_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            archive=Path(tmp)/'episode.zip'
            events=[{'kind':'pose','pose':{'position':[0,0,0]}},
                    {'kind':'observation','measurement':{'rssi_dbm':-50}},
                    {'kind':'pose','pose':{'position':[2,0,0]}}]
            with zipfile.ZipFile(archive,'w') as z:
                z.writestr('episode/timeline.jsonl',''.join(json.dumps(e)+'\n' for e in events))
            manifest={'metrics':{'success':True,'duration_sim_s':4,'outage_s':1,'path_length_m':2}}
            result=score_record(manifest,archive,[3,0])
            self.assertAlmostEqual(result['reward'],4998.9)
            self.assertEqual(result['observations'],1)
            slow={'metrics':{'success':True,'duration_sim_s':90,'outage_s':90,'path_length_m':50}}
            failure={'metrics':{'success':False,'duration_sim_s':1,'outage_s':0,'path_length_m':0}}
            self.assertGreater(score_record(slow,archive,[3,0])['reward'],score_record(failure,archive,[3,0])['reward'])

    def test_physical_training_stops_on_setup_failure_without_model(self):
        root=Path(__file__).resolve().parents[1]
        (root/'.runtime').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root/'.runtime') as tmp:
            output=Path(tmp)/'train'
            args=argparse.Namespace(base='research/coverage-study/model.json',output=output,
                train_fields=None,validation_fields=None,case='passages',archive=Path('research/coverage-fields.zip'),
                seed=911,initial_sigma=.35,url='http://127.0.0.1:8010',timeout=60.,population=3,generations=1,
                recovery='continue',resume=False)
            with patch.object(train_gazebo_policy,'run_trial',side_effect=RuntimeError('setup failure')):
                with self.assertRaisesRegex(RuntimeError,'failed attempt saved'):train_gazebo_policy.train(args)
            self.assertFalse((output/'model.json').exists())
            self.assertEqual(json.loads((output/'physical-attempts.jsonl').read_text())['status'],'SETUP_OR_RUN_FAILED')
            args.resume=True;args.seed+=1
            with self.assertRaisesRegex(ValueError,'Resume configuration'):
                train_gazebo_policy.train(args)

if __name__=='__main__':unittest.main()
