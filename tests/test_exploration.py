import csv
import gzip
import json
import math
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from scipy import ndimage

from app.exploration.budget import ReturnBudget
from app.exploration.planner import FREE, POLICIES, UNKNOWN, WALL, Explorer, routes
from app.exploration.ros_runner import HOME, coarsen, waypoint
from app.exploration.sensors import ranges
from app.exploration.sim import scan, simulate
from app.exploration.vantage import visible_gain
from app.exploration.world import BASE, OUT, load_world, make_world


class TestExploration(unittest.TestCase):
    def test_connected_with_clearance(self):
        for seed in (17, 83, 41, 101, 102, 103):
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
        for policy in ("predictive", "survey", "vantage"):
            histories = []
            for f in (field, modified):
                with patch("app.exploration.sim.load_world", return_value=(walls, f)):
                    histories.append(simulate(17, policy, budget=28, weak_limit=10))
            self.assertEqual(histories[0]["history"], histories[1]["history"])
            self.assertEqual(histories[0]["frames"], histories[1]["frames"])
            self.assertGreater(len(histories[0]["history"]), 5)

    def test_visible_gain_respects_walls_and_deduplicates_rays(self):
        grid = np.full((40, 40), FREE)
        grid[:, 20] = WALL
        grid[:, 21:] = UNKNOWN
        self.assertEqual(visible_gain(grid, [(17, 15)])[0], 0)
        grid[17, 16] = UNKNOWN
        self.assertEqual(visible_gain(grid, [(17, 15)])[0], 1)
        grid[17, 20] = FREE
        self.assertGreater(visible_gain(grid, [(17, 15)])[0], 1)

    def test_unmeasured_step_keeps_both_return_reserves(self):
        a, b, c = (2, 2), (3, 2), (4, 3)
        readings = {a: -40}
        reserve = ReturnBudget(a, -75)
        self.assertFalse(reserve.advance(b, readings, 1.99, 10))
        self.assertFalse(reserve.advance(b, readings, 20, 0.99))
        self.assertEqual(reserve.path, [a])
        self.assertTrue(reserve.advance(b, readings, 10, 1))
        readings[b] = -90
        # Returning from c via b costs an additional diagonal step of weak signal.
        self.assertFalse(reserve.advance(c, readings, 7, 2 * math.sqrt(2) - 0.01))
        self.assertTrue(reserve.advance(c, readings, 7, 2 * math.sqrt(2)))
        readings[c] = -55
        self.assertTrue(reserve.advance(b, readings, 3, math.sqrt(2)))
        self.assertTrue(reserve.advance(a, readings, 1, 0))
        self.assertEqual(reserve.path, [a])
        for value in [-1, math.nan, math.inf]:
            with self.assertRaises(ValueError):
                simulate(17, "vantage", weak_limit=value)
        run = simulate(41, "vantage", weak_limit=0)
        self.assertEqual(len(run["history"]), 1)
        self.assertEqual(run["summary"]["status"], "returned")

    def test_survey_control_does_not_use_forecast(self):
        grid = np.full((31, 31), UNKNOWN)
        grid[5:25, 5:25] = FREE
        pos = (14, 14)
        robot = Explorer("survey", pos)
        robot.observe(pos, -50)
        path = robot.decide(grid, pos, 300).path
        self.assertGreater(len(path), 1)
        with patch(
            "app.exploration.planner.posterior", return_value=(-120.0, 1.0, 1.0)
        ):
            self.assertEqual(robot.decide(grid, pos, 300).path, path)

    def test_counterfactual_uses_the_same_observations(self):
        walls, field = load_world(41)
        grid = np.full_like(walls, UNKNOWN, dtype=np.int8)
        scan(walls, BASE, grid)
        survey = Explorer("survey", BASE)
        vantage = Explorer("vantage", BASE)
        for robot in (survey, vantage):
            robot.observe(BASE, float(field[BASE]))
        choice = vantage.decide(grid, BASE, 600, compare_views=True)
        self.assertEqual(choice.alternative, survey.decide(grid, BASE, 600).path)
        self.assertEqual(choice.path, vantage.decide(grid, BASE, 600).path)
        self.assertEqual(
            simulate(41, "vantage", budget=60, weak_limit=5)["summary"],
            simulate(41, "vantage", budget=60, weak_limit=5, record=False)["summary"],
        )

    def test_all_limits_and_recordings(self):
        with (OUT / "limits.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 120)
        results = {(int(r["seed"]), float(r["limit"]), r["policy"]): r for r in rows}
        self.assertEqual(len(results), 120)
        for limit in (5, 10, 20, 30):
            path = OUT / ("runs.json.gz" if limit == 20 else f"runs-{limit}s.json.gz")
            with gzip.open(path) as file:
                data = json.load(file)
            self.assertEqual(data["weakLimit"], limit)
            self.assertEqual(len(data["scenes"]), 6)
            for scene in data["scenes"]:
                self.assertEqual(len(scene["runs"]), 5)
                for r in scene["runs"]:
                    entry = results[scene["seed"], limit, r["policy"]]
                    self.assertEqual(entry["status"], "returned")
                    history = r["history"]
                    self.assertEqual(history[0][1], history[-1][1])
                    self.assertEqual(float(entry["coverage"]), history[-1][5])
                    self.assertLessEqual(history[-1][0], 600)
                    self.assertLessEqual(history[-1][4], limit)
                    self.assertEqual(float(entry["outage"]), history[-1][4])

    def test_vantage_gazebo(self):
        rows = [
            json.loads(line)
            for line in (OUT / "gazebo-vantage-41.jsonl").read_text().splitlines()
        ]
        self.assertTrue(rows[-1]["returned"])
        self.assertLess(rows[-1]["t"], 100)
        self.assertEqual(
            [e["status"] for e in rows if e["event"] == "nav_result"], [4] * 10
        )
        self.assertIn("view", [e.get("reason") for e in rows])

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
            self.assertEqual(tuple(r["policy"] for r in s["runs"]), POLICIES)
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
