import numpy as np
import pytest

from pallet_dimensioning.geometry.floor import fit_plane, floor_frame
from pallet_dimensioning.geometry.measure import Settings, Smoother, measure
from pallet_dimensioning.geometry.transforms import apply
from pallet_sim.scene import Scene, random_obstacles

from conftest import render_world

PALLET = [1.2, 0.8, 0.144]


def measure_scene(scene, noise=0.0, frames=1, settings=Settings()):
    xyz = render_world(scene, noise, frames)
    T = floor_frame(*fit_plane(xyz[xyz[:, 2] < 0.3], threshold=0.04))
    return measure(apply(T, xyz), settings)


@pytest.mark.parametrize('load, offset, yaw', [
    ([1.1, 0.75, 1.2], (0.0, 0.0), 0.0),
    ([1.0, 0.7, 1.6], (0.0, 0.0), 0.0),
    ([1.1, 0.75, 1.2], (0.15, 0.0), 0.0),      # overhangs the pallet front
    ([0.9, 0.6, 1.0], (0.0, 0.0), 20.0),       # turned on the pallet: measured along the forks
])
def test_measures_ground_truth(load, offset, yaw):
    scene = Scene('pallet', PALLET, load, offset, yaw)
    length, width, height = scene.ground_truth()
    box = measure_scene(scene)
    assert box is not None
    assert box.length == pytest.approx(length, abs=0.015)
    assert box.width == pytest.approx(width, abs=0.015)
    assert box.height == pytest.approx(height, abs=0.01)


def test_ignores_clutter_and_tilt_with_realistic_noise():
    obstacles = random_obstacles(12, 1, PALLET)
    scene = Scene('pallet', PALLET, [1.1, 0.75, 1.2], obstacles=obstacles, floor_tilt_deg=(1.2, -0.8))
    box = measure_scene(scene, noise=0.007, frames=15)        # ~ Femto at 2 m, after the filter
    assert box.length == pytest.approx(1.2, abs=0.015)
    assert box.width == pytest.approx(0.8, abs=0.015)
    assert box.height == pytest.approx(1.344, abs=0.01)


def test_min_area_orientation_follows_a_turned_load():
    scene = Scene('pallet', PALLET, [1.4, 1.05, 1.0], load_yaw_deg=10.0)    # covers the whole pallet
    box = measure_scene(scene, settings=Settings(orientation='min_area'))
    assert box.length == pytest.approx(1.4, abs=0.02)
    assert box.width == pytest.approx(1.05, abs=0.02)
    assert np.degrees(box.yaw) == pytest.approx(10.0, abs=2.0)


def test_empty_station_has_no_load():
    assert measure_scene(Scene('empty', PALLET, [1, 1, 1])) is None


def test_smoother_settles_again_after_a_change():
    s = Smoother(window=1.0, tol=0.01, stable_time=1.0)
    first = [s.add(i * 0.25, (1.2, 0.8, 1.3)) for i in range(6)]
    assert not first[0][1] and first[-1][1]
    after = [s.add(1.5 + i * 0.25, (1.5, 0.8, 1.3)) for i in range(12)]   # the load changed
    assert not all(stable for _, stable in after)
    median, stable = after[-1]
    assert stable and median[0] == pytest.approx(1.5)
