"""Live dimensioning: fuse the prepared clouds of all cameras and measure the load, `rate` times a second.

    in   /<cam>/points_prep                (world frame, from cloud_prep)
    out  /dimensions                       every cycle: smoothed L x W x H + `stable` flag
         /dimensions/captured              once per pallet, when the reading settles
         /dimensions/box, /dimensions/cloud    for Foxglove and the web UI
    srv  ~/measure  (pallet_interfaces/Measure)   wait for the next stable reading
         ~/zero     (pallet_interfaces/ZeroFloor) with the station empty: save the floor plane
"""

import os
import threading
import time
from datetime import datetime, timezone

import numpy as np
import rclpy
import yaml
from geometry_msgs.msg import Pose
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2
from visualization_msgs.msg import Marker

from pallet_dimensioning.geometry.floor import camera_floor, fit_plane, floor_frame, tilt_deg
from pallet_dimensioning.geometry.measure import Settings, Smoother, measure
from pallet_dimensioning.geometry.transforms import apply, quat_from_R
from pallet_dimensioning.ros_io import cloud_msg, read_xyz
from pallet_interfaces.msg import Dimensions
from pallet_interfaces.srv import Measure, ZeroFloor


class Dimensioner(Node):

    def __init__(self):
        super().__init__('dimensioner')
        self.declare_parameters('', [
            ('cameras', ['cam_left', 'cam_right', 'cam_top']),
            ('world_frame', 'world'),
            ('rate', 4.0),                       # Hz
            ('max_age', 1.0),                    # s; older camera data counts as missing
            ('floor_file', '/ws/config/floor.yaml'),
            ('floor.below', 0.3),                # fit the floor on points lower than this (world z)
            ('floor.threshold', 0.04),           # RANSAC inlier distance (m), ~2x depth noise
            ('floor.refit_period', 10.0),        # s, when there is no saved floor
            ('orientation', 'forks'),            # forks: L along x | min_area: smallest rotated box
            ('zone.min', [-1.0, -0.8]),          # measuring zone on the floor (m)
            ('zone.max', [1.0, 0.8]),
            ('min_height', 0.08),
            ('cell', 0.02),
            ('min_cell_points', 1),
            ('min_area', 0.1),
            ('edge_percentile', 0.0),
            ('height_percentile', 98.0),
            ('smoothing.window', 1.5),           # s of readings in the median
            ('smoothing.tol', 0.01),             # m; stable when the median moves less than this...
            ('smoothing.stable_time', 1.0),      # ...for this long
            ('measure_timeout', 5.0),            # s, default for ~/measure
            ('log_period', 10.0),
        ])
        self.world = self.p('world_frame')
        self.cameras = list(self.p('cameras'))
        self.latest = {}                         # camera -> (xyz, receive time)
        self.floor = None                        # (normal, d, source, time)
        self.smoother = Smoother(self.p('smoothing.window'), self.p('smoothing.tol'),
                                 self.p('smoothing.stable_time'))
        self.last_captured = None
        self.result = None
        self.result_ready = threading.Condition()
        self.last_log = 0.0
        self.load_floor()

        self.pub = self.create_publisher(Dimensions, 'dimensions', 10)
        self.pub_captured = self.create_publisher(Dimensions, 'dimensions/captured', 10)
        self.pub_box = self.create_publisher(Marker, 'dimensions/box', 10)
        self.pub_cloud = self.create_publisher(PointCloud2, 'dimensions/cloud', qos_profile_sensor_data)

        work = MutuallyExclusiveCallbackGroup()
        for cam in self.cameras:
            self.create_subscription(PointCloud2, f'/{cam}/points_prep',
                                     lambda msg, cam=cam: self.on_cloud(cam, msg),
                                     qos_profile_sensor_data, callback_group=work)
        self.create_timer(1.0 / self.p('rate'), self.cycle, callback_group=work)
        services = ReentrantCallbackGroup()
        self.create_service(Measure, '~/measure', self.on_measure, callback_group=services)
        self.create_service(ZeroFloor, '~/zero', self.on_zero, callback_group=services)
        self.get_logger().info(f'measuring {", ".join(self.cameras)} at {self.p("rate"):.1f} Hz')

    def p(self, name):
        return self.get_parameter(name).value

    def settings(self):
        return Settings(self.p('orientation'), self.p('zone.min'), self.p('zone.max'), self.p('min_height'),
                        self.p('cell'), self.p('min_cell_points'), self.p('min_area'),
                        self.p('edge_percentile'), self.p('height_percentile'))

    def on_cloud(self, cam, msg):
        self.latest[cam] = (read_xyz(msg), time.monotonic())

    # ---------- floor ----------
    def load_floor(self):
        path = self.p('floor_file')
        if not os.path.exists(path):
            self.get_logger().info(f'no {path}: fitting the floor live (call ~/zero on an empty station to save it)')
            return
        with open(path) as f:
            data = yaml.safe_load(f)
        self.floor = (np.array(data['normal']), float(data['d']), 'saved', time.monotonic())
        self.get_logger().info(f'floor from {path}: tilt {tilt_deg(self.floor[0]):.2f} deg')

    def update_floor(self, xyz):
        if self.floor and (self.floor[2] == 'saved'
                           or time.monotonic() - self.floor[3] < self.p('floor.refit_period')):
            return
        low = xyz[xyz[:, 2] < self.p('floor.below')]
        normal, d = fit_plane(low, self.p('floor.threshold'))
        self.floor = (normal, d, 'live', time.monotonic())

    # ---------- the measuring loop ----------
    def merged(self):
        now = time.monotonic()
        missing = [c for c in self.cameras
                   if c not in self.latest or now - self.latest[c][1] > self.p('max_age')]
        if missing:
            return None, missing
        return np.vstack([self.latest[c][0] for c in self.cameras]), []

    def cycle(self):
        t0 = time.perf_counter()
        msg = Dimensions()
        msg.header.stamp, msg.header.frame_id = self.get_clock().now().to_msg(), self.world
        xyz, missing = self.merged()
        if missing:
            self.finish(msg, Dimensions.CAMERA_MISSING, f'no data from {", ".join(missing)}')
            return
        try:
            self.update_floor(xyz)
        except ValueError as e:
            self.finish(msg, Dimensions.NO_PALLET, f'floor not found: {e}')
            return

        T_floor_world = floor_frame(*self.floor[:2])
        box = measure(apply(T_floor_world, xyz), self.settings())
        if box is None:
            self.last_captured = None            # station empty: the next pallet is new
            self.finish(msg, Dimensions.NO_PALLET, 'nothing on the forks')
            return

        (msg.length, msg.width, msg.height), msg.stable = self.smoother.add(
            time.monotonic(), (box.length, box.width, box.height))
        msg.points = len(box.points)
        T_world_floor = np.linalg.inv(T_floor_world)
        msg.pose = self.box_pose(box, T_world_floor)
        self.finish(msg, Dimensions.OK, '')
        self.pub_box.publish(self.box_marker(msg))
        self.pub_cloud.publish(cloud_msg(apply(T_world_floor, box.points), self.world, msg.header.stamp))

        if msg.stable and not self.same_as_last_capture(msg):
            self.last_captured = (msg.length, msg.width, msg.height)
            self.pub_captured.publish(msg)
            self.get_logger().info(f'captured {msg.length * 1000:.0f} x {msg.width * 1000:.0f} x '
                                   f'{msg.height * 1000:.0f} mm')
        self.log_timing(t0, len(xyz))

    def finish(self, msg, status, text):
        msg.status, msg.message = status, text
        if status != Dimensions.OK:
            self.smoother.reset()
        self.pub.publish(msg)
        with self.result_ready:
            self.result = msg
            self.result_ready.notify_all()

    def same_as_last_capture(self, msg):
        if self.last_captured is None:
            return False
        diff = np.abs(np.subtract((msg.length, msg.width, msg.height), self.last_captured))
        return bool(np.all(diff <= 2 * self.p('smoothing.tol')))

    def box_pose(self, box, T_world_floor):
        c, s = np.cos(box.yaw), np.sin(box.yaw)
        R = T_world_floor[:3, :3] @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])
        pose = Pose()
        pose.position.x, pose.position.y, pose.position.z = (float(v) for v in apply(T_world_floor, box.center[None])[0])
        q = pose.orientation
        q.x, q.y, q.z, q.w = (float(v) for v in quat_from_R(R))
        return pose

    def box_marker(self, msg):
        m = Marker()
        m.header = msg.header
        m.ns, m.id, m.type, m.action = 'load', 0, Marker.CUBE, Marker.ADD
        m.pose = msg.pose
        m.scale.x, m.scale.y, m.scale.z = msg.length, msg.width, msg.height
        m.color.r, m.color.g, m.color.b, m.color.a = (0.1, 0.8, 0.3, 0.35) if msg.stable else (1.0, 0.6, 0.1, 0.35)
        return m

    def log_timing(self, t0, n_points):
        period = self.p('log_period')
        if period > 0 and time.monotonic() - self.last_log >= period:
            self.last_log = time.monotonic()
            self.get_logger().info(f'{n_points} points, {(time.perf_counter() - t0) * 1000:.0f} ms per cycle')

    # ---------- services ----------
    def on_measure(self, request, response):
        timeout = request.timeout or self.p('measure_timeout')
        deadline = time.monotonic() + timeout
        with self.result_ready:
            while not (self.result and self.result.stable) and time.monotonic() < deadline:
                self.result_ready.wait(deadline - time.monotonic())
            result = self.result or Dimensions()
        if not result.stable and result.status == Dimensions.OK:
            result.status, result.message = Dimensions.NOT_STABLE, f'not stable after {timeout:.1f} s'
        response.result = result
        return response

    def on_zero(self, request, response):
        xyz, missing = self.merged()
        if missing:
            response.success, response.message = False, f'no data from {", ".join(missing)}'
            return response
        try:
            normal, d = fit_plane(xyz[xyz[:, 2] < self.p('floor.below')], self.p('floor.threshold'))
        except ValueError as e:
            response.success, response.message = False, str(e)
            return response
        # each camera's own floor points against the shared plane: shows a camera that is off
        offsets = {}
        for cam in self.cameras:
            seen = camera_floor(self.latest[cam][0], normal, d)
            offsets[cam] = seen[0] if seen else float('nan')

        path = self.p('floor_file')
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.tmp', 'w') as f:
            yaml.safe_dump({'normal': [round(float(v), 8) for v in normal], 'd': round(d, 6),
                            'tilt_deg': round(tilt_deg(normal), 3),
                            'camera_offset_mm': {c: round(o * 1000, 1) for c, o in offsets.items()},
                            'saved_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}, f,
                           sort_keys=False)
        os.replace(path + '.tmp', path)
        self.floor = (normal, d, 'saved', time.monotonic())
        response.success = True
        response.tilt_deg, response.height = tilt_deg(normal), d
        response.cameras, response.camera_offset = list(offsets), list(offsets.values())
        spread = ', '.join(f'{c} {o * 1000:+.1f}' for c, o in offsets.items())
        response.message = (f'floor saved to {path}: tilt {tilt_deg(normal):.2f} deg, height at origin '
                            f'{d * 1000:.0f} mm; camera offsets (mm) {spread}')
        self.get_logger().info(response.message)
        return response


def main():
    rclpy.init()
    node = Dimensioner()
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
