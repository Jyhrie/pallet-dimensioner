"""Web gateway between the station and the browser (or a WMS).

    REST  POST /api/measure   POST /api/zero   GET /api/last   GET /api/history   GET /api/health
          /api/calibration/...  (see routes.py)
    WS    /ws/live    JSON messages: {"type": "dimensions" | "captured" | "health" | "history" |
                      "calibration" | "detection", "data": ...}
          /ws/cloud   binary float32 x, y, z of the measured load points (world frame)
    /     the built frontend (frontend_dir)
"""

import json
import threading
import time
import urllib.request
from collections import deque

import rclpy
import uvicorn
from diagnostic_msgs.msg import DiagnosticArray
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2

from pallet_gateway import convert
from pallet_gateway.calibration import Calibration
from pallet_gateway.live import Channel
from pallet_gateway.routes import make_app
from pallet_interfaces.msg import Dimensions
from pallet_interfaces.srv import Measure


class Gateway(Node):

    def __init__(self):
        super().__init__('gateway')
        self.declare_parameters('', [
            ('port', 8080),
            ('frontend_dir', '/ws/frontend'),
            ('history', 50),
            ('cloud_rate', 2.0),           # Hz on /ws/cloud
            ('cloud_max_points', 30000),
            ('webhook_url', ''),           # POST every capture here; '' = off
            ('dimensioner', '/dimensioner'),
            ('cameras', ['cam_left', 'cam_right', 'cam_top']),
            ('extrinsics_file', '/ws/config/extrinsics.yaml'),
            ('floor_file', '/ws/config/floor.yaml'),
            ('sim', False),                # simulated station: the gateway may place the board
        ])
        self.frontend_dir = self.p('frontend_dir')
        self.live, self.cloud = Channel(), Channel(queue_size=2)
        self.latest = None
        self.last_capture = None
        self.history = deque(maxlen=self.p('history'))
        self.health = {}
        self.last_cloud = 0.0

        self.create_subscription(Dimensions, '/dimensions', self.on_dimensions, 10)
        self.create_subscription(Dimensions, '/dimensions/captured', self.on_captured, 10)
        self.create_subscription(PointCloud2, '/dimensions/cloud', self.on_cloud, qos_profile_sensor_data)
        self.create_subscription(DiagnosticArray, '/diagnostics', self.on_diagnostics, 10)
        calls = ReentrantCallbackGroup()
        self.measure_client = self.create_client(Measure, f'{self.p("dimensioner")}/measure', callback_group=calls)
        self.calibration = Calibration(self, self.push)

    def p(self, name):
        return self.get_parameter(name).value

    # ---------- ROS -> web ----------
    def push(self, kind, data):
        self.live.publish(json.dumps({'type': kind, 'data': data}))

    def on_dimensions(self, msg):
        self.latest = convert.dimensions(msg)
        self.push('dimensions', self.latest)

    def on_captured(self, msg):
        capture = convert.dimensions(msg)
        capture['captured_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        self.last_capture = capture
        self.history.appendleft(capture)
        self.push('captured', capture)
        if self.p('webhook_url'):
            threading.Thread(target=self.post_webhook, args=(capture,), daemon=True).start()

    def on_cloud(self, msg):
        if time.monotonic() - self.last_cloud < 1.0 / self.p('cloud_rate') or not self.cloud.clients:
            return
        self.last_cloud = time.monotonic()
        self.cloud.publish(convert.cloud_frame(msg, self.p('cloud_max_points')))

    def on_diagnostics(self, msg):
        cameras = convert.camera_health(msg)
        if cameras:
            self.health.update(cameras)
            self.push('health', list(self.health.values()))

    def live_snapshot(self):
        """What a newly connected browser gets first."""
        out = [json.dumps({'type': 'health', 'data': list(self.health.values())}),
               json.dumps({'type': 'history', 'data': list(self.history)})]
        if self.latest:
            out.append(json.dumps({'type': 'dimensions', 'data': self.latest}))
        if self.calibration.run:
            out.append(json.dumps({'type': 'calibration', 'data': self.calibration.run}))
        return out

    def post_webhook(self, capture):
        req = urllib.request.Request(self.p('webhook_url'), data=json.dumps(capture).encode(),
                                     headers={'Content-Type': 'application/json'}, method='POST')
        try:
            urllib.request.urlopen(req, timeout=5).close()
        except OSError as e:
            self.get_logger().warn(f'webhook failed: {e}')

    # ---------- web -> ROS (called from web worker threads) ----------
    def call(self, client, request, timeout):
        if not client.wait_for_service(timeout_sec=1.0):
            return None
        done = threading.Event()
        future = client.call_async(request)
        future.add_done_callback(lambda _: done.set())
        if not done.wait(timeout):
            return None
        return future.result()

    def measure(self, timeout):
        response = self.call(self.measure_client, Measure.Request(timeout=float(timeout)), timeout + 10.0)
        return None if response is None else convert.dimensions(response.result)

    def zero(self):
        return self.calibration.level_floor()


def main():
    rclpy.init()
    node = Gateway()
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    threading.Thread(target=executor.spin, daemon=True).start()
    node.get_logger().info(f'web UI and API on http://0.0.0.0:{node.p("port")}')
    try:
        uvicorn.run(make_app(node), host='0.0.0.0', port=node.p('port'), log_level='warning')
    finally:
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
