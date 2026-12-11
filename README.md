# Pallet dimensioner (ROS 2 Jazzy, Jetson Orin)

Three ToF cameras look at a pallet on the forks. The station fuses their clouds, measures the
load's length × width × height live, captures each pallet once the reading settles, and serves a
web UI plus a REST/WebSocket API.

```
camera ×3 ─► cloud_prep ×3 ─► dimensioner ─► gateway ─► browser / WMS
(Femto/sim)  filter, world,    fuse, floor,    REST + WebSocket
             crop, voxel       box, stable?    + the React UI
calibration ×3: world -> <cam>_link on TF (ChArUco)     health: /diagnostics per camera
```

## Layout

```
pallet_dimensioner/
├── compose.yaml  .env           # .env picks the launch file per machine (not committed)
├── docker/                      # Dockerfile, entrypoint, Fast DDS profile
├── host/jetson_setup.sh         # once per freshly flashed Orin
├── boards/                      # printable ChArUco boards
├── config/                      # per station, written at run time: extrinsics.yaml, floor.yaml
├── frontend/                    # React + TypeScript UI (built into the image)
└── src/
    ├── pallet_interfaces/       # Dimensions.msg, Measure.srv
    ├── pallet_bringup/          # launch files + all parameters (no code)
    ├── pallet_dimensioning/     # nodes/ (ROS wrappers), geometry/ (maths, no ROS), test/
    ├── pallet_sim/              # simulated cameras
    └── pallet_gateway/          # REST + WebSocket, serves the UI
```

Tuning lives in `src/pallet_bringup/config/` (rebuild after editing). Calibration and the saved
floor live in `config/` and survive rebuilds.

## Run

```
docker compose up -d --build      # first run, and after changes
docker compose logs -f
docker compose exec dimensioner bash
```

- **Web UI:** http://localhost:8080 (on the Orin: `http://<orin-ip>:8080`)
- **Foxglove:** `ws://localhost:8765`, display frame `world`

`.env` chooses what runs:
```
LAUNCH=sim.launch.py              # simulated station (PC)
LAUNCH_ARGS="calibration:=truth" # optional: the sim's true camera poses, no calibration
```
Without `.env` the old single-D455 test rig (`d455.launch.py`) starts. The Femto station launch
file is still to come.

## API

| | |
|---|---|
| `POST /api/measure?timeout=5` | the next stable reading (JSON) |
| `POST /api/zero` | station empty: save the floor plane to `config/floor.yaml` |
| `GET /api/last`, `/api/history` | captured pallets |
| `GET /api/health` | per-camera status and the live reading |
| `GET /api/calibration` | saved camera poses and floor, board detections, the auto run |
| `POST /api/calibration/auto` | run everything (`{"cameras": true, "floor": true}`); progress on `/ws/live` |
| `POST /api/calibration/cameras/<cam>`, `/api/calibration/floor` | one step by hand |
| `GET /api/calibration/cameras/<cam>/preview` | MJPEG: the IR view with the detected board |
| `WS /ws/live` | JSON `{type, data}`: `dimensions` (every cycle), `captured`, `health`, `history`, `calibration`, `detection` |
| `WS /ws/cloud` | binary float32 x, y, z of the measured load (world frame), ~2 Hz |

Lengths are in metres. Set `webhook_url` in `gateway.yaml` to POST every capture to another system.

Frontend development with hot reload (the stack must be running):
```
cd frontend && npm install && npm run dev      # http://localhost:5173, proxies /api and /ws to :8080
```

## How it measures

1. **cloud_prep**, per camera: temporal filter on the depth image, to points, into `world`, crop to
   the station, 2 cm voxel grid.
2. **dimensioner**, `rate` times a second: merge, fit the floor (or use the saved one), keep points
   above `min_height` in the measuring zone, take the largest connected blob (floor clutter is
   ignored), and box it along the forks (`orientation: forks`) or as the smallest rotated box (`min_area`).
3. Median over `smoothing.window`. **Stable** once it moves less than `smoothing.tol` for
   `smoothing.stable_time`, then published once on `/dimensions/captured`.

Accuracy in the sim: within 1 cm with no noise or Femto-like noise (7 mm). With the sim's current
25 mm stress noise the width reads about 3 cm wide.

## Simulator

`pallet_sim` ray-casts the station: floor, EUR pallet, load, random floor obstacles, ChArUco board.
Settings are in `src/pallet_bringup/config/sim_cameras.yaml`. Scene parameters change live, on
every camera:
```
for c in cam_left cam_right cam_top; do ros2 param set /$c/sim load.size "[1.0, 0.7, 1.6]"; done
```
Also `load.offset`, `load.yaw_deg`, `scene` (`pallet`, `calibration`, `empty`), `floor.tilt_deg`,
`obstacles.count`, `obstacles.seed` and `depth_noise`. The log prints the true L × W × H. After a
change the sim cameras pause for a few seconds to re-render, so the UI briefly shows a missing camera.

## Calibration

In the web UI (gear icon, top right). **Auto calibration** calibrates the cameras one after another
against the ChArUco board, then levels the floor and checks that every camera sees the floor at the
same height. **Manual** does one camera, or the floor, with a live IR view of the board. In the sim
the gateway places the board in the scene for you.

From the command line: `ros2 service call /cam_top/calibration/calibrate std_srvs/srv/Trigger`.
Poses go to `config/extrinsics.yaml` (sim: `extrinsics_sim.yaml`), the floor to `config/floor.yaml`.
Until a camera is calibrated its points are not used. The board in `calibration.yaml` must match
the printed one. `calibration:=live` (sim) tracks the board continuously instead.

## Tests

The tests render known pallets with the simulator and check the measured size:
```
docker build --target build -f docker/Dockerfile -t pallet_dimensioner:test .
docker run --rm pallet_dimensioner:test bash -c "source install/setup.bash && \
    colcon test --packages-select pallet_dimensioning --event-handlers console_direct+"
```

## On the Jetson Orin

Full walkthrough (commissioning, updates, backups, rollback): [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

```
git clone <this repo> ~/pallet_dimensioner && cd ~/pallet_dimensioner
bash host/jetson_setup.sh        # then log out and back in
docker compose up -d --build
```
Several stations on one network: set `ROS_DOMAIN_ID=<n>` in `.env`.

## Troubleshooting

- D455: `lsusb | grep 8086` on the host should list it. Use a USB 3 port (USB 2 limits depth to 5–10 fps).
  `No RealSense devices were found`: re-plug, then `docker compose restart`.
- UI shows a camera red: `docker compose logs -f` and look for that camera's `prep` or driver lines.
