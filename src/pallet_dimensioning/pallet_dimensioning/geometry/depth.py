"""Depth images (no ROS): temporal noise filter and conversion to points. Depth in metres, 0 = no data."""

import numpy as np


def temporal_filter(state, depth, alpha, jump):
    """Running average per pixel: noise drops by about sqrt(alpha / (2 - alpha)).
    A pixel that changes by more than `jump` (something moved) restarts from the new value."""
    if state is None or state.shape != depth.shape:
        return depth.astype(np.float32).copy()
    valid = (depth > 0) & (state > 0)
    steady = valid & (np.abs(depth - state) < jump)
    return np.where(steady, state + alpha * (depth - state), depth).astype(np.float32)


def deproject(depth, K, stride=1):
    """Valid pixels -> (N, 3) points in the camera's optical frame. `stride` skips pixels."""
    d = depth[::stride, ::stride]
    v, u = np.nonzero(d > 0)
    z = d[v, u]
    u, v = u * stride, v * stride
    x = (u - K[0, 2]) / K[0, 0] * z
    y = (v - K[1, 2]) / K[1, 1] * z
    return np.column_stack([x, y, z]).astype(np.float32)
