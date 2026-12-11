"""Ray-cast scene for the simulated station cameras (no ROS).

Sim world frame: origin on the floor at the centre of the pallet footprint, +x along the forks
(towards the fork tips), +y left, +z up. With floor_tilt_deg the whole scene (floor and everything
on it) is rotated about the origin, so the floor is no longer level in `world`. In the `calibration` scene the board lies flat on the
floor centred on the origin with its long edge along +x, so the calibration node's world frame
(board centre, default world_offset) matches the sim world exactly.
"""

import cv2
import numpy as np

from pallet_dimensioning.geometry import charuco

SCENES = ('pallet', 'calibration', 'empty')

# Albedo in IR (0..1)
FLOOR, WOOD, CARTON = 0.35, 0.5, 0.65
BOARD_WHITE, BOARD_BLACK = 0.95, 0.04

# link (x fwd, y left, z up) -> optical (z fwd, x right, y down)
T_LINK_OPT = np.array([[0, 0, 1, 0], [-1, 0, 0, 0], [0, -1, 0, 0], [0, 0, 0, 1]], float)


def look_at(position, target):
    """T_world_link for a camera at `position` looking at `target` (link: x forward, z up)."""
    x = np.asarray(target, float) - np.asarray(position, float)
    x /= np.linalg.norm(x)
    up = np.array([0.0, 0.0, 1.0]) if abs(x[2]) < 0.99 else np.array([1.0, 0.0, 0.0])
    y = np.cross(up, x)
    y /= np.linalg.norm(y)
    z = np.cross(x, y)
    T = np.eye(4)
    T[:3, :3] = np.column_stack([x, y, z])
    T[:3, 3] = position
    return T


def floor_rotation(roll_deg, pitch_deg):
    """R_world_floor: the floor tilted by roll (about world x) then pitch (about world y)."""
    r, p = np.radians(roll_deg), np.radians(pitch_deg)
    Rx = np.array([[1, 0, 0], [0, np.cos(r), -np.sin(r)], [0, np.sin(r), np.cos(r)]])
    Ry = np.array([[np.cos(p), 0, np.sin(p)], [0, 1, 0], [-np.sin(p), 0, np.cos(p)]])
    return Ry @ Rx


def bilinear(img, u, v):
    """Sample img at float pixel coords (u, v); coords must lie in [0, w-1) x [0, h-1)."""
    img = img.astype(np.float32)
    u0, v0 = np.floor(u).astype(int), np.floor(v).astype(int)
    fu, fv = u - u0, v - v0
    top = img[v0, u0] * (1 - fu) + img[v0, u0 + 1] * fu
    bot = img[v0 + 1, u0] * (1 - fu) + img[v0 + 1, u0 + 1] * fu
    return top * (1 - fv) + bot * fv


class Box:
    """Box standing on z0, centred at (cx, cy), rotated by yaw about z."""

    def __init__(self, center_xy, z0, size, yaw, albedo):
        self.c = np.array([center_xy[0], center_xy[1], z0 + size[2] / 2.0])
        self.h = np.asarray(size, float) / 2.0
        cy, sy = np.cos(yaw), np.sin(yaw)
        self.R = np.array([[cy, -sy, 0], [sy, cy, 0], [0, 0, 1]])   # box -> world
        self.albedo = albedo

    def corners(self):
        return np.array([self.c + self.R @ (self.h * [sx, sy, sz])
                         for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])

    def intersect(self, o, d):
        """Ray hits for origin o (3,) and directions d (N,3). Returns t (N,), normals (N,3)."""
        o_b = self.R.T @ (o - self.c)
        d_b = d @ self.R                     # (R.T @ d.T).T
        with np.errstate(divide='ignore', invalid='ignore'):
            inv = 1.0 / d_b
            t1 = (-self.h - o_b) * inv
            t2 = (self.h - o_b) * inv
        tmin = np.nan_to_num(np.minimum(t1, t2), nan=-np.inf)
        tmax = np.nan_to_num(np.maximum(t1, t2), nan=np.inf)
        t_near = tmin.max(axis=1)
        t_far = tmax.min(axis=1)
        hit = (t_near <= t_far) & (t_near > 1e-6)
        t = np.where(hit, t_near, np.inf)
        axis = tmin.argmax(axis=1)
        n_b = np.zeros_like(d_b)
        rows = np.arange(len(d_b))
        n_b[rows, axis] = -np.sign(d_b[rows, axis])
        return t, n_b @ self.R.T


def random_obstacles(count, seed, pallet_size, area=(2.0, 1.6), size_range=(0.08, 0.5),
                     height_range=(0.03, 0.6), keepout=0.15):
    """`count` random boxes on the floor within |x| < area[0], |y| < area[1], none touching the
    pallet footprint (plus `keepout` m). Same seed -> same clutter, so every camera agrees."""
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(int(count) * 50):
        if len(out) == int(count):
            break
        size = [*rng.uniform(*size_range, 2), rng.uniform(*height_range)]
        yaw = rng.uniform(0, np.pi)
        c = rng.uniform(-1, 1, 2) * area
        r = np.hypot(size[0], size[1]) / 2               # bounding circle, any yaw
        if abs(c[0]) < pallet_size[0] / 2 + keepout + r and abs(c[1]) < pallet_size[1] / 2 + keepout + r:
            continue                                     # would touch the pallet
        out.append(Box(c, 0.0, size, yaw, rng.uniform(0.15, 0.8)))
    return out


class Pinhole:
    """Ideal pinhole depth camera (square pixels, no distortion) placed in the sim world."""

    def __init__(self, width, height, hfov_deg, T_world_link, min_range, max_range):
        self.w, self.h = int(width), int(height)
        self.f = (self.w / 2.0) / np.tan(np.radians(hfov_deg) / 2.0)
        self.cx, self.cy = (self.w - 1) / 2.0, (self.h - 1) / 2.0
        self.T_world_link = T_world_link
        self.T_world_opt = T_world_link @ T_LINK_OPT
        self.min_range, self.max_range = float(min_range), float(max_range)

    @property
    def K(self):
        return np.array([[self.f, 0, self.cx], [0, self.f, self.cy], [0, 0, 1.0]])

    def rays(self, scale=1):
        """Origin, world directions and optical directions, all with optical z = 1 (so t == depth)."""
        u = (np.arange(self.w * scale) + 0.5) / scale - 0.5
        v = (np.arange(self.h * scale) + 0.5) / scale - 0.5
        uu, vv = np.meshgrid(u, v)
        d_opt = np.stack([(uu - self.cx) / self.f, (vv - self.cy) / self.f, np.ones_like(uu)], -1)
        d_opt = d_opt.reshape(-1, 3)
        R = self.T_world_opt[:3, :3]
        return self.T_world_opt[:3, 3].copy(), d_opt @ R.T, d_opt


class Scene:
    """Floor + (pallet and load | ChArUco board | nothing)."""

    def __init__(self, kind, pallet_size, load_size, load_offset=(0.0, 0.0), load_yaw_deg=0.0,
                 board_spec=None, board_margin=0.05, board_ppm=1000.0, obstacles=(),
                 floor_tilt_deg=(0.0, 0.0)):
        if kind not in SCENES:
            raise ValueError(f'scene must be one of {SCENES}, not {kind!r}')
        self.kind = kind
        self.R_floor = floor_rotation(*floor_tilt_deg)   # scene geometry lives in the floor frame
        self.boxes = []
        if kind == 'pallet':
            self.boxes = [Box((0.0, 0.0), 0.0, pallet_size, 0.0, WOOD),
                          Box(load_offset, pallet_size[2], load_size, np.radians(load_yaw_deg), CARTON)]
        # floor clutter: not with the board (it would hide it), never part of the ground truth
        self.obstacles = list(obstacles) if kind != 'calibration' else []
        self.spec = board_spec or charuco.BoardSpec()
        self.board_margin, self.board_ppm = board_margin, board_ppm
        self.board_tex = None
        if kind == 'calibration':
            board, _ = charuco.make_board(self.spec)
            w, h = self.spec.size
            self.board_tex = charuco.render_board(board, round(w * board_ppm), round(h * board_ppm))

    def ground_truth(self):
        """Axis-aligned L x W x H (m) of everything on the forks, or None if there is nothing."""
        if not self.boxes:
            return None
        pts = np.vstack([b.corners() for b in self.boxes])
        ext = pts.max(0) - pts.min(0)
        return float(ext[0]), float(ext[1]), float(pts[:, 2].max())

    def cast(self, cam, scale=1):
        """Depth (H,W) in m (0 = no return) and IR albedo * shading (H,W)."""
        o, d, _ = cam.rays(scale)
        o, d = self.R_floor.T @ o, d @ self.R_floor       # world -> floor frame (lengths unchanged)
        n_rays = len(d)
        t = np.full(n_rays, np.inf)
        normal = np.zeros((n_rays, 3))
        albedo = np.zeros(n_rays)

        # floor z = 0
        with np.errstate(divide='ignore', invalid='ignore'):
            tf = np.where(d[:, 2] < 0, -o[2] / d[:, 2], np.inf)
        floor = np.isfinite(tf)
        t[floor] = tf[floor]
        normal[floor] = (0, 0, 1)
        albedo[floor] = FLOOR

        if self.board_tex is not None:
            hit = o + d * np.where(floor, tf, 0)[:, None]
            w, h = self.spec.size
            m = self.board_margin
            on_paper = floor & (np.abs(hit[:, 0]) <= w / 2 + m) & (np.abs(hit[:, 1]) <= h / 2 + m)
            albedo[on_paper] = BOARD_WHITE
            # printed face up: board x along +world x, board y along -world y (board z points down,
            # OpenCV's board z goes into the paper); calibration flips it back to z up
            bu = (hit[:, 0] + w / 2) * self.board_ppm - 0.5
            bv = (h / 2 - hit[:, 1]) * self.board_ppm - 0.5
            th, tw = self.board_tex.shape
            on_board = on_paper & (bu >= 0) & (bv >= 0) & (bu < tw - 1) & (bv < th - 1)
            if on_board.any():
                tex = bilinear(self.board_tex, bu[on_board], bv[on_board]) / 255.0
                albedo[on_board] = BOARD_BLACK + (BOARD_WHITE - BOARD_BLACK) * tex

        for box in self.boxes + self.obstacles:
            tb, nb = box.intersect(o, d)
            closer = tb < t
            t[closer] = tb[closer]
            normal[closer] = nb[closer]
            albedo[closer] = box.albedo

        depth = np.where(np.isfinite(t), t, 0.0)
        depth[(depth < cam.min_range) | (depth > cam.max_range)] = 0.0
        dist = depth * np.linalg.norm(d, axis=1)
        cos = np.abs(np.sum(normal * d, axis=1)) / np.linalg.norm(d, axis=1)
        with np.errstate(divide='ignore', invalid='ignore'):
            ir = np.where(depth > 0, albedo * (0.3 + 0.7 * cos) / np.maximum(dist, 0.3), 0.0)
        H, W = cam.h * scale, cam.w * scale
        return depth.reshape(H, W), ir.reshape(H, W)

    def render(self, cam, ir_supersample=2):
        """Noise-free frame: depth (m, float32), ir (0..255-ish, float32, auto-exposed), and the
        per-pixel optical ray directions (H,W,3) to turn depth into points."""
        depth, _ = self.cast(cam, 1)
        s = int(ir_supersample)
        _, ir = self.cast(cam, s)
        if s > 1:
            ir = cv2.resize(ir, (cam.w, cam.h), interpolation=cv2.INTER_AREA)
        valid = ir[ir > 0]
        gain = 220.0 / np.percentile(valid, 99) if valid.size else 1.0   # auto exposure
        d_opt = cam.rays(1)[2].reshape(cam.h, cam.w, 3)
        return depth.astype(np.float32), (ir * gain).astype(np.float32), d_opt.astype(np.float32)
