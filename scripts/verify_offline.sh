#!/usr/bin/env bash
# Run from a terminal with ROS 2 sourced. The tests use in-process ROS nodes and simulated I/O only.
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
: "${ROS_DISTRO:?请先加载 ROS 2 环境，例如 source /opt/ros/humble/setup.bash}"
run_dir="$(mktemp -d "${TMPDIR:-/tmp}/pickup-review.XXXXXXXX")"
echo "离线检查输出目录 $run_dir"
export ROS_LOCALHOST_ONLY=1 ROS_LOG_DIR="$run_dir/roslog"
mkdir -p "$ROS_LOG_DIR"
for script in scripts/*.sh; do bash -n "$script"; done
python3 scripts/test_protocol.py
python3 -m pytest -q -rs -p no:cacheprovider
gcc -std=c11 -Wall -Wextra -Werror -Ifirmware/ra8/include \
    firmware/ra8/src/{main,app,arm,board_hal_stub,comm,line_follow,motor,obstacle,voice}.c \
    -lm -o "$run_dir/firmware-stub"
unset PYTHONDONTWRITEBYTECODE
colcon --log-base "$run_dir/log" build --base-paths ros2_ws/src \
    --build-base "$run_dir/build" --install-base "$run_dir/install"
# ROS environment hooks may reference unset variables.
set +u
source "$run_dir/install/setup.bash"
set -u
for file in ros2_ws/src/pickup_*/launch/*.launch.py; do
    pkg="${file#ros2_ws/src/}"
    echo "检查启动参数 $file"
    ros2 launch "${pkg%%/*}" "${file##*/}" --show-args
done
