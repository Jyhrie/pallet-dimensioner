# Deployment guide

How to put a pallet dimensioning station into service on a Jetson Orin, keep it running, and
update it. For what the system does and the API, see the [README](../README.md).

> **Current state:** the only real-camera launch file is `d455.launch.py` (one RealSense D455,
> test rig). The three-camera Femto Mega station launch file does not exist yet. Until it does, a
> "production" deployment means the D455 rig or the simulator. The steps below apply unchanged
> once the Femto launch file lands; only `LAUNCH=` in `.env` changes.

---

## 1. What gets deployed

Everything runs in **one Docker container** (`pallet_dimensioner:local`), built on the target
from this repo with `docker compose`:

| Part | Where it comes from | Survives a rebuild? |
|---|---|---|
| ROS 2 Jazzy nodes (drivers, cloud_prep, dimensioner, health, calibration, gateway) | `src/`, built in the image | replaced |
| Web UI (React) | `frontend/`, built in the image, served by the gateway | replaced |
| Tuning (`pipeline.yaml`, `gateway.yaml`, `calibration.yaml`, ...) | `src/pallet_bringup/config/`, **baked into the image** | replaced: rebuild after editing |
| Calibration (`extrinsics.yaml`) and saved floor (`floor.yaml`) | `./config/` on the host, mounted at `/ws/config` | **yes** |
| Which launch file runs | `.env` next to `compose.yaml` (not committed) | yes |

The container uses host networking, host IPC (DDS shared memory) and sees `/dev` (USB cameras).
It restarts on its own (`restart: unless-stopped`), including after a reboot.

**Ports on the Orin:**

| Port | What | Who needs it |
|---|---|---|
| 8080/tcp | Web UI, REST and WebSocket API | operators, WMS |
| 8765/tcp | Foxglove bridge (debugging) | engineers only; turn off with `foxglove:=false` |
| DDS (UDP 7400+) | ROS 2 discovery | only other ROS machines on the same `ROS_DOMAIN_ID` |

---

## 2. Hardware checklist

- Jetson Orin (AGX / NX / Nano) flashed with **JetPack 6** (L4T r36.x), with network access for
  the first build.
- Cameras on **USB 3** ports. For the D455: `lsusb | grep 8086` should list it; on USB 2 depth is
  limited to 5–10 fps.
- The printed **ChArUco board**, flat and rigid, from `boards/`:
  - `charuco_station_200mm.png`: station board, 5 × 4 squares of 200 mm (1.0 × 0.8 m)
  - `charuco_A4_35mm.png`: small test board, 7 × 5 squares of 35 mm

  Print at 100 % scale and **measure a square with a ruler**. The values in
  `src/pallet_bringup/config/calibration.yaml` (`squares_x/y`, `square_length`,
  `marker_length`, `dictionary`) must match the printed board. The file currently describes the
  A4 board; change it for the station board before building.
- Cameras rigidly mounted. Any knock to a camera means recalibrating it.

---

## 3. First-time setup of an Orin

Once per freshly flashed device, as your normal user (not root):

```bash
git clone <repo-url> ~/pallet_dimensioner
cd ~/pallet_dimensioner
bash host/jetson_setup.sh
```

`host/jetson_setup.sh` installs Docker, adds you to the `docker` group, disables USB autosuspend
for RealSense cameras (udev rule), raises the kernel network buffer limits for point clouds over
DDS, and sets the max performance power mode (`nvpmodel -m 0`).

**Log out and back in** (or reboot) so the `docker` group applies. Check with `docker ps`.

Optional but recommended:

- Give the Orin a **static IP or DHCP reservation**, so operators and the WMS have a fixed address.
- Set a hostname that identifies the station: `sudo hostnamectl set-hostname dock3-dimensioner`.
- Make sure the clock is synced (`timedatectl`): capture timestamps come from it.

---

## 4. Configure the station

### 4.1 `.env`: what to run

Create `.env` in the repo root (next to `compose.yaml`). It is not committed, so each machine
has its own.

```bash
# D455 test rig (also the default when .env is missing)
LAUNCH=d455.launch.py
# LAUNCH_ARGS="serial_no:=123456789 foxglove:=false"

# Several stations on one network: give each its own domain (0–101)
ROS_DOMAIN_ID=0
```

For the simulator on a PC:

```bash
LAUNCH=sim.launch.py
# LAUNCH_ARGS="calibration:=truth"   # the sim's true camera poses, skips calibration
```

### 4.2 Tuning (baked into the image)

Before the first build, check these in `src/pallet_bringup/config/`:

| File | Check |
|---|---|
| `calibration.yaml` | board matches the printed one (section 2) |
| `pipeline.yaml` | `crop` and `zone` cover your station; `min_height`, `smoothing` |
| `gateway.yaml` | `port`; `webhook_url` if captures should be POSTed to a WMS |

Any later change to these files needs `docker compose up -d --build`.

---

## 5. Build and start

```bash
cd ~/pallet_dimensioner
docker compose up -d --build
docker compose logs -f          # Ctrl-C stops following, not the stack
```

The first build on the Orin takes a while (ROS dependencies via rosdep, the React build); later
builds reuse the cached layers and are much faster unless a `package.xml` changed.

You should see `web UI and API on http://0.0.0.0:8080` in the logs.

---

## 6. Commission the station

Do these in order the first time, and again after moving a camera.

1. **Cameras up.** Open `http://<orin-ip>:8080`. Every camera should be green. If one is red,
   see [Troubleshooting](#10-troubleshooting).
2. **Calibrate the cameras.** Gear icon (top right) → **Auto calibration**, with the board in the
   station where every camera can see it. Or **Manual**, one camera at a time, with the live IR
   view. This writes `config/extrinsics.yaml`. Until a camera is calibrated, its points are not
   used.
3. **Zero the floor.** Remove the board, leave the station **empty**, then run the floor step in
   the calibration panel (or `curl -X POST http://<orin-ip>:8080/api/zero`). This writes
   `config/floor.yaml`. Auto calibration also does this and checks that all cameras agree on the
   floor height.
4. **Verify with a known load.** Put a box or pallet of known size on the forks and compare:
   ```bash
   curl -X POST "http://<orin-ip>:8080/api/measure?timeout=5"
   ```
   Repeat a few times at different positions and yaw angles. Lengths are in metres.
5. **Back up `config/`** (section 8): it is the only per-station state.

---

## 7. Integrate with other systems

- **Pull:** `POST /api/measure?timeout=5` returns the next stable reading;
  `GET /api/last` the most recent capture.
- **Push:** set `webhook_url` in `gateway.yaml` (and rebuild) to POST every capture as JSON.
  Failures are logged as `webhook failed: ...` and not retried.
- **Live:** `WS /ws/live` for dimensions, captures, health and calibration events.
- **Health monitoring:** poll `GET /api/health` for per-camera status.

> **Security:** the API and UI have **no authentication** and listen on all interfaces
> (`0.0.0.0:8080`). Anyone who can reach the port can recalibrate the station or overwrite the
> floor. Keep the Orin on a closed station/OT network, or firewall port 8080 to the WMS and
> operator machines (and 8765 to engineers, or disable Foxglove with `LAUNCH_ARGS="foxglove:=false"`).

---

## 8. Operate and maintain

| Task | Command |
|---|---|
| Status | `docker compose ps` |
| Logs | `docker compose logs -f --tail 200` |
| Restart (e.g. after re-plugging a camera) | `docker compose restart` |
| Stop / start | `docker compose down` / `docker compose up -d` |
| Shell with ROS sourced | `docker compose exec dimensioner bash` |
| Topics, rates | inside the shell: `ros2 topic list`, `ros2 topic hz /cam1/points` |

**Back up the station's state** (calibration + floor), and keep the `.env`:

```bash
tar czf ~/station-config-$(date +%F).tgz -C ~/pallet_dimensioner config .env
```

Restoring is unpacking that into the repo folder and `docker compose restart`.

**Disk:** old images from repeated rebuilds pile up. Clean them now and then:

```bash
docker image prune -f
docker builder prune -f --filter until=168h
```

---

## 9. Update to a new version

```bash
cd ~/pallet_dimensioner
tar czf ~/station-config-$(date +%F).tgz config .env      # backup first
docker tag pallet_dimensioner:local pallet_dimensioner:previous   # for rollback
git pull
docker compose up -d --build
docker compose logs -f
```

`config/` and `.env` are untouched by `git pull` and the rebuild, so calibration carries over.
After an update, re-check one known load (section 6, step 4).

**Rollback:**

```bash
docker tag pallet_dimensioner:previous pallet_dimensioner:local
docker compose up -d --no-build
git checkout <previous-commit>      # keep the source in step with the image
```

**Stations without internet:** build on a networked Orin with the same JetPack (or with
`docker buildx build --platform linux/arm64 --target deploy -f docker/Dockerfile .` on a PC), then
move the image:

```bash
docker save pallet_dimensioner:local | gzip > pallet_dimensioner.tgz   # on the build machine
gunzip -c pallet_dimensioner.tgz | docker load                          # on the station
docker compose up -d --no-build
```

The station still needs the repo checkout for `compose.yaml` and `config/`.

---

## 10. Troubleshooting

| Symptom | What to do |
|---|---|
| A camera is red in the UI | `docker compose logs -f`, look for that camera's driver or `prep` lines. |
| `No RealSense devices were found` | Re-plug the camera, `docker compose restart`. Check `lsusb \| grep 8086` on the host and that it is on USB 3. |
| Low or uneven frame rate | USB 2 port, or power mode not at max: `sudo nvpmodel -q`. |
| Dimensions off by a constant | Board in `calibration.yaml` doesn't match the print, or a camera moved: recalibrate. |
| Height wrong / load sinks into floor | Re-zero the floor with the station empty. |
| Two stations see each other's data | Give each its own `ROS_DOMAIN_ID` in `.env`. |
| UI unreachable from another machine | Firewall on the Orin or network; `curl localhost:8080/api/health` on the Orin itself. |
| Disk filling up | Image and build cache cleanup (section 8). Shared-memory leftovers in `/dev/shm` are cleaned on every container start. |

---

## 11. Before deploying: run the tests

On a PC, before rolling out a new version:

```bash
docker build --target build -f docker/Dockerfile -t pallet_dimensioner:test .
docker run --rm pallet_dimensioner:test bash -c "source install/setup.bash && \
    colcon test --packages-select pallet_dimensioning --event-handlers console_direct+"
```

Then run the simulator (`LAUNCH=sim.launch.py`), calibrate in the UI and check a few loads.
