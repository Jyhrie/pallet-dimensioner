import numpy as np

from pallet_dimensioning.geometry.cloud import crop_box, voxel_downsample


def test_voxel_averages_points_in_a_cube():
    pts = np.array([[0.001, 0.001, 0.001], [0.009, 0.009, 0.009], [0.5, 0.5, 0.5]])
    out = voxel_downsample(pts, 0.02)
    assert len(out) == 2
    assert np.allclose(sorted(out[:, 0]), [0.005, 0.5])


def test_voxel_min_points_drops_lonely_points():
    pts = np.array([[0.001, 0.0, 0.0], [0.002, 0.0, 0.0], [0.5, 0.5, 0.5]])
    assert len(voxel_downsample(pts, 0.02, min_points=2)) == 1


def test_crop_box():
    pts = np.array([[0, 0, 0], [2, 0, 0], [0, 0, -1]], np.float32)
    assert len(crop_box(pts, [-1, -1, -0.5], [1, 1, 1])) == 1


def test_rpy_round_trip():
    from pallet_dimensioning.geometry.transforms import R_from_rpy, rpy_from_R
    rpy = (0.1, 0.47, -1.3)
    R = R_from_rpy(*rpy)
    assert np.allclose(R @ R.T, np.eye(3))
    assert np.allclose(rpy_from_R(R), rpy)
