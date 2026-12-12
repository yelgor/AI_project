import unittest
import numpy as np
from scripts.grid_mission_study import ARCHIVE, CONFIG, World, PublicWorld, posterior, choose, episode, validate_splits


class GridMissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.world=World(ARCHIVE,'shadow-a',dict(CONFIG))

    def test_public_policy_input_has_no_reference_signal(self):
        view=PublicWorld(self.world)
        self.assertFalse(hasattr(view,'_radio'))
        self.assertFalse(hasattr(view,'sample'))
        start=view.start; pos=view.coords[start]
        history=[{'position_m':[*pos,view.config['height_m']], 'rssi_dbm':-35.}]
        mu,sigma=posterior(view,history,start)
        state={'index':start,'visits':np.zeros(len(view.coords)),'measured':{start},
               'last_signal':-35.,'recent':[-35.], 'age':0,'outage':0,'remaining':45,
               'recovering':False,'return_trail':[],'mu':mu,'sigma':sigma}
        before=choose(view,'gpr_cost',state)
        saved=self.world._radio
        try:
            self.world._radio=[-150.]*len(saved)
            mu2,sigma2=posterior(view,history,start)
            np.testing.assert_array_equal(mu,mu2);np.testing.assert_array_equal(sigma,sigma2)
            self.assertEqual(before,choose(view,'gpr_cost',{**state,'mu':mu2,'sigma':sigma2}))
        finally:self.world._radio=saved

    def test_episode_is_fresh_and_bounded(self):
        weights=np.array([2.,.3,-.2,-1.,0.,0.,0.,0.,0.,0.])
        result,trace=episode(self.world,'learned',weights,True)
        again,other=episode(self.world,'learned',weights,True)
        self.assertEqual(result,again);self.assertEqual(trace,other)
        self.assertEqual(trace[0]['available_measurements'],1)
        self.assertLessEqual(result['time_s'],CONFIG['max_steps']*CONFIG['step_s'])
        self.assertEqual(result['measurements'],len(trace))
        self.assertLessEqual(result['longest_outage_s'],result['outage_s'])

    def test_unreachable_budget_failure_is_preserved(self):
        cfg=dict(CONFIG,max_steps=1)
        world=World(ARCHIVE,'shadow-a',cfg)
        result,trace=episode(world,'geometric',keep_trace=True)
        self.assertFalse(result['success']);self.assertEqual(result['status'],'timeout')
        self.assertEqual(result['time_s'],2.);self.assertEqual(trace[-1]['mode'],'timeout')

    def test_variants_of_geometry_cannot_cross_splits(self):
        with self.assertRaisesRegex(ValueError,'multiple splits'):
            validate_splits({'train':['shadow-a'],'validation':['office-a'],'test':['shadow-b']})

if __name__=='__main__':unittest.main()
