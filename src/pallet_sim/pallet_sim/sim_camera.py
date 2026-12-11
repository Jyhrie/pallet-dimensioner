"""One simulated ToF camera of the pallet dimensioning station (no Gazebo needed).

Run one node per camera, each in the camera's namespace (sim.launch.py does this):

    ros2 run pallet_sim sim_camera --ros-args -r __ns:=/cam_left -r __node:=sim \\
        --params-file <pallet_bringup share>/config/sim_cameras.yaml

It ray-casts the scene (floor, pallet, load, ChArUco board) and publishes the same topics as a
real camera driver:

    /<cam>/points              sensor_msgs/PointCloud2   (frame <cam>_depth_optical_frame)
    /<cam>/depth/image_raw     sensor_msgs/Image 16UC1, mm
    /<cam>/depth/camera_info
    /<cam>/ir/image_raw        sensor_msgs/Image mono8   (frame <cam>_ir_optical_frame)
    /<cam>/ir/camera_info
    TF  <cam>_link -> <cam>_depth_optical_frame / <cam>_ir_optical_frame   (static)
        world -> <cam>_link                    (static, only with publish_ground_truth_tf)

The camera name is the `camera` parameter, or the node's namespace if that is empty.
Every camera node holds its own copy of the scene parameters; change them on each node
(see the README) to keep the cameras in agreement:

    ros2 param set /cam_left/sim scene pallet        # pallet | calibration | empty
    ros2 param set /cam_left/sim load.size "[1.0, 0.7, 1.5]"
    ros2 param set /cam_left/sim obstacles.seed 7     # new random floor clutter
"""

import numpy as np
import rclpy
from rcl_interfaces.msg import SetParametersResult
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo, Image, PointCloud2
from tf2_ros import StaticTransformBroadcaster

from pallet_dimensioning.geometry import charuco
from pallet_dimensioning.ros_io import cloud_msg, to_tf
from pallet_sim.scene import SCENES, T_LINK_OPT, Pinhole, Scene, look_at, random_obstacles

# set at start-up only: changing them needs a node restart
FIXED = ('camera', 'rate', 'publish_ground_truth_tf', 'world_frame', 'board.',
         'resolution', 'hfov_deg', 'position', 'look_at', 'range')


class SimCamera(Node):

    def __init__(self):
        super().__init__('sim')
        self.declare_parameters('', [
            ('camera', ''),                       # '' = use the namespace (/cam_left -> cam_left)
            ('rate', 5.0),                        # Hz
            ('scene', 'pallet'),                  # pallet | calibration | empty
            ('publish_ground_truth_tf', False),   # world -> <cam>_link from the sim (skip calibration)
            ('world_frame', 'world'),
            ('depth_noise', [0.001, 0.0015]),     # sigma = a + b * z^2 (m)
            ('ir_noise', 2.0),                    # grey levels
            ('ir_supersample', 2),
            # scene
            ('pallet.size', [1.2, 0.8, 0.144]),
            ('load.size', [1.1, 0.75, 1.2]),
            ('load.offset', [0.0, 0.0]),          # load centre relative to pallet centre (m)
            ('load.yaw_deg', 0.0),
            ('floor.tilt_deg', [0.0, 0.0]),       # [roll, pitch]: floor (and all on it) not level
            ('obstacles.count', 0),               # random boxes on the floor around the pallet
            ('obstacles.seed', 1),                # same seed on every camera = same clutter
            ('obstacles.area', [2.0, 1.6]),       # scattered within |x| < 2.0, |y| < 1.6 m
            ('board.squares_x', 5),
            ('board.squares_y', 4),
            ('board.square_length', 0.20),
            ('board.marker_length', 0.15),
            ('board.dictionary', 'DICT_5X5_100'),
            # this camera
            ('resolution', [640, 576]),
            ('hfov_deg', 75.0),
            ('position', [0.0, 0.0, 2.0]),
            ('look_at', [0.0, 0.0, 0.0]),
            ('range', [0.25, 5.0]),
        ])
        p = self.p
        self.name = p('camera') or self.get_namespace().strip('/').split('/')[-1] or 'cam1'
        self.world = p('world_frame')
        self.depth_frame = f'{self.name}_depth_optical_frame'
        self.ir_frame = f'{self.name}_ir_optical_frame'
        res, rng = p('resolution'), p('range')
        self.cam = Pinhole(res[0], res[1], float(p('hfov_deg')),
                           look_at(p('position'), p('look_at')), rng[0], rng[1])
        self.board_spec = charuco.BoardSpec(p('board.squares_x'), p('board.squares_y'),
                                            p('board.square_length'), p('board.marker_length'),
                                            p('board.dictionary'))

        n = self.name
        self.pub_points = self.create_publisher(PointCloud2, f'/{n}/points', qos_profile_sensor_data)
        self.pub_depth = self.create_publisher(Image, f'/{n}/depth/image_raw', qos_profile_sensor_data)
        self.pub_depth_info = self.create_publisher(CameraInfo, f'/{n}/depth/camera_info',
                                                    qos_profile_sensor_data)
        self.pub_ir = self.create_publisher(Image, f'/{n}/ir/image_raw', qos_profile_sensor_data)
        self.pub_ir_info = self.create_publisher(CameraInfo, f'/{n}/ir/camera_info', qos_profile_sensor_data)

        self.rng = np.random.default_rng()
        self.tf_static = StaticTransformBroadcaster(self)
        self.publish_static_tf()
        self.render()
        self.dirty = False
        self.add_on_set_parameters_callback(self.on_params)
        self.create_timer(1.0 / float(p('rate')), self.tick)

        pos = self.cam.T_world_link[:3, 3]
        tilt = np.degrees(np.arcsin(-self.cam.T_world_link[2, 0]))
        self.get_logger().info(
            f'{n}: {self.cam.w}x{self.cam.h}, f={self.cam.f:.1f}px, at ({pos[0]:.2f}, {pos[1]:.2f}, '
            f'{pos[2]:.2f}) m, looking {tilt:.0f} deg below horizontal')

    def p(self, name):
        return self.get_parameter(name).value

    # ---------- scene ----------
    def render(self):
        obstacles = random_obstacles(self.p('obstacles.count'), self.p('obstacles.seed'),
                                     self.p('pallet.size'), self.p('obstacles.area'))
        scene = Scene(self.p('scene'), self.p('pallet.size'), self.p('load.size'),
                      self.p('load.offset'), self.p('load.yaw_deg'), self.board_spec,
                      obstacles=obstacles, floor_tilt_deg=self.p('floor.tilt_deg'))
        self.depth, self.ir, self.d_opt = scene.render(self.cam, self.p('ir_supersample'))
        gt = scene.ground_truth()
        msg = f'{self.name}: scene "{scene.kind}"'
        if gt:
            msg += f', ground truth L x W x H = {gt[0] * 1000:.0f} x {gt[1] * 1000:.0f} x {gt[2] * 1000:.0f} mm'
        roll, pitch = self.p('floor.tilt_deg')
        if roll or pitch:
            msg += f', floor tilted roll {roll:.2f} / pitch {pitch:.2f} deg'
        if scene.obstacles:
            msg += f', {len(scene.obstacles)} floor obstacles (seed {self.p("obstacles.seed")})'
        self.get_logger().info(msg)

    def on_params(self, params):
        for prm in params:
            if prm.name == 'scene' and prm.value not in SCENES:
                return SetParametersResult(successful=False, reason=f'scene must be one of {SCENES}')
            if prm.name.startswith(FIXED):
                return SetParametersResult(successful=False, reason='restart the node to change this')
        self.dirty = True             # re-render on the next tick, once the new values are set
        return SetParametersResult(successful=True)

    # ---------- publishing ----------
    def publish_static_tf(self):
        stamp = self.get_clock().now().to_msg()
        link = f'{self.name}_link'
        tfs = [to_tf(link, self.depth_frame, T_LINK_OPT, stamp),
               to_tf(link, self.ir_frame, T_LINK_OPT, stamp)]
        if self.p('publish_ground_truth_tf'):
            tfs.append(to_tf(self.world, link, self.cam.T_world_link, stamp))
        self.tf_static.sendTransform(tfs)

    def camera_info(self, frame, stamp):
        info = CameraInfo()
        info.header.stamp, info.header.frame_id = stamp, frame
        info.width, info.height = self.cam.w, self.cam.h
        info.distortion_model = 'plumb_bob'
        info.d = [0.0] * 5
        info.k = self.cam.K.reshape(-1).tolist()
        info.r = np.eye(3).reshape(-1).tolist()
        P = np.zeros((3, 4))
        P[:3, :3] = self.cam.K
        info.p = P.reshape(-1).tolist()
        return info

    def tick(self):
        if self.dirty:
            self.dirty = False
            self.render()
        a, b = self.p('depth_noise')
        ir_sigma = float(self.p('ir_noise'))
        stamp = self.get_clock().now().to_msg()

        z = self.depth
        valid = z > 0
        noisy = z + valid * self.rng.standard_normal(z.shape, dtype=np.float32) * (a + b * z * z)

        if self.pub_depth.get_subscription_count() or self.pub_depth_info.get_subscription_count():
            img = Image()
            img.header.stamp, img.header.frame_id = stamp, self.depth_frame
            img.height, img.width, img.encoding = self.cam.h, self.cam.w, '16UC1'
            img.step = self.cam.w * 2
            img.data = np.clip(noisy * 1000.0, 0, 65535).astype(np.uint16).tobytes()
            self.pub_depth.publish(img)
            self.pub_depth_info.publish(self.camera_info(self.depth_frame, stamp))

        if self.pub_points.get_subscription_count():
            xyz = (self.d_opt * noisy[..., None])[valid]
            self.pub_points.publish(cloud_msg(xyz, self.depth_frame, stamp))

        # always published: the calibration node and debug views listen to these
        ir = self.ir + self.rng.standard_normal(self.ir.shape, dtype=np.float32) * ir_sigma
        img = Image()
        img.header.stamp, img.header.frame_id = stamp, self.ir_frame
        img.height, img.width, img.encoding = self.cam.h, self.cam.w, 'mono8'
        img.step = self.cam.w
        img.data = np.clip(ir, 0, 255).astype(np.uint8).tobytes()
        self.pub_ir.publish(img)
        self.pub_ir_info.publish(self.camera_info(self.ir_frame, stamp))


def main():
    rclpy.init()
    node = SimCamera()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
