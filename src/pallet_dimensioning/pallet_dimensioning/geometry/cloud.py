"""Point cloud filters (no ROS). Clouds are (N, 3) float arrays in metres."""

import numpy as np


def crop_box(xyz, lo, hi):
    """Points inside the axis-aligned box [lo, hi]."""
    lo, hi = np.asarray(lo, np.float32), np.asarray(hi, np.float32)
    return xyz[np.all((xyz >= lo) & (xyz <= hi), axis=1)]


def voxel_downsample(xyz, leaf, min_points=1):
    """One point per occupied `leaf`-sized cube, at the centroid of the points in it.
    Cubes with fewer than `min_points` points are dropped. Returns (M, 3) float32."""
    xyz = np.asarray(xyz, np.float32)
    if len(xyz) == 0 or leaf <= 0:
        return xyz
    q = np.floor(xyz / leaf).astype(np.int64)
    q -= q.min(axis=0)
    dims = q.max(axis=0) + 1
    key = (q[:, 0] * dims[1] + q[:, 1]) * dims[2] + q[:, 2]
    _, cell, counts = np.unique(key, return_inverse=True, return_counts=True)
    sums = np.stack([np.bincount(cell, weights=xyz[:, i], minlength=len(counts)) for i in range(3)], 1)
    keep = counts >= max(int(min_points), 1)
    return (sums[keep] / counts[keep, None]).astype(np.float32)
