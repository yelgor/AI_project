#!/usr/bin/env bash
# Run in a dedicated simulator container, with no physical DDS peers.
set -eo pipefail
cd /project
source /opt/ros/jazzy/setup.bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_DOMAIN_ID=87 GZ_PARTITION=foundry_lab
export RADIO_LAB_SLAM=1 RADIO_LAB_RUNTIME=/project/.runtime/foundry
export OPENBLAS_NUM_THREADS=1 ROS_LOG_DIR=/tmp/ros-log GZ_HOMEDIR=/tmp/gazebo-user
seed=${1:-17}
policy=${2:-predictive}
seconds=${3:-600}
[[ "$seed" =~ ^[0-9]+$ && "$policy" =~ ^(reactive|predictive|frontier|vantage|survey)$ && "$seconds" =~ ^[1-9][0-9]*$ ]] || exit 64
mkdir -p "$RADIO_LAB_RUNTIME/navigation"
cp "research/exploration/$seed.sdf" "$RADIO_LAB_RUNTIME/world.sdf"
python3 -c 'import json,sys; print(json.dumps(dict(scenario=json.load(open(sys.argv[1])))))' "research/exploration/$seed.json" >"$RADIO_LAB_RUNTIME/active_scene.json"
python3 scripts/prepare_robot.py /tmp/clearpath
setsid ros2 launch /project/launch/husky.launch.py >"$RADIO_LAB_RUNTIME/gazebo.log" 2>&1 &
launch=$!
python3 -m app.exploration.sensors "$seed" >"$RADIO_LAB_RUNTIME/sensors.log" 2>&1 &
sensor=$!
trap 'kill -TERM -- "-$launch" 2>/dev/null || true; kill "$sensor" 2>/dev/null || true; wait "$launch" || true' EXIT
python3 -u -m app.exploration.ros_runner "$policy" "$seconds" | tee "$RADIO_LAB_RUNTIME/$seed-$policy.jsonl"
