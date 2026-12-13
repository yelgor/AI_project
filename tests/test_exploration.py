import gzip
import json
import math
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy import ndimage

from app.exploration.planner import UNKNOWN, WALL, Explorer, routes
from app.exploration.ros_runner import HOME, coarsen, waypoint
from app.exploration.sensors import ranges
from app.exploration.sim import scan, simulate
from app.exploration.world import BASE, OUT, load_world, make_world


class TestExploration(unittest.TestCase):
    def test_connected_with_clearance(self):
        for seed in (17, 83, 41):
            scene, walls = make_world(seed)
            self.assertEqual(len(scene["objects"]), 99)
            known, field = load_world(seed)
            self.assertTrue(np.array_equal(known, walls))
            self.assertTrue(np.isfinite(field[~walls]).all())
            free = ndimage.binary_erosion(~walls, np.ones((3, 3)))
            self.assertTrue(free[BASE])
            self.assertEqual(1, ndimage.label(free)[1])
            self.assertGreater(free.sum(), 2000)

    def test_no_wall_vision_or_corner_cut(self):
        walls = np.zeros((35, 35), bool)
        walls[:, 18] = True
        grid = np.full(walls.shape, UNKNOWN)
        scan(walls, (16, 15), grid)
        self.assertEqual(grid[16, 18], WALL)
        self.assertTrue((grid[:, 19:] == UNKNOWN).all())
        boxes = np.array([[[2, -1]], [[3, 1]]])
        scan_m = ranges(boxes, 0, 0, 0)
        self.assertEqual(scan_m[180], 2.0)
        self.assertGreater(scan_m[0], 6.0)
        allowed = np.eye(5, dtype=bool)
        allowed[0, 0] = allowed[-1, -1] = False
        costs, _ = routes((1, 1), allowed, np.zeros((5, 5)))
        self.assertNotIn((2, 2), costs)

    def test_no_oracle_leakage(self):
        walls, field = load_world(17)
        modified = field.copy()
        modified[18:, :] = -115
        histories = []
        for f in (field, modified):
            with patch("app.exploration.sim.load_world", return_value=(walls, f)):
                histories.append(simulate(17, "predictive", budget=28))
        self.assertEqual(histories[0]["history"], histories[1]["history"])
        self.assertEqual(histories[0]["frames"], histories[1]["frames"])
        self.assertGreater(len(histories[0]["history"]), 5)

    def test_return_and_obstacles(self):
        grid = np.full((31, 31), -1)
        grid[5:24, 5:24] = 0
        e = Explorer("predictive", (7, 7))
        e.observe((11, 12), -66)
        a = e.decide(grid, (11, 12), 6.0)
        self.assertEqual(a.path[-1], (7, 7))
        self.assertTrue(np.isnan(a.mu[2, 2]))
        self.assertTrue(all(grid[p] == 0 for p in a.path))
        grid[11, 13] = 1
        self.assertFalse(e.decide(grid, (11, 12), 6.0).path)

    def test_slam_origin(self):
        info = SimpleNamespace(
            width=15,
            height=15,
            resolution=0.1,
            origin=SimpleNamespace(position=SimpleNamespace(x=-0.75, y=-0.75)),
        )
        raw = np.zeros((15, 15), int)
        raw[0, 0] = 100
        grid = coarsen(info, raw.ravel())
        self.assertEqual(grid[HOME], 0)
        self.assertEqual(grid[79, 79], 1)
        self.assertEqual(grid[82, 80], -1)
        self.assertEqual(waypoint([HOME, (80, 81), (80, 82), (81, 82)]), (1.0, 0.0))

    def test_recorded_evidence(self):
        data = json.loads(gzip.decompress((OUT / "runs.json.gz").read_bytes()))
        for s in data["scenes"]:
            walls, field = load_world(s["seed"])
            self.assertEqual(len(s["runs"]), 3)
            for run in s["runs"]:
                seen = set()
                history = run["history"]
                self.assertEqual(history[0][1], history[-1][1])
                self.assertLessEqual(history[-1][0], data["budget"])
                for _, i, db, *_ in history:
                    self.assertTrue(math.isclose(field.flat[i], db, abs_tol=0.006))
                for frame in run["frames"]:
                    seen.update(frame["free"])
                    self.assertTrue(set(frame["path"]).issubset(seen))
                    self.assertTrue(set(frame["path"]).issubset(frame["free"]))
                    self.assertEqual(len(frame["risk"]), len(frame["free"]))
                    if frame["path"]:
                        self.assertEqual(frame["path"][0], history[frame["i"]][1])
            self.assertGreater(s["runs"][2]["summary"]["events"]["avoid"], 0)

    def test_gazebo_recording(self):
        events = [
            json.loads(line)
            for line in (OUT / "gazebo-41.jsonl").read_text().splitlines()
        ]
        self.assertTrue(events[-1]["returned"])
        self.assertLess(events[-1]["t"], 65.0)
        self.assertEqual(
            [e["status"] for e in events if e["event"] == "nav_result"], [4] * 6
        )
        snapshots = [e for e in events if e["event"] == "map"]
        self.assertGreater(len(snapshots[-1]["free"]), len(snapshots[0]["free"]))
        for snapshot in snapshots:
            self.assertEqual(len(snapshot["free"]), len(snapshot["risk"]))
            self.assertFalse(set(snapshot["free"]) & set(snapshot["walls"]))
