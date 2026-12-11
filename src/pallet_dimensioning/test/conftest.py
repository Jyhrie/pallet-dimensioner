"""Test helpers: render the simulated station and prepare it like cloud_prep does."""

import numpy as np

from pallet_dimensioning.geometry.cloud import voxel_downsample
from pallet_dimensioning.geometry.depth import deproject, temporal_filter
from pallet_dimensioning.geometry.transforms import apply
from pallet_sim.scene import Pinhole, look_at

# same poses as pallet_bringup/config/sim_cameras.yaml
CAMERAS = [
    Pinhole(512, 512, 120.0, look_at([0.0, 1.1, 1.45], [0.0, 0.0, 0.9]), 0.25, 2.88),
    Pinhole(512, 512, 120.0, look_at([0.0, -1.1, 1.45], [0.0, 0.0, 0.9]), 0.25, 2.88),
    Pinhole(640, 576, 75.0, look_at([0.8, 0.0, 2.84], [-0.26, 0.0, 0.57]), 0.5, 3.86),
]


def render_world(scene, noise=0.0, frames=1, alpha=0.2, leaf=0.02, seed=0):
    """Merged world-frame cloud of all cameras after `frames` noisy depth frames (m of noise)
    through the temporal filter, then a voxel grid, as in the live pipeline."""
    rng = np.random.default_rng(seed)
    clouds = []
    for cam in CAMERAS:
        depth, _ = scene.cast(cam)
        state = None
        for _ in range(frames):
            noisy = np.where(depth > 0, depth + rng.standard_normal(depth.shape) * noise, 0.0)
            state = temporal_filter(state, noisy.astype(np.float32), alpha, jump=0.1)
        clouds.append(apply(cam.T_world_opt, deproject(state, cam.K)))
    return voxel_downsample(np.vstack(clouds), leaf)
