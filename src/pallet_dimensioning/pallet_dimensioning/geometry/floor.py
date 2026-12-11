"""Floor plane (no ROS): fit it, and build the floor frame where z = height above the floor.

A plane is (normal, d) with the normal pointing up, so height(p) = p @ normal + d.
"""

import numpy as np


def fit_plane(xyz, threshold=0.03, iterations=200, max_tilt_deg=20.0, seed=0):
    """RANSAC for the dominant near-horizontal plane, refined on its inliers."""
    xyz = np.asarray(xyz, np.float64)
    if len(xyz) < 3:
        raise ValueError('not enough points for a plane')
    rng = np.random.default_rng(seed)
    sample = xyz if len(xyz) <= 20000 else xyz[rng.choice(len(xyz), 20000, replace=False)]
    min_nz = np.cos(np.radians(max_tilt_deg))

    best, best_count = None, 0
    for _ in range(iterations):
        a, b, c = sample[rng.choice(len(sample), 3, replace=False)]
        n = np.cross(b - a, c - a)
        norm = np.linalg.norm(n)
        if norm < 1e-9 or abs(n[2]) / norm < min_nz:
            continue
        n /= norm
        count = np.count_nonzero(np.abs((sample - a) @ n) < threshold)
        if count > best_count:
            best, best_count = (n, a), count
    if best is None:
        raise ValueError('no near-horizontal plane found')
    n, a = best
    return refine_plane(xyz[np.abs((xyz - a) @ n) < threshold])


def refine_plane(xyz):
    """Least-squares plane through the points."""
    c = xyz.mean(axis=0)
    n = np.linalg.svd(xyz - c, full_matrices=False)[2][2]
    if n[2] < 0:
        n = -n
    return n, float(-n @ c)


def floor_frame(normal, d):
    """T_floor_world: smallest rotation taking the normal to +z, and z = 0 on the floor."""
    n = np.asarray(normal, float)
    z = np.array([0.0, 0.0, 1.0])
    v, c = np.cross(n, z), float(n @ z)
    s = np.linalg.norm(v)
    R = np.eye(3)
    if s > 1e-9:
        K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
        R = np.eye(3) + K + K @ K * ((1 - c) / s ** 2)
    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = -(R @ (-d * n))          # the floor point under the world origin becomes the origin
    return T


def tilt_deg(normal):
    return float(np.degrees(np.arccos(np.clip(normal[2], -1.0, 1.0))))


def camera_floor(xyz, normal, d, search=0.10, band=0.03, min_points=200):
    """How one camera sees the floor against the shared floor plane (normal, d).

    Returns (offset, slope_x, slope_y): the camera's floor height above the shared floor at the world
    origin (m), and how much steeper it rises along world x and y (degrees). None if too few points.
    The camera's floor is found near the shared one, then refined around its own level, so a camera
    that is a few cm off still finds its floor and not the bottom of the load.
    """
    n = np.asarray(normal, float)
    h = np.asarray(xyz, float) @ n + d
    near = np.abs(h) < search
    if np.count_nonzero(near) < min_points:
        return None
    level = float(np.median(h[near]))
    for _ in range(3):
        sel = np.abs(h - level) < band
        if np.count_nonzero(sel) < min_points:
            return None
        level = float(np.median(h[sel]))
    n_cam, d_cam = refine_plane(np.asarray(xyz, float)[sel])
    z0 = -d_cam / n_cam[2]                              # camera floor above the origin
    offset = float(np.array([0.0, 0.0, z0]) @ n + d)
    slope = lambda m, i: np.degrees(np.arctan2(-m[i], m[2]))  # noqa: E731
    return offset, float(slope(n_cam, 0) - slope(n, 0)), float(slope(n_cam, 1) - slope(n, 1))
