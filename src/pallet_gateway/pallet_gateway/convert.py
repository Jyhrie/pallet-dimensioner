"""ROS messages -> JSON-ready dicts and binary cloud frames. The frontend's types.ts mirrors these."""

import numpy as np
from diagnostic_msgs.msg import DiagnosticStatus

from pallet_dimensioning.ros_io import read_xyz
from pallet_interfaces.msg import Dimensions

STATUS = {Dimensions.OK: 'ok', Dimensions.NO_PALLET: 'no_pallet',
          Dimensions.NOT_STABLE: 'not_stable', Dimensions.CAMERA_MISSING: 'camera_missing'}
LEVEL = {DiagnosticStatus.OK: 'ok', DiagnosticStatus.WARN: 'warn',
         DiagnosticStatus.ERROR: 'error', DiagnosticStatus.STALE: 'stale'}


def dimensions(msg):
    p, q = msg.pose.position, msg.pose.orientation
    return {
        'stamp': msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9,
        'status': STATUS.get(msg.status, 'unknown'),
        'message': msg.message,
        'stable': msg.stable,
        'length': round(msg.length, 4),
        'width': round(msg.width, 4),
        'height': round(msg.height, 4),
        'position': [round(v, 4) for v in (p.x, p.y, p.z)],
        'orientation': [round(v, 6) for v in (q.x, q.y, q.z, q.w)],
        'points': msg.points,
    }


def camera_health(diag_array):
    """Only the per-camera entries (named camera/<cam>) of a DiagnosticArray."""
    out = {}
    for s in diag_array.status:
        if s.name.startswith('camera/'):
            values = {kv.key: kv.value for kv in s.values}
            out[s.hardware_id] = {'camera': s.hardware_id, 'level': LEVEL.get(s.level, 'stale'),
                                  'message': s.message, 'rate_hz': float(values.get('rate_hz', 0)),
                                  'age_s': values.get('age_s', 'never')}
    return out


def cloud_frame(msg, max_points):
    """float32 little-endian x, y, z, ... (world frame), at most max_points points."""
    xyz = read_xyz(msg)
    if len(xyz) > max_points:
        xyz = xyz[np.random.default_rng().choice(len(xyz), max_points, replace=False)]
    return xyz.astype('<f4').tobytes()
