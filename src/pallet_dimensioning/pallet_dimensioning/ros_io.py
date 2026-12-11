"""Conversions between ROS messages and numpy: point clouds, images, transforms."""

import cv2
import numpy as np
from geometry_msgs.msg import TransformStamped
from sensor_msgs.msg import Image, PointCloud2, PointField
from sensor_msgs_py import point_cloud2

from pallet_dimensioning.geometry.transforms import R_from_quat, make_T, quat_from_R

XYZ_FIELDS = [PointField(name=n, offset=4 * i, datatype=PointField.FLOAT32, count=1)
              for i, n in enumerate('xyz')]


def cloud_msg(xyz, frame, stamp):
    """(N, 3) float array -> PointCloud2 with x, y, z float32 fields."""
    xyz = np.ascontiguousarray(xyz, np.float32)
    msg = PointCloud2()
    msg.header.stamp, msg.header.frame_id = stamp, frame
    msg.height, msg.width = 1, len(xyz)
    msg.fields = XYZ_FIELDS
    msg.is_bigendian = False
    msg.point_step = 12
    msg.row_step = 12 * len(xyz)
    msg.is_dense = True
    msg.data = xyz.tobytes()
    return msg


def read_xyz(msg):
    """PointCloud2 -> (N, 3) float32, NaNs dropped. Fast path for packed xyz clouds."""
    if msg.point_step == 12 and [f.name for f in msg.fields[:3]] == ['x', 'y', 'z']:
        xyz = np.frombuffer(msg.data, np.float32).reshape(-1, 3)
    else:
        pts = point_cloud2.read_points(msg, field_names=('x', 'y', 'z'))
        xyz = np.stack([pts['x'], pts['y'], pts['z']], axis=-1).reshape(-1, 3).astype(np.float32)
    if not msg.is_dense:
        xyz = xyz[np.isfinite(xyz).all(axis=1)]
    return xyz


def depth_image(msg):
    """sensor_msgs/Image 16UC1 (mm) or 32FC1 (m) -> float32 metres, 0 = no data."""
    if msg.encoding in ('16UC1', 'mono16'):
        d = np.frombuffer(msg.data, np.uint16).reshape(msg.height, msg.step // 2)[:, :msg.width]
        return d.astype(np.float32) * 0.001
    if msg.encoding == '32FC1':
        d = np.frombuffer(msg.data, np.float32).reshape(msg.height, msg.step // 4)[:, :msg.width]
        return np.nan_to_num(d, nan=0.0, posinf=0.0, neginf=0.0)
    raise ValueError(f'unsupported depth encoding {msg.encoding}')


def to_tf(parent, child, T, stamp):
    t = TransformStamped()
    t.header.stamp, t.header.frame_id, t.child_frame_id = stamp, parent, child
    tr, rot = t.transform.translation, t.transform.rotation
    tr.x, tr.y, tr.z = (float(v) for v in T[:3, 3])
    rot.x, rot.y, rot.z, rot.w = (float(v) for v in quat_from_R(T[:3, :3]))
    return t


def tf_to_matrix(transform):
    """geometry_msgs/Transform -> 4x4."""
    q, t = transform.rotation, transform.translation
    return make_T(R_from_quat((q.x, q.y, q.z, q.w)), (t.x, t.y, t.z))


def to_gray(msg):
    """sensor_msgs/Image (mono8, mono16, rgb8, bgr8) -> uint8 grey image."""
    if msg.encoding in ('mono8', '8UC1'):
        return np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width]
    if msg.encoding in ('mono16', '16UC1'):
        img = np.frombuffer(msg.data, np.uint16).reshape(msg.height, msg.step // 2)[:, :msg.width]
        return cv2.convertScaleAbs(img, alpha=255.0 / max(1, int(img.max())))
    if msg.encoding in ('rgb8', 'bgr8'):
        img = np.frombuffer(msg.data, np.uint8).reshape(msg.height, msg.step)[:, :msg.width * 3]
        code = cv2.COLOR_RGB2GRAY if msg.encoding == 'rgb8' else cv2.COLOR_BGR2GRAY
        return cv2.cvtColor(img.reshape(msg.height, msg.width, 3), code)
    raise ValueError(f'unsupported image encoding {msg.encoding}')


def to_image_msg(bgr, header):
    msg = Image()
    msg.header = header
    msg.height, msg.width = bgr.shape[:2]
    msg.encoding = 'bgr8'
    msg.step = msg.width * 3
    msg.data = bgr.tobytes()
    return msg
