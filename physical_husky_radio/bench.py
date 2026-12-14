"""Loopback check only. Private, localhost-only domain with a mock mux and no hardware."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--trace", type=Path, help="Save the observed loopback commands as JSON"
    )
    args = parser.parse_args()
    log = []
    os.environ.update(ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST", ROS_DOMAIN_ID="91")
    import rclpy
    from geometry_msgs.msg import TwistStamped
    from sensor_msgs.msg import Joy

    rclpy.init(args=[])
    node = rclpy.create_node("twist_mux", namespace="bench")
    pub = node.create_publisher(Joy, "/bench/joy", 1)
    samples = []
    node.create_subscription(
        TwistStamped,
        "/bench/operator/cmd_vel",
        lambda m: samples.append(m.twist.linear.x),
        1,
    )
    root = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory() as folder:
        profile = Path(folder) / "profile.json"
        profile.write_text(
            (root / "profile.json")
            .read_text()
            .replace("/operator/joy", "/bench/joy")
            .replace("/a200_0000/", "/bench/")
        )
        proc = subprocess.Popen(
            [
                sys.executable,
                str(root / "receiver.py"),
                "--profile",
                str(profile),
                "--publish-to-mux",
            ]
        )

        start = time.monotonic()

        def phase(seconds, hold):
            samples.clear()
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if hold is not None:
                    msg = Joy()
                    msg.header.stamp = node.get_clock().now().to_msg()
                    msg.buttons = [0] * 9 + [hold]
                    msg.axes = [0.0, float(hold)]
                    pub.publish(msg)
                rclpy.spin_once(node, timeout_sec=0.02)
                time.sleep(0.025)
            if not samples:
                raise RuntimeError("No commands from receiver")
            log.append(
                dict(
                    t=round(time.monotonic() - start, 3),
                    hold=hold,
                    speed=samples[-1],
                    samples=len(samples),
                )
            )
            return samples[-1]

        try:
            for seconds, hold, expected in [
                (3.0, 1, 0.0),
                (0.5, 0, 0.0),
                (0.6, 1, 0.2),
                (0.6, None, 0.0),
                (0.5, 1, 0.0),
                (0.5, 0, 0.0),
                (0.6, 1, 0.2),
                (0.5, 0, 0.0),
            ]:
                observed = phase(seconds, hold)
                if abs(observed - expected) >= 1e-6:
                    raise RuntimeError(f"Expected {expected} m/s, received {observed}")
            if args.trace:
                args.trace.write_text(json.dumps(log, indent=2) + "\n")
            print(
                "PASS: locked, release, hold, timeout, reconnect interlock, rearm, release"
            )
        finally:
            proc.terminate()
            proc.wait(timeout=4)
            node.destroy_node()
            rclpy.shutdown()


if __name__ == "__main__":
    main()
