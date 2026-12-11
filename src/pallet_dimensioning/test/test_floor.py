import numpy as np

from pallet_dimensioning.geometry.floor import fit_plane, floor_frame, tilt_deg
from pallet_dimensioning.geometry.transforms import apply


def tilted_floor(roll_deg, height, n=5000, noise=0.01, seed=0):
    rng = np.random.default_rng(seed)
    xy = rng.uniform(-2, 2, (n, 2))
    z = height + np.tan(np.radians(roll_deg)) * xy[:, 1] + rng.normal(0, noise, n)
    return np.column_stack([xy, z])


def test_fit_plane_finds_tilt_and_height():
    pts = tilted_floor(1.5, 0.02)
    clutter = np.random.default_rng(1).uniform([-1, -1, 0.1], [1, 1, 1.0], (2000, 3))
    normal, d = fit_plane(np.vstack([pts, clutter]))
    assert abs(tilt_deg(normal) - 1.5) < 0.1
    assert abs(d + 0.02) < 0.005               # world origin is 2 cm below the floor


def test_floor_frame_puts_floor_at_zero_height():
    pts = tilted_floor(2.0, -0.05, noise=0.0)
    T = floor_frame(*fit_plane(pts))
    assert np.abs(apply(T, pts)[:, 2]).max() < 1e-3


def test_camera_floor_finds_offset_and_slope():
    from pallet_dimensioning.geometry.floor import camera_floor
    rng = np.random.default_rng(0)
    xy = rng.uniform(-1.5, 1.5, (20000, 2))
    slope_x = np.radians(1.0)
    z = 0.025 + np.tan(slope_x) * xy[:, 0] + rng.normal(0, 0.005, len(xy))   # 25 mm high, 1 deg along x
    load = np.column_stack([rng.uniform(-0.5, 0.5, (3000, 2)), rng.uniform(0.05, 1.2, 3000)])
    offset, sx, sy = camera_floor(np.vstack([np.column_stack([xy, z]), load]), [0.0, 0.0, 1.0], 0.0)
    assert abs(offset - 0.025) < 0.002
    assert abs(sx - 1.0) < 0.1 and abs(sy) < 0.1
