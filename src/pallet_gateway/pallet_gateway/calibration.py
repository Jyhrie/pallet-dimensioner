"""Station calibration for the web UI, like a 3D printer's: one auto run, or each step by hand.

    state()            saved camera poses (extrinsics file) and floor (floor file), live board detections,
                       and the auto run's progress
    calibrate(cam)     /<cam>/calibration/calibrate: board -> camera pose, saved
    level_floor()      /dimensioner/zero: floor plane + how well the cameras agree on it
    set_pose(cam, ..)  /<cam>/calibration/set_pose: fine-tune x, y, z, roll, pitch, yaw by hand
    camera_clouds      each camera's points (world) + its floor offset, for lining the cameras up
    start_auto()       cameras one after another (ToF cameras disturb each other), then the floor
    preview(cam)       the camera's IR image with the detected board drawn, as JPEG frames

In the sim (`sim: true`) the gateway also places the board in the rendered scene for a run.
"""

import math
import os
import threading
import time

import cv2
import numpy as np
import yaml
from rcl_interfaces.msg import Parameter, ParameterType, ParameterValue
from rcl_interfaces.srv import SetParameters
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image, PointCloud2
from std_srvs.srv import Trigger

from pallet_dimensioning.geometry.floor import camera_floor
from pallet_dimensioning.geometry.transforms import R_from_quat, rpy_from_R
from pallet_dimensioning.ros_io import read_xyz, to_gray
from pallet_gateway.live import Channel
from pallet_interfaces.msg import BoardDetection
from pallet_interfaces.srv import SetPose, ZeroFloor

PREVIEW_IDLE = 5.0          # s without a viewer before the preview subscriptions are dropped
PREVIEW_FPS = 5.0
CLOUD_RATE = 2.0            # Hz per camera on /ws/cameras
CLOUD_MAX_POINTS = 15000    # per camera


def read_yaml(path):
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return yaml.safe_load(f) or {}


class Preview:
    """One camera's IR preview; subscribed only while someone (a browser, the auto run) looks."""

    def __init__(self):
        self.subs = []
        self.jpeg = None
        self.jpeg_seq = 0
        self.last_encode = 0.0
        self.detection = None       # dict, see on_detection
        self.wanted_until = 0.0


class Calibration:

    def __init__(self, node, push):
        self.node, self.push = node, push
        self.cameras = list(node.p('cameras'))
        self.extrinsics_file = node.p('extrinsics_file')
        self.floor_file = node.p('floor_file')
        self.sim = node.p('sim')
        calls = ReentrantCallbackGroup()
        self.calibrate_clients = {c: node.create_client(Trigger, f'/{c}/calibration/calibrate', callback_group=calls)
                                  for c in self.cameras}
        self.zero_client = node.create_client(ZeroFloor, f'{node.p("dimensioner")}/zero', callback_group=calls)
        self.pose_clients = {c: node.create_client(SetPose, f'/{c}/calibration/set_pose', callback_group=calls)
                             for c in self.cameras}
        self.camera_clouds = Channel(queue_size=len(self.cameras) * 2)
        self.last_cloud = {c: 0.0 for c in self.cameras}
        self.floor_cache = (None, None)      # (mtime, (normal, d))
        for i, cam in enumerate(self.cameras):
            node.create_subscription(PointCloud2, f'/{cam}/points_prep',
                                     lambda m, i=i, cam=cam: self.on_camera_cloud(i, cam, m), qos_profile_sensor_data)
        self.scene_clients = {c: node.create_client(SetParameters, f'/{c}/sim/set_parameters', callback_group=calls)
                              for c in self.cameras} if self.sim else {}
        self.previews = {c: Preview() for c in self.cameras}
        self.lock = threading.Lock()
        self.run = None             # the auto run's progress, see start_auto
        self.cancel = threading.Event()
        self.board_placed = None    # sim only: is the board in the scene (None = unknown)
        node.create_timer(1.0, self.drop_idle_previews)

    # ---------- what the page shows ----------
    def state(self):
        saved = read_yaml(self.extrinsics_file)
        cameras = []
        for cam in self.cameras:
            entry = saved.get(cam) or {}
            rpy = None
            if entry.get('rotation_xyzw'):
                rpy = [round(math.degrees(a), 3) for a in rpy_from_R(R_from_quat(entry['rotation_xyzw']))]
            cameras.append({
                'camera': cam,
                'calibrated_at': entry.get('calibrated_at'),
                'adjusted_at': entry.get('adjusted_at'),
                'position': entry.get('translation'),
                'rpy_deg': rpy,
                'rms_px': entry.get('mean_rms_px'),
                'spread_mm': entry.get('spread_mm'),
                'frames': entry.get('frames'),
                'detection': self.previews[cam].detection,
            })
        floor = read_yaml(self.floor_file)
        return {
            'cameras': cameras,
            'floor': {
                'saved_at': floor.get('saved_at'),
                'tilt_deg': floor.get('tilt_deg', self.tilt(floor)),
                'height_mm': round(floor['d'] * 1000, 1) if 'd' in floor else None,
                'camera_offset_mm': floor.get('camera_offset_mm', {}),
            },
            'sim': self.sim,
            'board_placed': self.board_placed,
            'run': self.run,
        }

    @staticmethod
    def tilt(floor):
        n = floor.get('normal')
        return round(math.degrees(math.acos(max(-1.0, min(1.0, n[2])))), 3) if n else None

    # ---------- single steps (blocking; called from web worker threads or the auto run) ----------
    def call(self, client, request, timeout):
        if not client.wait_for_service(timeout_sec=5.0):     # nodes may still be starting
            return None
        done = threading.Event()
        future = client.call_async(request)
        future.add_done_callback(lambda _: done.set())
        return future.result() if done.wait(timeout) else None

    def calibrate(self, cam):
        response = self.call(self.calibrate_clients[cam], Trigger.Request(), 30.0)
        if response is None:
            return {'success': False, 'message': f'{cam}: calibration node not running'}
        return {'success': response.success, 'message': response.message}

    def level_floor(self):
        response = self.call(self.zero_client, ZeroFloor.Request(), 15.0)
        if response is None:
            return {'success': False, 'message': 'dimensioner not running'}
        return {'success': response.success, 'message': response.message,
                'tilt_deg': round(response.tilt_deg, 3), 'height_mm': round(response.height * 1000, 1),
                'camera_offset_mm': {c: round(o * 1000, 1)
                                     for c, o in zip(response.cameras, response.camera_offset)}}

    def set_pose(self, cam, x, y, z, roll, pitch, yaw, save):
        """Metres and degrees."""
        request = SetPose.Request(x=x, y=y, z=z, roll=math.radians(roll), pitch=math.radians(pitch),
                                  yaw=math.radians(yaw), save=save)
        response = self.call(self.pose_clients[cam], request, 5.0)
        if response is None:
            return {'success': False, 'message': f'{cam}: calibration node not running'}
        return {'success': response.success, 'message': response.message}

    # ---------- every camera's points, for lining them up ----------
    def saved_floor(self):
        try:
            mtime = os.path.getmtime(self.floor_file)
        except OSError:
            return None
        if self.floor_cache[0] != mtime:
            floor = read_yaml(self.floor_file)
            self.floor_cache = (mtime, (np.array(floor['normal']), float(floor['d'])) if 'normal' in floor else None)
        return self.floor_cache[1]

    def on_camera_cloud(self, index, cam, msg):
        """Binary frame: uint32 camera index; float32 floor offset (m), slope along x, slope along y
        (degrees), NaN = unknown (see geometry.floor.camera_floor); then float32 x, y, z, ..."""
        if not self.camera_clouds.clients or time.monotonic() - self.last_cloud[cam] < 1.0 / CLOUD_RATE:
            return
        self.last_cloud[cam] = time.monotonic()
        xyz = read_xyz(msg)
        floor = self.saved_floor()
        seen = camera_floor(xyz, *floor) if floor is not None and len(xyz) else None
        if len(xyz) > CLOUD_MAX_POINTS:
            xyz = xyz[np.random.default_rng().choice(len(xyz), CLOUD_MAX_POINTS, replace=False)]
        header = np.array([index], '<u4').tobytes() + np.array(seen or [np.nan] * 3, '<f4').tobytes()
        self.camera_clouds.publish(header + xyz.astype('<f4').tobytes())

    def place_board(self, placed):
        """Sim only: switch every simulated camera between the board and the pallet scene."""
        if not self.sim:
            return False
        value = ParameterValue(type=ParameterType.PARAMETER_STRING,
                               string_value='calibration' if placed else 'pallet')
        request = SetParameters.Request(parameters=[Parameter(name='scene', value=value)])
        ok = all(self.call(c, request, 5.0) is not None for c in self.scene_clients.values())
        if ok:
            self.board_placed = placed
        return ok

    # ---------- auto run ----------
    def start_auto(self, cameras=True, floor=True):
        with self.lock:
            if self.run and self.run['state'] == 'running':
                return False
            steps = []
            if self.sim:
                steps.append(self.step('board', 'Place the board'))
            if cameras:
                steps += [self.step(c, f'Calibrate {c}') for c in self.cameras]
            if floor:
                steps.append(self.step('floor', 'Level the floor'))
            if self.sim:
                steps.append(self.step('restore', 'Put the pallet back'))
            self.run = {'state': 'running', 'started_at': time.time(), 'finished_at': None, 'steps': steps}
            self.cancel.clear()
        threading.Thread(target=self.auto, daemon=True).start()
        self.publish_run()
        return True

    @staticmethod
    def step(id_, label):
        return {'id': id_, 'label': label, 'state': 'pending', 'message': ''}

    def stop_auto(self):
        self.cancel.set()

    def publish_run(self):
        self.push('calibration', self.run)

    def set_step(self, step, state, message=''):
        step['state'], step['message'] = state, message
        self.publish_run()

    def auto(self):
        failed = False
        for step in self.run['steps']:
            if step['id'] == 'restore':          # always runs, also after a failure or cancel
                self.set_step(step, 'running', 'Switching the sim back to the pallet scene')
                ok = self.place_board(False)
                self.set_step(step, 'done' if ok else 'failed', '' if ok else 'sim cameras did not answer')
                continue
            if failed or self.cancel.is_set():
                self.set_step(step, 'skipped')
                continue
            self.set_step(step, 'running')
            ok, message = self.run_step(step)
            self.set_step(step, 'done' if ok else 'failed', message)
            failed = not ok
        self.run['state'] = 'cancelled' if self.cancel.is_set() else 'failed' if failed else 'done'
        self.run['finished_at'] = time.time()
        self.publish_run()

    def run_step(self, step):
        if step['id'] == 'board':
            if not self.place_board(True):
                return False, 'sim cameras did not answer'
            return True, 'Board placed in the simulated scene'
        if step['id'] == 'floor':
            time.sleep(1.0)                      # clouds with the new camera poses
            result = self.level_floor()
            if not result['success']:
                return False, result['message']
            offsets = result['camera_offset_mm'].values()
            spread = max(offsets) - min(offsets) if offsets else 0.0
            return True, f'Tilt {result["tilt_deg"]:.2f}°, cameras agree within {spread:.1f} mm'
        cam = step['id']
        self.set_step(step, 'running', 'Looking for the board')
        if not self.wait_for_board(cam, timeout=20.0):
            return False, 'Board not found: is it flat, in the middle and fully in view?'
        self.set_step(step, 'running', 'Measuring the board')
        result = self.calibrate(cam)
        if not result['success']:
            return False, result['message']
        entry = read_yaml(self.extrinsics_file).get(cam, {})
        return True, f'{entry.get("mean_rms_px", 0):.2f} px, spread {entry.get("spread_mm", 0):.1f} mm'

    def wait_for_board(self, cam, timeout):
        deadline = time.time() + timeout
        while time.time() < deadline and not self.cancel.is_set():
            self.want_preview(cam)
            det = self.previews[cam].detection
            if det and det['good'] and time.time() - det['time'] < 1.0:
                return True
            time.sleep(0.2)
        return False

    # ---------- previews ----------
    def want_preview(self, cam):
        """Keep the camera's preview subscriptions for another PREVIEW_IDLE seconds."""
        pv = self.previews[cam]
        with self.lock:
            pv.wanted_until = time.time() + PREVIEW_IDLE
            if not pv.subs:
                base = f'/{cam}/calibration'
                pv.subs = [
                    self.node.create_subscription(Image, f'{base}/debug_image',
                                                  lambda m, cam=cam: self.on_image(cam, m), qos_profile_sensor_data),
                    self.node.create_subscription(BoardDetection, f'{base}/detection',
                                                  lambda m, cam=cam: self.on_detection(cam, m), 10),
                ]

    def drop_idle_previews(self):
        with self.lock:
            for pv in self.previews.values():
                if pv.subs and time.time() > pv.wanted_until:
                    for sub in pv.subs:
                        self.node.destroy_subscription(sub)
                    pv.subs, pv.detection = [], None

    def on_image(self, cam, msg):
        pv = self.previews[cam]
        if time.time() - pv.last_encode < 1.0 / PREVIEW_FPS:
            return
        pv.last_encode = time.time()
        img = msg_to_bgr(msg)
        ok, jpeg = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            pv.jpeg, pv.jpeg_seq = jpeg.tobytes(), pv.jpeg_seq + 1

    def on_detection(self, cam, msg):
        previous = self.previews[cam].detection
        det = {'camera': cam, 'corners': msg.corners, 'corners_total': msg.corners_total,
               'rms_px': round(msg.rms_px, 3), 'good': msg.good, 'time': time.time()}
        self.previews[cam].detection = det
        if previous is None or time.time() - previous.get('pushed', 0) > 0.5:
            det['pushed'] = time.time()
            self.push('detection', det)
        else:
            det['pushed'] = previous['pushed']


def msg_to_bgr(msg):
    """debug_image is bgr8 (drawn by the calibration node); anything else goes through gray."""
    if msg.encoding == 'bgr8':
        return np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * 3] \
            .reshape(msg.height, msg.width, 3)
    return to_gray(msg)
