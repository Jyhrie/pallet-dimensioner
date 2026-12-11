"""Find the load on the forks and measure its bounding box (no ROS).

Input points are in the floor frame (z = height above the floor). The load is the largest
connected blob of points above `min_height` inside the measuring zone, so clutter on the
floor around it is ignored as long as it doesn't touch the load.

orientation 'forks': length along x (the forks), width along y.
orientation 'min_area': the smallest rotated rectangle around the footprint.
"""

from collections import deque
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass
class Box:
    length: float           # longer footprint side (m)
    width: float
    height: float
    center: np.ndarray      # (x, y, z) of the box centre, floor frame
    yaw: float              # direction of the length side (rad), floor frame
    points: np.ndarray      # the points that were measured


@dataclass
class Settings:
    orientation: str = 'forks'        # 'forks' | 'min_area'
    zone_min: tuple = (-1.0, -0.8)    # measuring zone on the floor (m)
    zone_max: tuple = (1.0, 0.8)
    min_height: float = 0.08          # ignore everything lower (floor noise)
    cell: float = 0.02                # occupancy grid cell (m)
    min_cell_points: int = 1          # cells with fewer points count as empty
    min_area: float = 0.1             # smallest load footprint (m^2)
    edge_percentile: float = 0.0      # per side; > 0 trims stray points but also thin parts
    height_percentile: float = 98.0   # robust top of the load


def find_load(xyz, s: Settings):
    """Points of the load blob, or None."""
    lo, hi = np.asarray(s.zone_min, np.float32), np.asarray(s.zone_max, np.float32)
    inside = np.all((xyz[:, :2] >= lo) & (xyz[:, :2] < hi), axis=1) & (xyz[:, 2] > s.min_height)
    p = xyz[inside]
    if len(p) == 0:
        return None

    shape = np.ceil((hi - lo) / s.cell).astype(int)
    ij = ((p[:, :2] - lo) / s.cell).astype(int)
    counts = np.bincount(ij[:, 0] * shape[1] + ij[:, 1], minlength=shape[0] * shape[1])
    occupied = (counts.reshape(shape) >= s.min_cell_points).astype(np.uint8)
    occupied = cv2.morphologyEx(occupied, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))   # drop specks

    n, labels, stats, _ = cv2.connectedComponentsWithStats(occupied, connectivity=8)
    if n <= 1:
        return None
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    if stats[biggest, cv2.CC_STAT_AREA] * s.cell ** 2 < s.min_area:
        return None
    return p[labels[ij[:, 0], ij[:, 1]] == biggest]


def measure_box(p, s: Settings):
    """Footprint box and height of the load points."""
    yaw = 0.0
    if s.orientation == 'min_area':
        yaw = np.radians(cv2.minAreaRect(p[:, :2].astype(np.float32))[2])
    c, sn = np.cos(yaw), np.sin(yaw)
    uv = p[:, :2] @ np.array([[c, -sn], [sn, c]])          # into the rectangle's axes
    e = s.edge_percentile
    lo, hi = np.percentile(uv, e, axis=0), np.percentile(uv, 100 - e, axis=0)
    size = hi - lo
    mid = (lo + hi) / 2
    if s.orientation == 'min_area' and size[1] > size[0]:   # make u the length side
        size, yaw = size[::-1], yaw + np.pi / 2
    yaw = (yaw + np.pi / 2) % np.pi - np.pi / 2             # same box, yaw in [-90, 90) deg
    height = float(np.percentile(p[:, 2], s.height_percentile))
    centre_xy = np.array([[c, -sn], [sn, c]]) @ mid
    return Box(float(size[0]), float(size[1]), height,
               np.array([centre_xy[0], centre_xy[1], height / 2]), float(yaw), p)


def measure(xyz, s: Settings):
    p = find_load(xyz, s)
    return None if p is None else measure_box(p, s)


class Smoother:
    """Median of the last `window` seconds of readings. Stable once that median has stayed
    within `tol` for `stable_time` seconds."""

    def __init__(self, window=1.5, tol=0.01, stable_time=1.0):
        self.window, self.tol, self.stable_time = window, tol, stable_time
        self.raw, self.medians = deque(), deque()
        self.since = None

    def reset(self):
        self.raw.clear()
        self.medians.clear()
        self.since = None

    def add(self, t, values):
        if self.since is None:
            self.since = t
        self.raw.append((t, np.asarray(values, float)))
        while t - self.raw[0][0] > self.window:
            self.raw.popleft()
        median = np.median([v for _, v in self.raw], axis=0)

        self.medians.append((t, median))
        while t - self.medians[0][0] > self.stable_time:
            self.medians.popleft()
        m = np.array([v for _, v in self.medians])
        settled = np.all(m.max(axis=0) - m.min(axis=0) <= self.tol)
        return median, bool(settled and t - self.since >= self.stable_time)
