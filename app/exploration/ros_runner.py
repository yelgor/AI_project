"""Dedicated simulator client. Only consumes SLAM, radio observations and Nav2."""

import json
import math
import sys
import time

import numpy as np

from .planner import FREE, RES, UNKNOWN, WALL, Explorer

HOME = (80, 80)


def coarsen(info, data):
    """Project the growing SLAM map into a fixed local frame at 0.5 m."""
    g = np.full((161, 161), UNKNOWN, dtype=np.int8)
    o = info.origin.position
    a = np.asarray(data).reshape(info.height, info.width)
    r, c = np.nonzero(a >= 0)
    y = HOME[0] + np.rint((o.y + (r + 0.5) * info.resolution) / RES).astype(int)
    x = HOME[1] + np.rint((o.x + (c + 0.5) * info.resolution) / RES).astype(int)
    valid = (y > 0) & (x > 0) & (y < 160) & (x < 160)
    idx = y[valid] * 161 + x[valid]
    known = np.bincount(idx, minlength=g.size)
    g.ravel()[known >= 0.6 * (RES / info.resolution) ** 2] = FREE
    g.ravel()[idx[a[r[valid], c[valid]] >= 50]] = WALL
    return g


def waypoint(path):
    # Stop before the first turn, to keep Nav2 close to the scored path.
    goal = path[1]
    for a, b in zip(path[1:3], path[2:4]):
        if (b[0] - a[0], b[1] - a[1]) != (
            path[1][0] - path[0][0],
            path[1][1] - path[0][1],
        ):
            break
        goal = b
    return (goal[1] - HOME[1]) * RES, (goal[0] - HOME[0]) * RES


def main(policy, budget):
    import rclpy
    from geometry_msgs.msg import Twist, TwistStamped
    from lifecycle_msgs.srv import GetState
    from nav2_msgs.action import NavigateToPose
    from nav_msgs.msg import OccupancyGrid
    from rclpy.action import ActionClient
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from std_msgs.msg import Float64
    from tf2_ros import Buffer, TransformException, TransformListener

    robot = Explorer(policy, HOME)
    rclpy.init(
        args=[
            "--ros-args",
            "-p",
            "use_sim_time:=true",
            "-r",
            "/tf:=/a200_0000/tf",
            "-r",
            "/tf_static:=/a200_0000/tf_static",
        ]
    )
    node = rclpy.create_node("foundry_explorer", namespace="a200_0000")
    clock = node.get_clock()
    tf = Buffer()
    listener = TransformListener(tf, node)
    client = ActionClient(node, NavigateToPose, "navigate_to_pose")
    pub = node.create_publisher(TwistStamped, "platform/cmd_vel", 10)
    grid = rssi = None
    stamp = -math.inf
    active = False
    start = None
    state = None
    last_pose = -1.0

    def mapping(msg):
        nonlocal grid
        grid = coarsen(msg.info, msg.data)

    def read(msg):
        nonlocal rssi, stamp
        if math.isfinite(msg.data):
            rssi, stamp = msg.data, time.monotonic()

    def velocity(msg):
        out = TwistStamped()
        out.header.stamp = clock.now().to_msg()
        if active and time.monotonic() - stamp < 0.8 and state is not None:
            out.twist = msg
        pub.publish(out)

    node.create_subscription(
        OccupancyGrid,
        "map",
        mapping,
        QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL),
    )
    node.create_subscription(Float64, "/foundry/rssi", read, 1)
    node.create_subscription(Twist, "nav_cmd_vel", velocity, 1)

    def now():
        return clock.now().nanoseconds * 1e-9

    def log(**data):
        print(
            json.dumps(dict(t=round(now() - (start or now()), 3), **data)), flush=True
        )

    def update():
        nonlocal state, last_pose
        rclpy.spin_once(node, timeout_sec=0.05)
        try:
            tr = tf.lookup_transform("map", "base_link", rclpy.time.Time())
        except TransformException:
            state = None
            return
        if (
            time.monotonic() - stamp > 0.8
            or now() - rclpy.time.Time.from_msg(tr.header.stamp).nanoseconds / 1e9 > 1.0
        ):
            state = None
            return
        p = tr.transform.translation
        pos = HOME[0] + round(p.y / RES), HOME[1] + round(p.x / RES)
        state = (pos, p.x, p.y)
        if start is not None and now() - last_pose >= 0.5:
            log(event="pose", x=p.x, y=p.y, rssi=rssi)
            last_pose = now()
        if start is not None and robot.samples.get(pos) != rssi:
            robot.observe(pos, rssi)
            log(event="sample", x=p.x, y=p.y, rssi=rssi)

    try:
        deadline = time.monotonic() + 150
        while grid is None or state is None or not client.server_is_ready():
            update()
            if time.monotonic() > deadline:
                raise RuntimeError(
                    f"Readiness timeout: map={grid is not None}, pose+radio={state}, nav={client.server_is_ready()}"
                )
        lifecycle = node.create_client(GetState, "bt_navigator/get_state")
        while time.monotonic() < deadline:
            if not lifecycle.wait_for_service(timeout_sec=0.2):
                continue
            check = lifecycle.call_async(GetState.Request())
            while not check.done() and time.monotonic() < deadline:
                update()
            if check.done() and check.result().current_state.label == "active":
                break
            time.sleep(0.1)
        else:
            raise RuntimeError("Nav2 lifecycle activation timed out")
        start = now()
        deadline = time.monotonic() + budget * 4 + 60
        failures = 0
        while now() - start < budget and time.monotonic() < deadline:
            update()
            if state is None:
                continue
            pos, x, y = state
            robot.observe(pos, rssi)
            # Include slow turns and repeated action startup when reserving the trip home.
            action = robot.decide(
                grid, pos, budget - (now() - start), home_speed=0.13, reserve=22.0
            )
            visible = np.flatnonzero(grid.ravel() == FREE)
            log(
                event="map",
                free=visible.tolist(),
                walls=np.flatnonzero(grid.ravel() == WALL).tolist(),
                risk=np.rint(action.risk.ravel()[visible] * 100).astype(int).tolist(),
            )
            if len(action.path) < 2:
                log(event="stop", reason=action.reason, returned=pos == HOME, x=x, y=y)
                return (
                    0
                    if pos == HOME and robot.returning and len(robot.samples) > 1
                    else 2
                )
            tx, ty = waypoint(action.path)
            goal = NavigateToPose.Goal()
            goal.pose.header.frame_id = "map"
            goal.pose.header.stamp = clock.now().to_msg()
            goal.pose.pose.position.x, goal.pose.pose.position.y = tx, ty
            half = math.atan2(ty - y, tx - x) / 2
            goal.pose.pose.orientation.z, goal.pose.pose.orientation.w = (
                math.sin(half),
                math.cos(half),
            )
            log(
                event="plan",
                reason=action.reason,
                x=x,
                y=y,
                rssi=rssi,
                target=[tx, ty],
                known=int((grid == FREE).sum()),
                risk=max(float(action.risk[p]) for p in action.path[1:]),
            )
            send = client.send_goal_async(goal)
            until = time.monotonic() + 10
            while not send.done() and time.monotonic() < until:
                update()
            if not send.done() or not send.result().accepted:
                raise RuntimeError("Nav2 goal not accepted")
            handle = send.result()
            future = handle.get_result_async()
            active = True
            end = min(start + budget, now() + 28)
            was_good = rssi >= robot.threshold
            while not future.done() and now() < end and time.monotonic() < deadline:
                update()
                if state is None or (
                    policy != "frontier"
                    and was_good
                    and rssi < robot.threshold
                    and not robot.returning
                ):
                    break
            active = False
            velocity(Twist())
            if not future.done():
                handle.cancel_goal_async()
                until = time.monotonic() + 5
                while not future.done() and time.monotonic() < until:
                    update()
                if not future.done():
                    raise RuntimeError("Cancellation timeout")
            result = future.result().status
            log(event="nav_result", status=result)
            failures = 0 if result == 4 else failures + 1
            if failures >= 3:
                raise RuntimeError("Three consecutive incomplete goals")
        log(event="timeout")
        return 2
    finally:
        active = False
        velocity(Twist())
        listener.unregister()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], float(sys.argv[2])))
