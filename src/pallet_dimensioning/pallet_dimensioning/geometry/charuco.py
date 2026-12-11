"""ChArUco board detection and camera pose maths (no ROS).

Conventions
-----------
T_a_b is a 4x4 transform that maps points in frame b into frame a (p_a = T_a_b @ p_b).
"board" frame: OpenCV's board frame (origin at a board corner, z normal to the board).
"world" frame: the board frame, flipped if needed so that +z points towards the cameras
(up, when the board lies on the floor), then shifted by `world_offset`.

Works with OpenCV 4.6 (legacy aruco API) and >= 4.7 (CharucoDetector API).
"""

from dataclasses import dataclass

import cv2
import numpy as np

from pallet_dimensioning.geometry.transforms import R_from_quat, quat_from_R


@dataclass
class BoardSpec:
    squares_x: int = 7
    squares_y: int = 5
    square_length: float = 0.10     # metres, as printed
    marker_length: float = 0.075    # metres, as printed
    dictionary: str = 'DICT_5X5_100'

    @property
    def size(self):
        return self.squares_x * self.square_length, self.squares_y * self.square_length


def make_board(spec: BoardSpec):
    dictionary = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, spec.dictionary))
    if hasattr(cv2.aruco, 'CharucoBoard_create'):          # OpenCV <= 4.6
        board = cv2.aruco.CharucoBoard_create(
            spec.squares_x, spec.squares_y, spec.square_length, spec.marker_length, dictionary)
    else:                                                  # OpenCV >= 4.7
        board = cv2.aruco.CharucoBoard(
            (spec.squares_x, spec.squares_y), spec.square_length, spec.marker_length, dictionary)
    return board, dictionary


def board_corners(board):
    """3D positions (board frame) of all inner chessboard corners, indexed by ChArUco id."""
    pts = board.getChessboardCorners() if hasattr(board, 'getChessboardCorners') \
        else board.chessboardCorners
    return np.asarray(pts, dtype=np.float64).reshape(-1, 3)


def render_board(board, width_px, height_px, margin_px=0):
    if hasattr(board, 'generateImage'):
        return board.generateImage((width_px, height_px), marginSize=margin_px)
    return board.draw((width_px, height_px), marginSize=margin_px)


def detect_corners(gray, board, dictionary, K=None, D=None):
    """Return (charuco_ids, charuco_corners) or (None, None) if the board is not seen."""
    if hasattr(cv2.aruco, 'CharucoDetector'):
        detector = cv2.aruco.CharucoDetector(board)
        corners, ids, _, _ = detector.detectBoard(gray)
        if ids is None:
            return None, None
        return ids.reshape(-1), corners.reshape(-1, 2)

    params = cv2.aruco.DetectorParameters_create()
    params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
    m_corners, m_ids, _ = cv2.aruco.detectMarkers(gray, dictionary, parameters=params)
    if m_ids is None or len(m_ids) == 0:
        return None, None
    n, corners, ids = cv2.aruco.interpolateCornersCharuco(
        m_corners, m_ids, gray, board, cameraMatrix=K, distCoeffs=D)
    if ids is None or n == 0:
        return None, None
    return ids.reshape(-1), corners.reshape(-1, 2)


def solve_pose(ids, img_pts, obj_all, K, D):
    """Board pose in the camera frame. Returns (T_cam_board, rms_reprojection_px)."""
    obj = obj_all[ids]
    ok, rvec, tvec = cv2.solvePnP(obj, img_pts, K, D, flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        return None, float('inf')
    proj, _ = cv2.projectPoints(obj, rvec, tvec, K, D)
    rms = float(np.sqrt(np.mean(np.sum((proj.reshape(-1, 2) - img_pts) ** 2, axis=1))))
    T = np.eye(4)
    T[:3, :3] = cv2.Rodrigues(rvec)[0]
    T[:3, 3] = tvec.reshape(3)
    return T, rms


def world_from_board(T_cam_board, world_offset):
    """T_world_board: flip so +z faces the camera, then move the origin by world_offset
    (given in board coordinates, e.g. the board centre)."""
    T = np.eye(4)
    cam_in_board = np.linalg.inv(T_cam_board)[:3, 3]
    if cam_in_board[2] < 0:            # board z points away from the camera: rotate 180 deg about x
        T[:3, :3] = np.diag([1.0, -1.0, -1.0])
    T[:3, 3] = -(T[:3, :3] @ np.asarray(world_offset, dtype=float))
    return T


def average_poses(Ts, weights=None):
    """(Weighted) mean of rigid transforms: mean translation + normalised mean quaternion."""
    w = np.ones(len(Ts)) if weights is None else np.asarray(weights, dtype=float)
    w = w / w.sum()
    t = np.sum([wi * T[:3, 3] for wi, T in zip(w, Ts)], axis=0)
    qs = np.array([quat_from_R(T[:3, :3]) for T in Ts])
    qs[np.sum(qs * qs[0], axis=1) < 0] *= -1        # same hemisphere before averaging
    q = (w[:, None] * qs).sum(axis=0)
    q /= np.linalg.norm(q)
    out = np.eye(4)
    out[:3, :3] = R_from_quat(q)
    out[:3, 3] = t
    return out
