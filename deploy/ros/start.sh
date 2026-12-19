#!/usr/bin/env bash
set -eo pipefail

source /opt/ros/humble/setup.bash
set -u

python3 -m app.ros_bridge.worker &
worker_pid=$!
ros2 launch rosbridge_server rosbridge_websocket_launch.xml port:=9090 &
bridge_pid=$!

stop_children() {
  kill -TERM "$worker_pid" "$bridge_pid" 2>/dev/null || true
  wait "$worker_pid" "$bridge_pid" 2>/dev/null || true
}

trap stop_children EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
wait -n "$worker_pid" "$bridge_pid"
