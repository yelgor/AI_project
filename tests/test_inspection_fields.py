import base64
import gzip
import json
import unittest

import numpy as np

from app.exploration.planner import FREE, UNKNOWN
from app.inspection.fields import direct_layer, forecast
from scripts.inspection_lab import OUT


class InspectionDisplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(gzip.decompress((OUT / "study.json.gz").read_bytes()))

    def test_object_masks_reproduce_recorded_direct_channel(self):
        count = 0
        for seed in self.data["scenes"]:
            runs = [r for r in self.data["runs"] if r["summary"]["seed"] == int(seed)]
            layer = direct_layer(int(seed), runs)
            for run in runs:
                for f in run["frames"]:
                    index = f["pos"]
                    n = sum(
                        index in layer["masks"][",".join(map(str, coords))]
                        for coords in f["objects"].values()
                    )
                    value = max(-120, layer["static"][index] - 16 * n - f["fade"])
                    self.assertAlmostEqual(value, f["direct"], delta=0.051)
                    count += 1
        self.assertEqual(count, 10596)

    def test_forecast_is_causal_and_only_includes_known_free_cells(self):
        run = self.data["runs"][0]
        scene = self.data["scenes"][str(run["summary"]["seed"])]
        shape = (scene["h"], scene["w"])
        full = forecast({"frames": run["frames"][:16]}, shape)
        self.assertEqual(full[:8], forecast({"frames": run["frames"][:8]}, shape))
        grid = np.full(shape, UNKNOWN, np.int8)
        for f, encoded in zip(run["frames"], full):
            for j, state in f["delta"]:
                grid.flat[j] = state
            self.assertGreater(np.sum(grid == UNKNOWN), 0)
            self.assertEqual(len(base64.b64decode(encoded)), np.sum(grid == FREE))
