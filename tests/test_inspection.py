import csv
import gzip
import json
import math
import unittest
from unittest.mock import patch

import numpy as np

from app.exploration.world import BASE, load_world
from app.inspection.controller import relay_decision
from app.inspection.mission import simulate
from app.inspection.power import Battery
from app.inspection.site import network, reveal
from app.inspection.transport import Transport
from scripts.inspection_lab import OUT


class InspectionTests(unittest.TestCase):
    def test_transport_disconnected_then_late(self):
        link = Transport(17)
        link.report(0, 1)
        for i in range(31):
            link.advance(i, 1, -110, i, 20)
        self.assertIsNone(link.reports[1][1])
        self.assertEqual(link.map_index, -1)
        self.assertEqual(link.quality, 0)
        self.assertGreater(link.queued, 768)
        for t in range(31, 35):
            link.advance(t, 1, -40, t, 0)
        self.assertGreater(link.map_index, 0)
        self.assertEqual(link.timely(), 0)
        self.assertGreater(link.reports[1][1], 30)
        self.assertEqual(link.queued, 0)
        self.assertEqual(link.quality, 100)

    def test_packet_priority_and_partial_map(self):
        link = Transport(5)
        link.advance(0, 1, -110, 0, 8)
        link.advance(1, 1, -110, 1, 30)
        link.advance(2, 1, -110, 2, 21)
        self.assertEqual(link.queued, 36 + 32 + 26)
        link.report(3, 8)
        link.advance(3, 1, -72, 3, 0)
        self.assertEqual(link.map_index, -1)
        self.assertLess(link.pending[0].left, 768)
        link.advance(4, 1, -40, 4, 0)
        self.assertEqual(link.timely(), 1)
        self.assertLessEqual(link.map_index, 4)

    def test_energy_and_relay_constraints(self):
        pack = Battery(10)
        pack.step((3, 4), (4, 4), 1, False, 0.2)
        self.assertGreater(pack.parts["turn"], 0)
        self.assertAlmostEqual(pack.left, 10 - sum(pack.parts.values()))
        self.assertGreater(pack.reserve(15, 42), pack.reserve(15))
        grid = np.zeros((26, 26), int)
        pos = (19, 19)
        for mode in ("reactive", "predictive", "distance"):
            self.assertFalse(relay_decision(mode, pos, -95, [], grid, {pos: -95})[0])
            self.assertFalse(
                relay_decision(mode, pos, -66, [(5, 12), (16, 16)], grid, {pos: -66})[0]
            )
        field = np.full_like(grid, -108.0, dtype=float)
        field[12, 12] = -55
        db, source, _, _ = network(field, grid, [(12, 12)], {}, 0, pos)
        self.assertEqual(source, 1)
        self.assertLessEqual(db, -55)
        field[12, 12] = -120
        self.assertEqual(network(field, grid, [(12, 12)], {}, 0, pos)[1], 0)

    def test_causal_measurements_and_occlusion(self):
        walls = np.zeros((26, 26), bool)
        walls[:, 12] = True
        grid = np.full_like(walls, -1, dtype=np.int8)
        visible = reveal(walls, (11, 9), grid)
        self.assertFalse(visible[:, 13:].any())
        walls, field = load_world(41)
        altered = field.copy()
        altered[-10:, :] = -19
        expected = simulate(seconds=36)
        with patch("app.inspection.mission.load_world", return_value=(walls, altered)):
            self.assertEqual(expected, simulate(seconds=36))

    def test_full_record_matrix(self):
        with gzip.open(OUT / "study.json.gz") as f:
            data = json.load(f)
        with open(OUT / "results.csv") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 48)
        self.assertEqual(len(data["runs"]), 48)
        combinations = set()
        for run, row in zip(data["runs"], rows):
            s = run["summary"]
            frames = run["frames"]
            combinations.add(
                (s["seed"], s["policy"], s["capacity"], s["margin"], s["dynamic"])
            )
            self.assertEqual({k: str(v) for k, v in s.items()}, row)
            w = data["scenes"][str(s["seed"])]["w"]
            reported = set()
            prev_index = -1
            for i, f in enumerate(frames):
                self.assertLess(f["operator"], i)
                self.assertGreaterEqual(f["operator"], prev_index)
                prev_index = f["operator"]
                self.assertGreaterEqual(f["energy"], 0)
                self.assertAlmostEqual(
                    f["energy"] + sum(f["parts"].values()), s["capacity"], delta=0.0001
                )
                self.assertLessEqual(len(f["relays"]), 2)
                self.assertGreaterEqual(f["db"], f["direct"])
                self.assertLessEqual(f["source"], len(f["relays"]))
                if not s["dynamic"]:
                    self.assertEqual(f["objects"], {})
                if s["policy"] == "off":
                    self.assertEqual(f["relays"], [])
                for cells in f["objects"].values():
                    self.assertTrue(
                        all(
                            math.dist(divmod(f["pos"], w), divmod(c, w)) > 1.4
                            for c in cells
                        )
                    )
                for tag, (sent, received) in f["reports"].items():
                    if received is not None:
                        self.assertGreaterEqual(received, sent)
                        self.assertLessEqual(received, f["t"] + 0.001)
                    if tag not in reported:
                        reported.add(tag)
                        scan = frames[i - 5 : i]
                        self.assertEqual([a["progress"] for a in scan], list(range(5)))
                        self.assertTrue(
                            all(
                                a["target"] == int(tag) and a["pos"] == f["pos"]
                                for a in scan
                            )
                        )
                        self.assertLessEqual(
                            math.dist(divmod(f["pos"], w), divmod(f["found"][tag], w)),
                            4,
                        )
            self.assertEqual(s["returned"], frames[-1]["pos"] == BASE[0] * w + BASE[1])
            self.assertLessEqual(frames[-1]["t"], 600)
            self.assertEqual(s["timely"], frames[-1]["timely"])
        self.assertEqual(len(combinations), 48)

    def test_replay_is_reproducible(self):
        with gzip.open(OUT / "study.json.gz") as f:
            runs = json.load(f)["runs"]
        for margin in (12, 42):
            r = simulate(capacity=9, margin=margin)
            self.assertIn(r, runs)
            self.assertEqual(r["summary"]["returned"], margin == 42)
