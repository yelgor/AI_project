"""Integrity checks for the offline Sionna-grid screening, not a Nav2 test."""
import unittest
from pathlib import Path

from scripts.audit_radio_routes import audit

ARCHIVE = Path(__file__).resolve().parents[1] / 'examples/experiments/shadow-benchmark/baseline-100.zip'


class RouteAuditTest(unittest.TestCase):
    def test_two_passages_in_recorded_field(self):
        result = audit(ARCHIVE, 'shadow-a', (7, -6), (-2, 6))
        short, safe = result['ordinary_grid_route'], result['oracle_sampled_good_route']
        self.assertEqual(result['purpose'], 'offline_oracle_screening_only')
        self.assertEqual((short['length_m'], safe['length_m']), (21., 23.))
        self.assertEqual(short['below_threshold_samples'], 14)
        self.assertEqual(safe['below_threshold_samples'], 0)
        self.assertEqual(safe['unknown_samples'], 0)
        self.assertEqual(short['samples'][0]['xy_m'], [7., -6.])
        self.assertEqual(short['samples'][-1]['xy_m'], [-2., 6.])

    def test_sampled_short_gap_and_uncovered_target(self):
        gap = audit(ARCHIVE, 'shadow-a', (5, -6), (6, -1))
        self.assertEqual(gap['ordinary_grid_route']['below_threshold_samples'], 1)
        uncovered = audit(ARCHIVE, 'shadow-a', (7, -6), (4, 3))
        self.assertIsNotNone(uncovered['ordinary_grid_route'])
        self.assertIsNone(uncovered['oracle_sampled_good_route'])
        self.assertLess(uncovered['ordinary_grid_route']['samples'][-1]['rssi_dbm'], -47)

    def test_bad_input_rejected(self):
        with self.assertRaisesRegex(ValueError, 'not a free recorded grid point'):
            audit(ARCHIVE, 'shadow-a', (0, 0), (-2, 6))
        with self.assertRaisesRegex(ValueError, 'Expected exactly one reference'):
            audit(ARCHIVE, 'not-a-field', (7, -6), (-2, 6))


if __name__ == '__main__':
    unittest.main()
