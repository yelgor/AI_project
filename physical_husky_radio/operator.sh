#!/usr/bin/env bash
set -eo pipefail
source /opt/ros/jazzy/setup.bash
exec ros2 run joy game_controller_node --ros-args -p autorepeat_rate:=20.0 -r joy:=/operator/joy
