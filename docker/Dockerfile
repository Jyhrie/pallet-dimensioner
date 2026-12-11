# syntax=docker/dockerfile:1
#
# Pallet dimensioner runtime image. Built natively on the Jetson Orin (arm64) by:
#   docker compose up -d --build
# Also builds on x86 for testing on a PC (same command).
#
# ros:jazzy-ros-base is multi-arch (amd64 + arm64). No CUDA needed by this package yet;
# swap BASE_IMAGE for a jetson-containers / Isaac ROS image matching L4T r36.x if that changes.

ARG BASE_IMAGE=ros:jazzy-ros-base

# ---------- base: ROS + build tools ----------
FROM ${BASE_IMAGE} AS base
SHELL ["/bin/bash", "-c"]
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3-colcon-common-extensions \
        python3-rosdep \
        usbutils \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /ws
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
# Big shared-memory segments so 3-4 MB point clouds reach every subscriber (see the file)
COPY docker/fastdds.xml /etc/fastdds.xml
ENV FASTRTPS_DEFAULT_PROFILES_FILE=/etc/fastdds.xml \
    FASTDDS_DEFAULT_PROFILES_FILE=/etc/fastdds.xml
# `docker compose exec ... bash` skips the entrypoint, so also source ROS in every interactive shell
RUN echo 'for f in /opt/ros/$ROS_DISTRO/setup.bash /opt/ros/$ROS_DISTRO/install/setup.bash /ws/install/setup.bash; do [ -f "$f" ] && source "$f"; done' >> /root/.bashrc
ENTRYPOINT ["/entrypoint.sh"]

# ---------- manifests: only package.xml files, so code edits don't bust the deps cache ----------
FROM base AS manifests
COPY src/ /tmp/src/
RUN mkdir -p /tmp/manifests && cd /tmp/src \
    && find . -name package.xml -exec cp --parents {} /tmp/manifests/ \;

# ---------- deps: everything listed in package.xml (realsense2_camera, foxglove_bridge, opencv, ...) ----------
FROM base AS deps
COPY --from=manifests /tmp/manifests/ /ws/src/
RUN apt-get update \
    && (rosdep init 2>/dev/null || true) \
    && rosdep update --rosdistro ${ROS_DISTRO} \
    && rosdep install --from-paths src --ignore-src -y \
    && rm -rf /var/lib/apt/lists/*

# ---------- build: compile the workspace ----------
FROM deps AS build
COPY src/ /ws/src/
RUN source /opt/ros/${ROS_DISTRO}/setup.bash 2>/dev/null \
        || source /opt/ros/${ROS_DISTRO}/install/setup.bash; \
    colcon build

# ---------- frontend: the React UI, served by the gateway ----------
FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---------- deploy: runtime deps + built workspace + UI ----------
FROM deps AS deploy
COPY --from=build /ws/install /ws/install
COPY --from=frontend /frontend/dist /ws/frontend
CMD ["ros2", "launch", "pallet_bringup", "d455.launch.py"]
