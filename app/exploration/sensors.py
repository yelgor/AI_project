"""Gazebo sensor side only. Analytic 2D LaserScan of the static box scene."""

import math

import numpy as np

from .world import BASE, RES, load_world, make_world


def ranges(boxes, x, y, yaw):
    """Exact ray/AABB intersections at the robot's horizontal scan plane."""
    angles = np.arange(360) * math.pi / 180 - math.pi + yaw
    directions = np.stack([np.cos(angles), np.sin(angles)], axis=-1)
    directions[np.abs(directions) < 1e-10] = 1e-10
    origin = np.array([x, y])
    a, b = (boxes[:, None, :, :] - origin) / directions[:, None, :]
    entry = np.minimum(a, b).max(axis=-1)
    exit_ = np.maximum(a, b).min(axis=-1)
    nearest = np.where((exit_ >= entry) & (entry > 0), entry, np.inf).min(axis=1)
    return np.minimum(nearest, 6.05).astype("f")


def main(seed):
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import LaserScan
    from std_msgs.msg import Float64
    from tf2_msgs.msg import TFMessage

    scene, _ = make_world(seed)
    walls, field = load_world(seed)
    solids = [o for o in scene["objects"] if o["id"] != "floor"]
    centers = np.array([o["center"][:2] for o in solids])
    half = np.array([o["size"][:2] for o in solids]) / 2
    boxes = np.array([centers - half, centers + half])
    rclpy.init(args=[])
    node = rclpy.create_node("foundry_sensors")
    laser = node.create_publisher(LaserScan, "/a200_0000/scan", 10)
    radio = node.create_publisher(Float64, "/foundry/rssi", 10)
    last = -1.0

    def sense(msg):
        nonlocal last
        for item in msg.transforms:
            if item.child_frame_id != "a200_0000/robot":
                continue
            now = item.header.stamp.sec + item.header.stamp.nanosec / 1e9
            if now - last < 0.095:
                return
            last = now
            p, q = item.transform.translation, item.transform.rotation
            yaw = math.atan2(
                2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)
            )
            scan = LaserScan()
            scan.header.stamp = item.header.stamp
            scan.header.frame_id = "base_link"
            scan.angle_min, scan.angle_increment = -math.pi, math.pi / 180
            scan.angle_max = scan.angle_min + 359 * scan.angle_increment
            scan.range_min, scan.range_max, scan.scan_time = 0.1, 6.1, 0.1
            scan.ranges = ranges(boxes, p.x, p.y, yaw).tolist()
            laser.publish(scan)
            r, c = BASE[0] + round(p.y / RES), BASE[1] + round(p.x / RES)
            if 0 <= r < len(walls) and 0 <= c < walls.shape[1] and not walls[r, c]:
                radio.publish(Float64(data=float(field[r, c])))

    node.create_subscription(
        TFMessage, "/simulation/poses", sense, qos_profile_sensor_data
    )
    from rclpy.executors import ExternalShutdownException

    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    import sys

    main(int(sys.argv[1]))
