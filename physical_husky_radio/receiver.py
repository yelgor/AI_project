"""ROS 2 Jazzy operator link. Monitor-only unless explicitly enabled on the robot."""

import argparse
import json
import math
import re
import subprocess
import threading
import time
from pathlib import Path


def validate(cfg):
    for k in ("linear_axis", "angular_axis", "hold_button", "stop_button"):
        if type(cfg[k]) is not int or not 0 <= cfg[k] < 64:
            raise ValueError(k)
    if (
        cfg["hold_button"] == cfg["stop_button"]
        or cfg["linear_axis"] == cfg["angular_axis"]
    ):
        raise ValueError("Duplicate controls")
    for k, maximum in [
        ("deadzone", 0.4),
        ("timeout_s", 0.4),
        ("max_linear_mps", 0.3),
        ("max_angular_radps", 0.6),
    ]:
        if not 0 < float(cfg[k]) <= maximum:
            raise ValueError(k)
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,15}", cfg["wifi_interface"]):
        raise ValueError("Invalid interface")
    if not re.fullmatch("/[a-zA-Z0-9_/]+/operator/cmd_vel", cfg["mux_input"]):
        raise ValueError("Use dedicated operator input, not platform output")


class Gate:
    """Require a fresh neutral release at startup, after loss and after a stop."""

    def __init__(self, cfg):
        validate(cfg)
        self.cfg = cfg
        self.last_stamp = 0
        self.reset("locked")

    def reset(self, reason):
        self.ready = False
        self.vel = (0.0, 0.0)
        self.state = reason
        self.until = -math.inf

    def receive(self, axes, buttons, stamp_ns, now_ns, mono):
        c = self.cfg
        if mono >= self.until:
            self.reset("timeout")
        age = (now_ns - stamp_ns) * 1e-9
        if stamp_ns <= self.last_stamp or age < -0.02 or age >= c["timeout_s"]:
            self.reset("clock / stale")
            return
        self.last_stamp = stamp_ns
        try:
            x, z = axes[c["linear_axis"]], axes[c["angular_axis"]]
            hold, stop = buttons[c["hold_button"]], buttons[c["stop_button"]]
            if (
                not all(math.isfinite(v) and abs(v) <= 1.0 for v in (x, z))
                or hold not in (0, 1)
                or stop != 0
            ):
                self.reset("stop / invalid")
                return
        except (IndexError, TypeError):
            self.reset("mapping")
            return
        self.until = mono + c["timeout_s"] - max(age, 0.0)
        if not hold:
            self.ready = max(abs(x), abs(z)) <= c["deadzone"]
            self.state = "ready" if self.ready else "center sticks"
            self.vel = (0.0, 0.0)
        elif self.ready:
            self.state = "held"
            self.vel = tuple(
                float(v * scale) if abs(v) > c["deadzone"] else 0.0
                for v, scale in ((x, c["max_linear_mps"]), (z, c["max_angular_radps"]))
            )

    def output(self, mono):
        if mono >= self.until:
            self.reset("timeout")
        return self.vel


def wifi(interface):
    try:
        reply = subprocess.run(
            ["iw", "dev", interface, "link"],
            capture_output=True,
            text=True,
            timeout=0.7,
            check=True,
        )
        match = re.search(r"signal:\s*(-?\d+(?:\.\d+)?)\s*dBm", reply.stdout)
        return float(match[1]) if match else None
    except (OSError, subprocess.SubprocessError):
        return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--profile", type=Path, default=Path(__file__).with_name("profile.json")
    )
    p.add_argument("--publish-to-mux", action="store_true")
    p.add_argument("--log", type=Path)
    a = p.parse_args()
    c = json.loads(a.profile.read_text())
    gate = Gate(c)
    import rclpy
    from geometry_msgs.msg import TwistStamped
    from nav_msgs.msg import Odometry
    from rclpy.executors import ExternalShutdownException
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import Joy

    rclpy.init(args=[])
    node = rclpy.create_node("operator_radio_receiver")
    pub = (
        node.create_publisher(TwistStamped, c["mux_input"], 1)
        if a.publish_to_mux
        else None
    )
    print("MUX ENABLED" if pub else "MONITOR ONLY", flush=True)
    logfile = a.log.open("x") if a.log else None
    position = signal = None
    prev = 0.0

    def sample():
        nonlocal signal
        while rclpy.ok():
            signal = (wifi(c["wifi_interface"]), time.monotonic())
            time.sleep(0.5)

    def odom(msg):
        nonlocal position
        pos = msg.pose.pose.position
        position = ([pos.x, pos.y], time.monotonic())

    def joy(msg):
        stamp = msg.header.stamp
        gate.receive(
            msg.axes,
            msg.buttons,
            stamp.sec * 10**9 + stamp.nanosec,
            time.time_ns(),
            time.monotonic(),
        )

    def step():
        nonlocal prev
        now = time.monotonic()
        v, w = gate.output(now)
        if pub:
            msg = TwistStamped()
            msg.header.stamp = node.get_clock().now().to_msg()
            peers = node.get_subscriptions_info_by_topic(c["mux_input"])
            matched = (
                len(peers) == 1
                and peers[0].node_namespace.rstrip("/") + "/" + peers[0].node_name
                == c["mux_node"]
            )
            if (
                matched
                and pub.get_subscription_count() == 1
                and node.count_publishers(c["joy_topic"]) == 1
            ):
                msg.twist.linear.x, msg.twist.angular.z = v, w
            else:
                gate.reset("check endpoints")
            pub.publish(msg)
        if now - prev > 0.25:
            prev = now
            row = json.dumps(
                dict(
                    unix_ns=time.time_ns(),
                    mode="mux" if pub else "monitor",
                    state=gate.state,
                    requested=[v, w],
                    rssi_dbm=signal[0] if signal and now - signal[1] < 1.5 else None,
                    odom_xy=position[0]
                    if position and now - position[1] < 0.5
                    else None,
                )
            )
            print(row, flush=True)
            if logfile:
                print(row, file=logfile, flush=True)

    threading.Thread(target=sample, daemon=True).start()
    node.create_subscription(Joy, c["joy_topic"], joy, qos_profile_sensor_data)
    node.create_subscription(Odometry, c["odom_topic"], odom, qos_profile_sensor_data)
    node.create_timer(0.05, step)
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if pub and rclpy.ok():
            pub.publish(TwistStamped())
        if logfile:
            logfile.close()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
