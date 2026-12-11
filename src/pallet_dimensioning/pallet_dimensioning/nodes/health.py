"""Per-camera health on /diagnostics: is each camera's prepared cloud arriving, and how fast?

    in   /<cam>/points_prep
    out  /diagnostics   one status per camera: OK, WARN (slow) or ERROR (no data)
"""

import time
from collections import deque

import rclpy
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2


class Health(Node):

    def __init__(self):
        super().__init__('health')
        self.declare_parameters('', [
            ('cameras', ['cam_left', 'cam_right', 'cam_top']),
            ('topic', 'points_prep'),
            ('expected_rate', 5.0),      # Hz
            ('warn_below', 0.6),         # WARN under this fraction of expected_rate
            ('stale_after', 1.0),        # s without data -> ERROR
            ('period', 1.0),             # s between reports
        ])
        self.arrivals = {}
        for cam in self.p('cameras'):
            self.arrivals[cam] = deque(maxlen=50)
            # raw=True: only the arrival time matters, so skip deserialising the cloud
            self.create_subscription(PointCloud2, f'/{cam}/{self.p("topic")}',
                                     lambda _, cam=cam: self.arrivals[cam].append(time.monotonic()),
                                     qos_profile_sensor_data, raw=True)
        self.pub = self.create_publisher(DiagnosticArray, '/diagnostics', 10)
        self.create_timer(self.p('period'), self.report)

    def p(self, name):
        return self.get_parameter(name).value

    def report(self):
        now = time.monotonic()
        msg = DiagnosticArray()
        msg.header.stamp = self.get_clock().now().to_msg()
        for cam, times in self.arrivals.items():
            recent = [t for t in times if now - t <= 3.0]
            rate = (len(recent) - 1) / (recent[-1] - recent[0]) if len(recent) > 1 and recent[-1] > recent[0] else 0.0
            age = now - times[-1] if times else float('inf')
            s = DiagnosticStatus(name=f'camera/{cam}', hardware_id=cam)
            if age > self.p('stale_after'):
                s.level, s.message = DiagnosticStatus.ERROR, 'no data'
            elif rate < self.p('warn_below') * self.p('expected_rate'):
                s.level, s.message = DiagnosticStatus.WARN, f'slow: {rate:.1f} Hz'
            else:
                s.level, s.message = DiagnosticStatus.OK, f'{rate:.1f} Hz'
            s.values = [KeyValue(key='rate_hz', value=f'{rate:.2f}'),
                        KeyValue(key='age_s', value=f'{age:.2f}' if times else 'never')]
            msg.status.append(s)
        self.pub.publish(msg)


def main():
    rclpy.init()
    node = Health()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
