import json
import unittest
from pathlib import Path

from physical_husky_radio.receiver import Gate


class GateTest(unittest.TestCase):
    def setUp(self):
        self.c = json.loads(Path(__file__).with_name("profile.json").read_text())
        self.g = Gate(self.c)
        self.i = 0

    def send(self, hold=1, axis=1.0, stop=0, age=0):
        self.i += 1
        stamp = 10**9 + self.i * 10**7
        self.g.receive(
            [0.0, axis], [0, stop] + [0] * 7 + [hold], stamp, stamp + age, 0.01 * self.i
        )
        return self.g.output(0.01 * self.i)

    def test_loss_and_reconnect(self):
        self.assertEqual(self.send(), (0, 0))
        self.send(0, 0)
        self.assertEqual(self.send(), (0.2, 0))
        self.assertEqual(self.g.output(0.3), (0, 0))
        self.assertEqual(self.send(), (0, 0))
        self.send(0, 0)
        self.assertEqual(self.send(stop=1), (0, 0))
        self.assertEqual(self.send(), (0, 0))

    def test_invalid(self):
        self.send(0, 0)
        self.assertEqual(self.send(axis=float("nan")), (0, 0))
        self.send(0, 0)
        self.assertEqual(self.send(age=400000000), (0, 0))
        self.g.receive([], [], 3000000000, 3000000000, 2)
        self.assertEqual(self.g.output(2), (0, 0))
        with self.assertRaises(ValueError):
            Gate(dict(self.c, mux_input="/a200_0000/platform/cmd_vel"))

    def test_release(self):
        self.send(0, 0)
        self.assertEqual(self.send(axis=-0.5), (-0.1, 0))
        self.assertEqual(self.send(0, 0), (0, 0))
