"""Prepare one camera's points for the dimensioner. Run one per camera, in its namespace.

    in   /<cam>/depth/image_raw, /<cam>/depth/camera_info
    out  /<cam>/points_prep   world frame, cropped to the station, voxelised

Per frame: temporal filter on the depth image (beats ToF noise on a still load), points,
transform to world (TF from calibration or the sim), crop, voxel grid.
"""

import time

import numpy as np
import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rclpy.time import Time
from sensor_msgs.msg import CameraInfo, Image, PointCloud2
from tf2_ros import Buffer, TransformListener

from pallet_dimensioning.geometry.cloud import crop_box, voxel_downsample
from pallet_dimensioning.geometry.depth import deproject, temporal_filter
from pallet_dimensioning.geometry.transforms import apply
from pallet_dimensioning.ros_io import cloud_msg, depth_image, tf_to_matrix


class CloudPrep(Node):

    def __init__(self):
        super().__init__('prep')
        self.declare_parameters('', [
            ('world_frame', 'world'),
            ('stride', 1),                      # use every n-th pixel (2 = 4x fewer points)
            ('temporal.alpha', 0.2),            # weight of a new frame; 1 = no filter
            ('temporal.jump', 0.1),             # m; bigger changes restart the pixel (motion)
            ('crop.min', [-1.5, -1.2, -0.2]),   # station box in world (m)
            ('crop.max', [1.5, 1.2, 2.6]),
            ('leaf_size', 0.02),                # voxel edge (m); 0 = no voxel grid
            ('min_points', 1),                  # drop voxels with fewer points
            ('log_period', 10.0),               # s between timing lines; 0 = quiet
        ])
        self.K = None
        self.filtered = None
        self.tf_buffer = Buffer()
        self.tf_listener = TransformListener(self.tf_buffer, self)
        self.pub = self.create_publisher(PointCloud2, 'points_prep', qos_profile_sensor_data)
        self.create_subscription(CameraInfo, 'depth/camera_info', self.on_info, qos_profile_sensor_data)
        self.create_subscription(Image, 'depth/image_raw', self.on_depth, qos_profile_sensor_data)
        self.last_log = 0.0
        self.warned = False

    def p(self, name):
        return self.get_parameter(name).value

    def on_info(self, msg):
        self.K = np.array(msg.k, float).reshape(3, 3)

    def on_depth(self, msg):
        if self.K is None:
            return
        t0 = time.perf_counter()
        world = self.p('world_frame')
        try:
            tf = self.tf_buffer.lookup_transform(world, msg.header.frame_id, Time())
        except Exception as e:  # noqa: BLE001  no calibration yet
            if not self.warned:
                self.get_logger().warn(f'waiting for TF {world} -> {msg.header.frame_id}: {e}')
                self.warned = True
            return

        self.filtered = temporal_filter(self.filtered, depth_image(msg),
                                        self.p('temporal.alpha'), self.p('temporal.jump'))
        xyz = apply(tf_to_matrix(tf.transform), deproject(self.filtered, self.K, self.p('stride')))
        xyz = crop_box(xyz, self.p('crop.min'), self.p('crop.max'))
        out = voxel_downsample(xyz, float(self.p('leaf_size')), self.p('min_points'))
        self.pub.publish(cloud_msg(out, world, msg.header.stamp))

        period = float(self.p('log_period'))
        if period > 0 and time.monotonic() - self.last_log >= period:
            self.last_log = time.monotonic()
            self.get_logger().info(f'{len(out)} points, {(time.perf_counter() - t0) * 1000:.0f} ms')


def main():
    rclpy.init()
    node = CloudPrep()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
