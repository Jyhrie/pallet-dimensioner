#!/bin/bash
set -e

# Official ROS images install to /opt/ros/<distro>; jetson-containers builds to /opt/ros/<distro>/install
if [ -f "/opt/ros/${ROS_DISTRO}/setup.bash" ]; then
    source "/opt/ros/${ROS_DISTRO}/setup.bash"
elif [ -f "/opt/ros/${ROS_DISTRO}/install/setup.bash" ]; then
    source "/opt/ros/${ROS_DISTRO}/install/setup.bash"
fi

# Our workspace, once built
if [ -f /ws/install/setup.bash ]; then
    source /ws/install/setup.bash
fi

# ipc: host keeps FastDDS shared-memory segments in the host's /dev/shm (RAM). A stopped stack leaves
# them behind and every restart adds more; remove the ones no live process uses.
fastdds shm clean > /dev/null 2>&1 || true

exec "$@"
