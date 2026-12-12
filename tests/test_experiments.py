import copy
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import io
import numpy as np
from app.navigation import free, export_map
from app.scenario import preset, normalize
from app.radio_maps import RadioMap
from app.experiments import Experiments, configuration, select_target, target_order
from app.packet_link import PacketLink
from app.coverage_planner import CoverageGraph, decision, load_policy


class MapTests(unittest.TestCase):
    def test_all_worlds_and_door_clearance(self):
        for name in ('empty','room','corridor','warehouse','courtyard'):
            scene=preset(name)
            self.assertTrue(free(scene,*scene['robot']['position'][:2],.55),name)
        room=preset('room')
        self.assertTrue(free(room,0,-4,.55))
        self.assertFalse(free(room,.4,-4,.55))
        self.assertFalse(free(room,2,4))
        with tempfile.TemporaryDirectory() as directory:
            meta=export_map(room,directory,.2)
            self.assertEqual(meta['width'],150)
            self.assertTrue((Path(directory)/'map.pgm').read_bytes().startswith(b'P5\n150 150\n255\n'))

    def test_idw_exact_and_gpr_uncertainty(self):
        observations=[{'position_m':[0,0,1],'rssi_dbm':-30.}, {'position_m':[1,0,1],'rssi_dbm':-40.}]
        idw=RadioMap('IDW',[-2,0,1]).fit(observations)
        mean,std=idw.predict([[0,0,1],[.5,0,1]])
        self.assertAlmostEqual(mean[0],-30);self.assertAlmostEqual(mean[1],-35);self.assertEqual(std,[None,None])
        for method in ('GPR-zero','GPR-pathloss'):
            gp=RadioMap(method,[-2,0,1]).fit(observations)
            mean,std=gp.predict([[0,0,1],[10,0,1]])
            self.assertLess(abs(mean[0]+30),1.)
            self.assertGreater(std[1],std[0]*3)
        with self.assertRaises(ValueError): configuration({'method':'IDW','beta':1})

    def test_vectorized_spatial_thinning_preserves_capped_training_set(self):
        rng=np.random.default_rng(42)
        observations=[{'position_m':p.tolist(),'rssi_dbm':-40.} for p in rng.normal(size=(250,3))]
        observations+=observations[-20:]
        old=[]
        for i in reversed(range(len(observations))):
            if any(np.linalg.norm(np.asarray(observations[i]['position_m'])-observations[j]['position_m'])<.15 for j in old):continue
            old.append(i)
            if len(old)>=150:break
        model=RadioMap('IDW',[0,0,1]).fit(observations)
        self.assertEqual(model.training_indices,sorted(old))

    def test_route_distance_and_unreachable_candidates(self):
        candidates=[{'base':[1,0,0]},{'base':[0,2,0]},{'base':[0,3,0]}]
        def plan(point):
            if point[0]==1: raise ValueError('Wall')
            return {'path':[[0,0],point[:2]],'length_m':3 if point[1]==2 else 4}
        self.assertEqual(select_target(candidates,[0,0],plan)['base'],[0,2,0])
        with self.assertRaises(ValueError): select_target(candidates[:1],[0,0],plan)
        def unavailable(point):raise RuntimeError('Planner unavailable')
        with self.assertRaises(RuntimeError):select_target(candidates,[0,0],unavailable)

    def test_beta_rejects_uncertain_safe_mean(self):
        cells=[{'base':[1,0,0],'mean':-35.,'std':8.},{'base':[2,0,0],'mean':-36.,'std':1.}]
        def select(beta):
            safe=[c for c in cells if c['mean']-beta*c['std']>=-40]
            return select_target(safe,[0,0],lambda p:{'path':[],'length_m':math.hypot(*p[:2])})['base']
        self.assertEqual(select(0),[1,0,0]); self.assertEqual(select(1),[2,0,0])


class FakeSession:
    def __init__(self,root):
        self.root=Path(root);self.scene=preset('empty');self.scene['rx']['mode']='husky';self.calls=[]
        self.current={'position':[0,0,.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':0.}
    def state(self):
        return {'robot_status':'running','scenario':self.scene,'recording':None,'job':None,
                'navigation':{'ready':True,'status':'idle'},'revision':'test','robot_pose':copy.deepcopy(self.current)}
    def runtime(self,route,data):
        self.calls.append((route,data))
        if route=='/nav/plan': return {'length_m':math.dist(self.current['position'][:2],data['position'][:2]),'path':[[0,0],data['position'][:2]]}
        return {'status':'running' if route=='/nav/goal' else 'idle','ready':True}
    def check_shadow(self,config):return {'goal':config['shadow_goal'],'controller_training':False}


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.session=FakeSession(self.temp.name)
        self.exp=Experiments(self.session,start_worker=False)
    def tearDown(self):
        self.exp.close();self.temp.cleanup()
    def observation(self,t,x,rssi,measured_at=None):
        pose={'position':[x,0,.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':t}
        self.session.current=pose;self.exp.pose(pose,{'ready':True,'status':'running'})
        self.exp.observe({'source':'husky','scene_revision':'test','sim_time_s':t if measured_at is None else measured_at,
            'position_m':[x,0,.83],'rssi_dbm':rssi,'robot_pose':pose,'paths':[]})
        self.exp.step()

    def test_recovery_hysteresis_causal_replay_and_archive(self):
        meta=self.exp.start({'method':'B1','degraded_s':1,'stable_s':1})
        self.observation(0,0,-35)
        self.observation(1,1,-43)
        self.assertEqual(self.exp.state()['mode'],'TELEOP')
        self.observation(2,2,-44)
        self.assertEqual(self.exp.state()['mode'],'RECOVERY')
        self.assertTrue(any(route=='/nav/goal' for route,_ in self.session.calls))
        self.observation(3,0,-35,measured_at=2.5)
        self.observation(4,0,-35)
        self.assertEqual(self.exp.state()['mode'],'RECOVERED_WAIT')
        replay=self.exp.replay(meta['experiment_id'])
        cutoff=replay['timeline'][3]['sequence']
        self.assertEqual(self.exp.replay(meta['experiment_id'],cutoff)['timeline'],replay['timeline'][4:])
        self.assertEqual(self.exp.replay(meta['experiment_id'],replay['timeline'][-1]['sequence'])['timeline'],[])
        late=[e for e in replay['timeline'] if e['kind']=='observation' and e['measurement']['sim_time_s']==2.5][0]
        self.assertEqual(late['sim_time_s'],3)
        self.assertNotIn(late,[e for e in replay['timeline'] if e['sim_time_s']<=2.5])
        self.assertEqual(replay['manifest']['metrics']['observation_count'],5)
        self.assertEqual(replay['manifest']['metrics']['outage_s'],2.)
        self.assertEqual(replay['manifest']['metrics']['longest_outage_s'],2.)
        for e in replay['timeline']:
            if e['kind']=='map':
                self.assertLessEqual(e['observation_count'],sum(o['kind']=='observation' and o['sequence']<e['sequence'] for o in replay['timeline']))
        with zipfile.ZipFile(io.BytesIO(self.exp.archive(meta['experiment_id']))) as package:
            self.assertIn(meta['experiment_id']+'/timeline.jsonl',package.namelist())

    def test_missing_safe_history_and_restart(self):
        meta=self.exp.start({'method':'B0','degraded_s':0})
        with self.assertRaisesRegex(ValueError,'No reachable safe target'): self.observation(0,0,None)
        with self.assertRaises(ValueError): self.exp.archive(meta['experiment_id'])
        # Simulate process death: the previous writer no longer owns this run.
        self.exp.run=None
        recovered=Experiments(self.session,start_worker=False)
        self.assertEqual(recovered.manifests()[0]['status'],'INTERRUPTED')
        recovered.close()

    def test_mission_continues_after_link_restoration_and_reaches_original_goal(self):
        meta=self.exp.start({'method':'B1','route':[[4,0]],'continue_mission':True,
                             'degraded_s':1,'stable_s':1})
        self.observation(0,0,-35)
        self.observation(1,1,-43)
        self.observation(2,2,-44)
        self.assertEqual(self.exp.state()['mode'],'RECOVERY')
        self.observation(3,1,-35)
        self.observation(4,0,-35)
        self.assertEqual(self.exp.state()['mode'],'SURVEY')
        self.assertEqual(self.exp.run['route_index'],0)
        self.assertEqual(self.exp.run['return_count'],1)
        self.observation(5,0,-35)
        goals=[data['position'] for route,data in self.session.calls if route=='/nav/goal']
        self.assertEqual(goals[-1],[4.,0.])
        pose={'position':[4,0,.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':6}
        self.session.current=pose;self.exp.pose(pose,{'ready':True,'status':'succeeded'})
        self.exp.observe({'source':'husky','scene_revision':'test','sim_time_s':6,
            'position_m':[4,0,.83],'rssi_dbm':-35,'robot_pose':pose})
        self.exp.step()
        self.assertEqual(self.exp.state()['status'],'MISSION_COMPLETE')
        self.assertTrue(self.exp.replay(meta['experiment_id'])['manifest']['metrics']['success'])

    def test_mission_mode_rejects_seed_or_missing_goal(self):
        for data in ({'continue_mission':True},
                     {'continue_mission':True,'route':[[1,2]],'history_from':'old'},
                     {'continue_mission':True,'route':[[1,2]],'shadow_goal':[1,2]}):
            with self.assertRaises(ValueError):configuration(data)

    def test_mission_goal_without_loss_is_success(self):
        self.exp.start({'method':'B1','route':[[1,0]],'continue_mission':True})
        self.observation(0,0,-35)
        pose={'position':[1,0,.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':1}
        self.session.current=pose;self.exp.pose(pose,{'ready':True,'status':'succeeded'})
        self.exp.observe({'source':'husky','scene_revision':'test','sim_time_s':1,
            'position_m':[1,0,.83],'rssi_dbm':-35,'robot_pose':pose})
        self.exp.step()
        self.assertEqual(self.exp.state()['status'],'MISSION_COMPLETE')
        self.assertEqual(self.exp.state()['metrics']['return_count'],0)

    def test_coverage_policies_select_nav2_waypoints_and_finish_goal(self):
        for policy in ('gpr_cost','learned'):
            with self.subTest(policy=policy):
                meta=self.exp.start({'method':'B1','route':[[3,0]],'continue_mission':True,
                    'mission_policy':policy,'bounds':[-4,-4,5,4],'q_safe_dbm':-47})
                self.observation(0,0,-35)
                self.assertTrue(self.exp.run['route_started'])
                self.assertFalse(self.exp.run['coverage_final'])
                for t in range(1,20):
                    target=self.exp.run['coverage_target']
                    pose={'position':[target[0],target[1],.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':t}
                    self.session.current=pose;self.exp.pose(pose,{'ready':True,'status':'succeeded'})
                    self.exp.observe({'source':'husky','scene_revision':'test','sim_time_s':t,
                        'position_m':[target[0],target[1],.83],'rssi_dbm':-35,'robot_pose':pose})
                    self.exp.step()
                    if not self.exp.active():break
                self.assertEqual(self.exp.state()['status'],'MISSION_COMPLETE')
                replay=self.exp.replay(meta['experiment_id'])
                decisions=[e for e in replay['timeline'] if e['kind']=='route' and e.get('mission_policy')==policy]
                self.assertGreater(len(decisions),1)
                self.assertEqual(decisions[-1]['target']['base'],[3.,0.])
                self.assertTrue(replay['manifest']['coverage_model_sha256'])
                self.exp.clear_session();self.session.current={'position':[0,0,.13],
                    'quaternion_xyzw':[0,0,0,1],'sim_time_s':0.}

    def test_coverage_policy_requires_matching_training_threshold(self):
        with self.assertRaisesRegex(ValueError,'threshold'):
            self.exp.start({'route':[[3,0]],'continue_mission':True,'mission_policy':'learned'})

    def test_coverage_policy_retries_an_unreachable_waypoint(self):
        self.exp.start({'method':'B1','route':[[3,0]],'continue_mission':True,
            'mission_policy':'learned','bounds':[-4,-4,5,4],'q_safe_dbm':-47})
        original=self.session.runtime;attempts=[]
        def nav(route,data):
            if route=='/nav/plan':
                attempts.append(data['position'])
                if len(attempts)==1:raise ValueError('unreachable')
            return original(route,data)
        with patch.object(self.session,'runtime',side_effect=nav):self.observation(0,0,-35)
        self.assertGreaterEqual(len(attempts),2)
        self.assertNotEqual(attempts[0],attempts[1])
        self.assertEqual(self.exp.state()['mode'],'SURVEY')

    def test_coverage_policy_rejects_external_model_path(self):
        with self.assertRaisesRegex(ValueError,'inside research'):
            self.exp.start({'route':[[3,0]],'continue_mission':True,'mission_policy':'learned',
                'q_safe_dbm':-47,'policy_model':'/tmp/unknown-model.json'})

    def test_mission_can_record_outage_without_reactive_return(self):
        self.responsive(route=[[3,0]],continue_mission=True,recovery_enabled=False)
        self.responsive_sample(0,-35)
        self.responsive_sample(.25,-49)
        self.responsive_sample(.75,-51)
        self.assertEqual(self.exp.state()['mode'],'SURVEY')
        self.assertEqual(self.exp.run['return_count'],0)
        self.assertFalse(any(route=='/nav/hold' for route,_ in self.session.calls))
        self.exp.finish('CANCELLED','Test completed')
        self.assertAlmostEqual(self.exp.state()['metrics']['outage_s'],.5)

    def test_budget_enforcement_stops_after_recorded_weak_interval(self):
        self.exp.start({'route':[[3,0]],'continue_mission':True,'recovery_enabled':False,
                        'outage_budget_s':.5,'enforce_outage_budget':True})
        self.observation(0,0,-60)
        with self.assertRaisesRegex(ValueError,'Communication budget exceeded'):
            self.observation(1,0,-60)
        self.exp.finish('FAILED','Communication budget exceeded')
        self.assertFalse(self.exp.state()['metrics']['outage_budget_met'])

    def test_coverage_policy_reaches_two_goals_in_order(self):
        meta=self.exp.start({'route':[[2,0],[3,1]],'continue_mission':True,'recovery_enabled':False,
            'mission_policy':'gpr_cost','bounds':[-4,-4,5,4],'q_safe_dbm':-47})
        self.observation(0,0,-35)
        for t in range(1,30):
            target=self.exp.run['coverage_target']
            pose={'position':[target[0],target[1],.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':t}
            self.session.current=pose;self.exp.pose(pose,{'ready':True,'status':'succeeded'})
            self.exp.observe({'source':'husky','scene_revision':'test','sim_time_s':t,
                'position_m':[target[0],target[1],.83],'rssi_dbm':-35,'robot_pose':pose})
            self.exp.step()
            if not self.exp.active():break
        replay=self.exp.replay(meta['experiment_id'])
        self.assertEqual(replay['manifest']['status'],'MISSION_COMPLETE')
        self.assertEqual(replay['manifest']['metrics']['goals_reached'],2)
        self.assertEqual([e['index'] for e in replay['timeline'] if e['kind']=='goal_reached'],[0,1])

    def test_packet_queue_is_seeded_and_recovers_after_blackout(self):
        def run(seed):
            model=PacketLink(0,-47,seed=seed,rate_hz=4,queue_limit=100,retries=3)
            model.update(0,None);blackout=model.update(2,-20);model.update(4,-20)
            return blackout,model.metrics()
        blackout,a=run(7);self.assertEqual((blackout,a),run(7))
        self.assertGreater(a['delivered'],0);self.assertLess(a['queued'],blackout['queued'])
        self.assertEqual(a['generated'],a['delivered']+a['dropped']+a['queued'])

    def test_moving_transmitter_schedule_and_history_reset(self):
        self.exp.start({'route':[[3,0]],'continue_mission':True,'recovery_enabled':False,
            'tx_changes':[{'at_s':5,'position':[5,5,1]}]})
        self.assertEqual(self.exp.radio_options(4)['tx'],self.session.scene['tx']['position'])
        self.assertEqual(self.exp.radio_options(5)['tx'],[5.,5.,1.])
        observations=[{'tx_position_m':[1,1,1]},{'tx_position_m':[5,5,1]},
                      {'tx_position_m':[1,1,1]}]
        self.assertEqual(self.exp.current_radio_history(observations),observations[-1:])
        with self.assertRaises(ValueError):
            configuration({'tx_changes':[{'at_s':2,'position':[1,1,1]},
                                          {'at_s':1,'position':[2,2,1]}]})

    def test_priority_order_ties_choose_nearest_from_previous_goal(self):
        route=[[4,0],[1,0],[2,0],[0,2]]
        self.assertEqual(target_order(route,[1,2,2,1],[0,0],'priority_nearest'),[1,2,0,3])
        self.assertEqual(target_order(route,[1,2,2,1],[0,0],'given'),[0,1,2,3])
        with self.assertRaises(ValueError):configuration({'route':[[1,0]],'goal_priorities':[]})

    def test_strict_gpr_refuses_unconfirmed_path_without_oracle(self):
        model,_=load_policy('research/coverage-3d/model.json')
        graph=CoverageGraph(self.session.scene,[-3,-3,3,3],[2,0],model,.83)
        observation=[{'position_m':[0,0,.83],'rssi_dbm':-30,'available_at_sim_time_s':0}]
        means=np.full(len(graph.coords),-80.);std=np.zeros(len(graph.coords))
        with patch('app.coverage_planner.posterior',return_value=(means,std)):
            with self.assertRaisesRegex(ValueError,'No predicted safe path'):
                decision(graph,'gpr_strict',observation,[0,0],0,20,[],set(),model['weights'])
        with patch('app.coverage_planner.posterior',return_value=(np.full(len(graph.coords),-20.),std)):
            result=decision(graph,'gpr_strict',observation,[0,0],0,20,[],set(),model['weights'])
        self.assertEqual(result['reason'],'gpr_strict_safe_path')
        self.assertEqual(result['position'],[1.,0.])

    def test_configuration_rejects_invalid_and_large_grid(self):
        for data in ({'bounds':[1,1,0,0]},{'beta':float('nan')},{'bounds':[-100,-100,100,100],'grid_step_m':.3}):
            with self.assertRaises(ValueError):configuration(data)

    def test_stop_still_stops_motion_if_logging_fails(self):
        self.exp.start({'method':'B1'})
        with patch.object(self.exp,'event',side_effect=OSError('Disk full')):
            with self.assertRaises(OSError):self.exp.stop()
        self.assertEqual(self.session.calls[-1][0],'/nav/hold')
        self.assertFalse(self.exp.active())

    def test_paired_history_excludes_post_loss_observations(self):
        source=self.exp.start({'method':'B1','degraded_s':0})
        self.observation(0,0,-35)
        self.observation(1,1,-50)
        self.observation(2,2,-36)
        self.exp.finish('CANCELLED','Test source complete')
        self.session.current={'position':[1,0,.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':0.}
        self.exp.start({'method':'B1','history_from':source['experiment_id']})
        self.assertEqual([o['rssi_dbm'] for o in self.exp.run['observations']],[-35,-50])
        self.assertTrue(all(o['available_at_sim_time_s']==0 for o in self.exp.run['observations']))
        self.assertTrue(all(o['sim_time_s']<=0 for o in self.exp.run['observations']))
        self.assertEqual(self.exp.state()['mode'],'LINK_DEGRADED')
        self.exp.observe({'source':'husky','scene_revision':'test','sim_time_s':.5,
            'position_m':[1,0,.83],'rssi_dbm':-38,'robot_pose':self.session.current})
        self.exp.step()
        self.assertEqual(self.exp.run['map']['observation_count'],2)
        self.exp.step()
        self.assertEqual(self.exp.run['map']['observation_count'],3)
        self.exp.finish('CANCELLED','Test complete')
        self.session.scene['tx']['position'][0]+=1
        with self.assertRaisesRegex(ValueError,'different RF field'):
            self.exp.start({'method':'B1','history_from':source['experiment_id']})

    def test_paired_monitor_uses_physical_time_instead_of_bulk_seed_arrival(self):
        source=self.exp.start({'method':'B1','degraded_s':0,'monitor_window_s':2})
        self.observation(0,0,-10)
        self.observation(4,1,-60)
        self.exp.finish('CANCELLED','Source collected')
        self.session.current={'position':[1,0,.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':10.}
        self.exp.start({'method':'B1','history_from':source['experiment_id'],'monitor_window_s':2})
        self.observation(10.5,1,-60)
        self.assertLess(self.exp.run['observations'][-1]['monitor_rssi_dbm'],-59)
        self.assertNotEqual(self.exp.state()['mode'],'RECOVERED_WAIT')

    def responsive(self,**extra):
        return self.exp.start({'method':'B1','loss_policy':'responsive','q_safe_dbm':-47,
            'hysteresis_db':1,'degraded_s':.5,'stable_s':.5,'stale_s':1.5,**extra})

    def responsive_sample(self,t,rssi,x=0,speed=0):
        pose={'position':[x,0,.13],'quaternion_xyzw':[0,0,0,1],'sim_time_s':t,
              'linear_velocity':[speed,0,0],'angular_velocity':[0,0,0]}
        self.session.current=pose;self.exp.pose(pose,{'ready':True,'status':'running'})
        self.exp.observe({'source':'husky','scene_revision':'test','sim_time_s':t,
            'position_m':[x,0,.83],'rssi_dbm':rssi,'robot_pose':pose,'line_of_sight':False})
        self.exp.step()

    def test_responsive_brakes_before_confirmation_and_does_not_wait_for_far_anchor(self):
        self.responsive(shadow_goal=[20,0]);self.responsive_sample(0,-35)
        self.responsive_sample(.25,-49,.1,.4)
        self.assertEqual(self.exp.state()['mode'],'LINK_SUSPECT')
        self.assertTrue(any(route=='/nav/hold' for route,_ in self.session.calls))
        self.responsive_sample(.5,-50,.14,.1);self.responsive_sample(.75,-51,.16,.06)
        self.assertEqual(self.exp.state()['mode'],'LINK_DEGRADED')
        self.assertFalse(any(route=='/nav/goal' for route,_ in self.session.calls))
        self.responsive_sample(1,-51,.17,0);self.responsive_sample(1.25,-51,.17,0)
        self.assertEqual(self.exp.state()['mode'],'RECOVERY')
        self.assertAlmostEqual(self.exp.run['brake_distance_m'],.07)
        events=self.exp.replay(self.exp.state()['experiment_id'])['timeline']
        self.assertLess(next(e['sequence'] for e in events if e['kind']=='brake'),next(e['sequence'] for e in events if e['kind']=='target'))

    def test_single_dip_waits_for_stable_recovery_then_resumes_without_return(self):
        self.responsive();self.responsive_sample(0,-35);self.responsive_sample(.25,-49)
        self.responsive_sample(.5,-35);self.responsive_sample(.75,-35)
        self.assertEqual(self.exp.state()['mode'],'LINK_SUSPECT')
        self.responsive_sample(1,-35)
        self.assertEqual(self.exp.state()['mode'],'TELEOP')
        self.assertFalse(any(route=='/nav/goal' for route,_ in self.session.calls))

    def test_responsive_mission_resumes_original_goal_after_confirmed_recovery(self):
        self.responsive(route=[[4,0]],continue_mission=True)
        self.responsive_sample(0,-35);self.responsive_sample(.25,-49)
        self.responsive_sample(.5,-50);self.responsive_sample(.75,-51)
        self.responsive_sample(1,-51);self.responsive_sample(1.25,-51)
        self.assertEqual(self.exp.state()['mode'],'RECOVERY')
        self.responsive_sample(1.5,-35);self.responsive_sample(1.75,-35);self.responsive_sample(2,-35)
        self.assertEqual(self.exp.state()['mode'],'SURVEY')
        self.assertEqual(self.exp.run['return_count'],1)
        goals=[data['position'] for route,data in self.session.calls if route=='/nav/goal']
        self.assertEqual(goals[-1],[4.,0.])

    def test_borderline_link_cannot_wait_in_suspect_state_until_global_timeout(self):
        self.responsive();self.responsive_sample(0,-35);self.responsive_sample(.25,-49)
        for t in (.5,.75,1,1.25,1.5,1.75,2):self.responsive_sample(t,-47.5)
        self.assertEqual(self.exp.state()['mode'],'LINK_SUSPECT')
        self.responsive_sample(2.25,-47.5)
        self.assertEqual(self.exp.state()['mode'],'RECOVERY')
        self.assertEqual(self.exp.run['loss_decision'],'verification_timeout')

    def test_duplicates_do_not_confirm_loss_and_missing_speeds_do_not_allow_recovery(self):
        self.responsive();self.responsive_sample(0,-35);self.responsive_sample(.25,-49)
        count=len(self.exp.run['observations'])
        self.responsive_sample(.25,-49);self.assertEqual(len(self.exp.run['observations']),count)
        self.responsive_sample(.75,-49,speed=.1)
        self.exp.run['pose'].pop('linear_velocity');self.exp.run['quiet_since']=None;self.exp.step()
        self.assertEqual(self.exp.state()['mode'],'LINK_DEGRADED')
        self.assertFalse(any(route=='/nav/goal' for route,_ in self.session.calls))

    def test_excess_motion_without_new_reading_and_solver_errors_stop(self):
        self.responsive();self.responsive_sample(0,-35)
        pose={**self.session.current,'sim_time_s':.5,'position':[.6,0,.13]}
        self.exp.pose(pose,{'ready':True,'status':'running'})
        with self.assertRaisesRegex(ValueError,'distance allowed'):self.exp.step()
        self.session.error='Native solver failed'
        with patch('app.experiments.time.sleep',side_effect=lambda _:setattr(self.exp,'closed',True)):
            self.exp.loop()
        self.assertEqual(self.exp.state()['status'],'FAILED')
        self.assertEqual(self.session.calls[-1][0],'/nav/hold')

    def test_invalid_rssi_is_rejected_without_becoming_a_fake_loss(self):
        self.responsive();self.responsive_sample(0,-35)
        with self.assertRaisesRegex(ValueError,'Invalid RSSI'):
            self.exp.observe({'source':'husky','scene_revision':'test','sim_time_s':.25,
                'position_m':[0,0,.83],'rssi_dbm':float('nan')})
        self.assertEqual(len(self.exp.run['observations']),1)
        self.assertEqual(self.exp.state()['mode'],'TELEOP')


if __name__=='__main__':unittest.main()
