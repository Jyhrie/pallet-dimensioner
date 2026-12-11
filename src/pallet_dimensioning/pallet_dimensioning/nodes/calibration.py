"""Camera extrinsic calibration with a ChArUco board, one node per camera.

- On start: loads this camera's saved pose from `extrinsics_file` and publishes it on /tf_static
  as  world -> <camera>_link  (so the driver's own <camera>_link -> optical frames stay intact).
- `~/calibrate` (std_srvs/Trigger): turns the IR emitter off, detects the board in N IR frames,
  averages the pose, publishes the new TF and saves it.
- `~/debug_image`: the IR image with detected corners and board axes drawn (Foxglove, web UI).
- `~/detection` (pallet_interfaces/BoardDetection): corners found and pose error, per frame.
  Both are only computed while someone subscribes.
- `~/set_pose` (pallet_interfaces/SetPose): the pose by hand (x, y, z, roll, pitch, yaw), to
  fine-tune after ~/calibrate. Applied at once; written to the file only with save.
- `live: true`: track continuously instead. Every frame where the board is seen updates
  world -> <camera>_link on /tf (smoothed), and `~/camera_pose` gives the camera's position in
  world. When the board is lost, the last pose keeps being published. ~/calibrate still saves.

The world frame is defined by the board: origin at the board centre (by default), +z up out of
the board, x along the board's long edge.
"""

import os
import threading
import time
from collections import deque
from datetime import datetime, timezone

import cv2
import numpy as np
import rclpy
import yaml

from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Path
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
from rcl_interfaces.srv import SetParameters
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.duration import Duration
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image
from std_srvs.srv import Trigger
from tf2_msgs.msg import TFMessage
from tf2_ros import Buffer, TransformBroadcaster, TransformListener

from pallet_dimensioning.geometry import charuco
from pallet_dimensioning.geometry.transforms import R_from_quat, R_from_rpy, make_T, quat_from_R
from pallet_dimensioning.ros_io import tf_to_matrix, to_gray, to_image_msg, to_tf
from pallet_interfaces.msg import BoardDetection
from pallet_interfaces.srv import SetPose


class CameraCalibration(Node):

    def __init__(self):
        super().__init__('calibration')
        self.declare_parameters('', [
            ('camera', 'cam1'),
            ('world_frame', 'world'),
            ('extrinsics_file', '/ws/config/extrinsics.yaml'),
            ('frames', 20),               # good detections to average
            ('timeout', 10.0),            # seconds to collect them
            ('min_corners', 8),
            ('max_rms_px', 1.0),          # reject frames with worse reprojection error
            ('emitter_param', 'depth_module.emitter_enabled'),  # '' if the camera has none
            ('detect_scale', 1.0),        # upscale the image before detection (2-3 for small/far boards)
            ('live', False),              # track the board every frame instead of on ~/calibrate
            ('live_smoothing', 0.3),      # weight of each new frame (1.0 = no smoothing)
            ('board.squares_x', 7),
            ('board.squares_y', 5),
            ('board.square_length', 0.10),
            ('board.marker_length', 0.075),
            ('board.dictionary', 'DICT_5X5_100'),
            ('board.world_offset', [0.0]),   # [x, y, z] in board coords; [0.0] = board centre
        ])
        p = lambda n: self.get_parameter(n).value  # noqa: E731
        self.cam = p('camera')
        self.world = p('world_frame')
        self.base_frame = f'{self.cam}_link'
        self.file = p('extrinsics_file')
        self.n_frames, self.timeout = p('frames'), p('timeout')
        self.min_corners, self.max_rms = p('min_corners'), p('max_rms_px')
        self.emitter_param = p('emitter_param')
        self.live, self.alpha = p('live'), p('live_smoothing')
        self.detect_scale = float(p('detect_scale'))
        self.T_live = None           # smoothed world -> base, live mode
        self.T_base_cam = None       # driver's base -> image frame, looked up once
        self.last_seen = 0.0

        self.spec = charuco.BoardSpec(p('board.squares_x'), p('board.squares_y'),
                                      p('board.square_length'), p('board.marker_length'),
                                      p('board.dictionary'))
        self.board, self.dictionary = charuco.make_board(self.spec)
        self.obj_pts = charuco.board_corners(self.board)
        offset = list(p('board.world_offset'))
        w, h = self.spec.size
        self.world_offset = offset if len(offset) == 3 else [w / 2, h / 2, 0.0]

        self.K = self.D = None
        self.lock = threading.Lock()
        self.collecting = False
        self.samples = []
        self.image_frame = None

        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        # our own latched /tf_static: rclpy's StaticTransformBroadcaster keeps the FIRST transform per
        # child frame and ignores later ones, so a recalibration would only show after a restart
        self.tf_pub = self.create_publisher(
            TFMessage, '/tf_static', QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self.tf_live = TransformBroadcaster(self)
        self.pose_pub = self.create_publisher(PoseStamped, '~/camera_pose', 10)
        self.path_pub = self.create_publisher(Path, '~/camera_path', 1)
        self.path = deque(maxlen=300)    # ~30 s trail at 10 Hz

        sensors = MutuallyExclusiveCallbackGroup()
        self.create_subscription(CameraInfo, f'/{self.cam}/ir/camera_info', self.on_info,
                                 qos_profile_sensor_data, callback_group=sensors)
        self.create_subscription(Image, f'/{self.cam}/ir/image_raw', self.on_image,
                                 qos_profile_sensor_data, callback_group=sensors)
        self.debug_pub = self.create_publisher(Image, '~/debug_image', 1)
        self.detection_pub = self.create_publisher(BoardDetection, '~/detection', 1)

        services = ReentrantCallbackGroup()
        self.create_service(Trigger, '~/calibrate', self.on_calibrate, callback_group=services)
        self.create_service(SetPose, '~/set_pose', self.on_set_pose, callback_group=services)
        self.set_params = self.create_client(SetParameters, f'/{self.cam}/driver/set_parameters',
                                             callback_group=services)

        self.load_saved()
        if self.live and self.emitter_param:
            self.emitter_timer = self.create_timer(2.0, self.live_emitter_off, callback_group=services)
        self.get_logger().info(
            f'{self.cam}: board {self.spec.squares_x}x{self.spec.squares_y}, '
            f'square {self.spec.square_length * 1000:.0f} mm, {self.spec.dictionary}. '
            f'Call ~/calibrate to (re)calibrate.')

    # ---------- startup: publish the saved pose ----------
    def load_saved(self):
        if not os.path.exists(self.file):
            self.get_logger().warn(f'no saved calibration in {self.file}; {self.cam} has no world pose yet')
            return
        with open(self.file) as f:
            entry = (yaml.safe_load(f) or {}).get(self.cam)
        if not entry:
            self.get_logger().warn(f'{self.file} has no entry for {self.cam}')
            return
        T = make_T(R_from_quat(entry['rotation_xyzw']), entry['translation'])
        if self.live:
            self.T_live = T          # starting point until the board is seen
        else:
            self.publish_tf(T)
        self.get_logger().info(f'loaded {self.cam} pose from {self.file} (calibrated {entry["calibrated_at"]})')

    def publish_tf(self, T_world_base, stamp=None, static=True):
        t = to_tf(self.world, self.base_frame, T_world_base, stamp or self.get_clock().now().to_msg())
        if static:
            self.tf_pub.publish(TFMessage(transforms=[t]))    # replaces the latched one
        else:
            self.tf_live.sendTransform(t)

    # ---------- live tracking ----------
    def base_from_image(self, image_frame):
        """Driver's fixed <camera>_link -> image optical frame (cached)."""
        if self.T_base_cam is None:
            try:
                tf = self.tf_buffer.lookup_transform(self.base_frame, image_frame, Time())
                self.T_base_cam = tf_to_matrix(tf.transform)
            except Exception:  # noqa: BLE001  driver TF not received yet
                return None
        return self.T_base_cam

    def update_live(self, T_cam_board, header):
        T_base_cam = self.base_from_image(header.frame_id)
        if T_base_cam is None:
            return
        T_world_board = charuco.world_from_board(T_cam_board, self.world_offset)
        T_new = T_world_board @ np.linalg.inv(T_cam_board) @ np.linalg.inv(T_base_cam)
        if self.T_live is None or time.time() - self.last_seen > 2.0:
            self.T_live = T_new                      # first sight / reacquired: jump, don't drift in
        else:
            self.T_live = charuco.average_poses([self.T_live, T_new], weights=[1 - self.alpha, self.alpha])
        self.last_seen = time.time()

    def publish_live(self, header, moved=False):
        if self.T_live is None:
            return
        self.publish_tf(self.T_live, stamp=header.stamp, static=False)
        T_world_cam = self.T_live @ self.T_base_cam if self.T_base_cam is not None else self.T_live
        pose = PoseStamped()
        pose.header.stamp, pose.header.frame_id = header.stamp, self.world
        pose.pose.position.x, pose.pose.position.y, pose.pose.position.z = \
            (float(v) for v in T_world_cam[:3, 3])
        q = quat_from_R(T_world_cam[:3, :3])
        pose.pose.orientation.x, pose.pose.orientation.y, pose.pose.orientation.z, pose.pose.orientation.w = \
            (float(v) for v in q)
        self.pose_pub.publish(pose)
        if moved:                        # trail only grows from real detections
            self.path.append(pose)
        path = Path()
        path.header = pose.header
        path.poses = list(self.path)
        self.path_pub.publish(path)

    def live_emitter_off(self):
        # the projector's dots hide the markers in the IR image, so live tracking needs it off
        if self.set_emitter(0):
            self.emitter_timer.cancel()
            self.get_logger().info('live tracking: IR emitter off (depth gets noisier without it)')

    def save(self, T_world_base, info, keep=False):
        """keep: update the pose but keep the last calibration's details (a manual adjustment)."""
        data = {}
        if os.path.exists(self.file):
            with open(self.file) as f:
                data = yaml.safe_load(f) or {}
        previous = (data.get(self.cam) or {}) if keep else {}
        data[self.cam] = {
            **previous,
            'parent': self.world,
            'child': self.base_frame,
            'translation': [round(float(v), 6) for v in T_world_base[:3, 3]],
            'rotation_xyzw': [round(float(v), 8) for v in quat_from_R(T_world_base[:3, :3])],
            **info,
        }
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        tmp = self.file + '.tmp'
        with open(tmp, 'w') as f:
            yaml.safe_dump(data, f, sort_keys=False)
        os.replace(tmp, self.file)       # atomic: a power cut never leaves a half-written file

    # ---------- sensors ----------
    def on_info(self, msg):
        self.K = np.array(msg.k, dtype=np.float64).reshape(3, 3)
        self.D = np.array(msg.d, dtype=np.float64) if len(msg.d) else np.zeros(5)

    def on_image(self, msg):
        want_debug = self.debug_pub.get_subscription_count() > 0
        want_detection = self.detection_pub.get_subscription_count() > 0
        if self.K is None or not (self.collecting or want_debug or want_detection or self.live):
            return
        gray = to_gray(msg)
        s = self.detect_scale
        if s > 1.0:
            # small markers: find them in an enlarged copy, then map corners back to real pixels
            big = cv2.resize(gray, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
            ids, corners = charuco.detect_corners(big, self.board, self.dictionary)
            if corners is not None:
                corners = (corners + 0.5) / s - 0.5
        else:
            ids, corners = charuco.detect_corners(gray, self.board, self.dictionary, self.K, self.D)
        T, rms = (None, float('inf'))
        if ids is not None and len(ids) >= max(4, self.min_corners):
            T, rms = charuco.solve_pose(ids, corners, self.obj_pts, self.K, self.D)

        good = T is not None and rms <= self.max_rms
        if want_detection:
            self.detection_pub.publish(BoardDetection(
                header=msg.header, corners=0 if ids is None else len(ids),
                corners_total=len(self.obj_pts), rms_px=float(rms) if T is not None else 0.0, good=good))
        if self.collecting and good:
            with self.lock:
                self.samples.append((T, rms, len(ids)))
                self.image_frame = msg.header.frame_id
        if self.live:
            if good:
                self.update_live(T, msg.header)
            self.publish_live(msg.header, moved=good)   # keeps the last pose alive while the board is hidden

        if want_debug:
            img = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
            if ids is not None:
                cv2.aruco.drawDetectedCornersCharuco(img, corners.reshape(-1, 1, 2), ids.reshape(-1, 1))
            if T is not None:
                rvec = cv2.Rodrigues(T[:3, :3])[0]
                cv2.drawFrameAxes(img, self.K, self.D, rvec, T[:3, 3], self.spec.square_length * 2)
            n = 0 if ids is None else len(ids)
            ok = T is not None and rms <= self.max_rms
            cv2.putText(img, f'corners {n}  rms {rms:.2f}px' if T is not None else f'corners {n}',
                        (10, img.shape[0] - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0) if ok else (0, 0, 255), 2)
            self.debug_pub.publish(to_image_msg(img, msg.header))

    # ---------- calibration ----------
    def set_emitter(self, value):
        if not self.emitter_param or not self.set_params.wait_for_service(timeout_sec=1.0):
            return False
        req = SetParameters.Request(parameters=[Parameter(
            name=self.emitter_param,
            value=ParameterValue(type=ParameterType.PARAMETER_INTEGER, integer_value=int(value)))])
        done = threading.Event()
        self.set_params.call_async(req).add_done_callback(lambda _: done.set())
        return done.wait(3.0)

    def on_set_pose(self, request, response):
        T = make_T(R_from_rpy(request.roll, request.pitch, request.yaw), [request.x, request.y, request.z])
        if self.live:
            self.T_live = T
        else:
            self.publish_tf(T)
        response.success = True
        response.message = f'{self.cam}: pose applied'
        if request.save:
            self.save(T, {'adjusted_at': datetime.now(timezone.utc).isoformat(timespec='seconds')}, keep=True)
            response.message = f'{self.cam}: pose saved to {self.file}'
            self.get_logger().info(response.message)
        return response

    def on_calibrate(self, request, response):
        if self.K is None:
            response.success, response.message = False, f'no camera_info on /{self.cam}/ir/camera_info'
            return response

        # projector dots break marker detection (live mode already keeps it off)
        emitter_was_set = (not self.live) and self.set_emitter(0)
        time.sleep(0.7)
        with self.lock:
            self.samples = []
        self.collecting = True
        deadline = time.time() + self.timeout
        while time.time() < deadline and len(self.samples) < self.n_frames:
            time.sleep(0.05)
        self.collecting = False
        if emitter_was_set:
            self.set_emitter(1)

        with self.lock:
            samples = list(self.samples)
        if len(samples) < max(3, self.n_frames // 2):
            response.success = False
            response.message = (f'{self.cam}: board found in only {len(samples)} good frames '
                                f'(need {max(3, self.n_frames // 2)}). Is the whole board visible, '
                                f'flat, and printed in IR-visible ink?')
            self.get_logger().error(response.message)
            return response

        T_cam_board = charuco.average_poses([s[0] for s in samples])
        spread_mm = 1000 * float(np.max(np.linalg.norm(
            [s[0][:3, 3] - T_cam_board[:3, 3] for s in samples], axis=1)))
        T_world_board = charuco.world_from_board(T_cam_board, self.world_offset)
        T_world_cam = T_world_board @ np.linalg.inv(T_cam_board)

        try:
            tf = self.tf_buffer.lookup_transform(self.base_frame, self.image_frame, Time(),
                                                 timeout=Duration(seconds=2.0))
            T_base_cam = tf_to_matrix(tf.transform)
        except Exception as e:  # noqa: BLE001
            response.success = False
            response.message = f'no TF {self.base_frame} -> {self.image_frame} from the driver: {e}'
            return response
        T_world_base = T_world_cam @ np.linalg.inv(T_base_cam)

        pos = T_world_cam[:3, 3]
        tilt = float(np.degrees(np.arccos(np.clip(-T_world_cam[2, 2], -1, 1))))  # optical axis vs straight down
        rms = float(np.mean([s[1] for s in samples]))
        if self.live:
            self.T_live = T_world_base           # live mode publishes it on /tf from here on
        else:
            self.publish_tf(T_world_base)
        self.save(T_world_base, {
            'calibrated_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
            'frames': len(samples),
            'mean_rms_px': round(rms, 3),
            'spread_mm': round(spread_mm, 2),
            'board': {'squares': [self.spec.squares_x, self.spec.squares_y],
                      'square_length': self.spec.square_length,
                      'marker_length': self.spec.marker_length,
                      'dictionary': self.spec.dictionary},
        })
        response.success = True
        response.message = (f'{self.cam}: position x={pos[0]:.3f} y={pos[1]:.3f} z={pos[2]:.3f} m, '
                            f'tilt {tilt:.1f} deg from straight down, {len(samples)} frames, '
                            f'rms {rms:.2f} px, spread {spread_mm:.1f} mm. Saved to {self.file}')
        self.get_logger().info(response.message)
        return response


def main():
    rclpy.init()
    node = CameraCalibration()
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
