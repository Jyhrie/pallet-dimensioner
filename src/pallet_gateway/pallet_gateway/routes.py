"""HTTP and WebSocket routes. All station logic lives in the Gateway node; this only maps URLs to it."""

import asyncio
import os

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool


class AutoOptions(BaseModel):
    cameras: bool = True
    floor: bool = True


class BoardOptions(BaseModel):
    placed: bool


class Pose(BaseModel):
    x: float                 # m, <camera>_link in world
    y: float
    z: float
    roll: float              # degrees
    pitch: float
    yaw: float
    save: bool = False       # false: try it out; true: write it to the extrinsics file


def make_app(gw):
    app = FastAPI(title='Pallet dimensioner')
    cal = gw.calibration

    @app.on_event('startup')
    async def attach_loop():
        loop = asyncio.get_running_loop()
        gw.live.loop = gw.cloud.loop = gw.calibration.camera_clouds.loop = loop

    @app.post('/api/measure')
    async def measure(timeout: float = 0.0):
        """The next stable reading (waits up to `timeout` s; 0 = the dimensioner's default)."""
        result = await run_in_threadpool(gw.measure, timeout)
        if result is None:
            raise HTTPException(503, 'dimensioner not available')
        return result

    @app.post('/api/zero')
    async def zero():
        """With the station empty: save the floor plane."""
        return await run_in_threadpool(gw.zero)

    @app.get('/api/last')
    async def last():
        if gw.last_capture is None:
            raise HTTPException(404, 'nothing captured yet')
        return gw.last_capture

    @app.get('/api/history')
    async def history():
        return list(gw.history)

    @app.get('/api/health')
    async def health():
        return {'cameras': list(gw.health.values()), 'live': gw.latest}

    # ---------- calibration ----------
    @app.get('/api/calibration')
    async def calibration_state():
        """Saved camera poses and floor, live board detections, the auto run."""
        return cal.state()

    @app.post('/api/calibration/auto')
    async def calibration_auto(options: AutoOptions = AutoOptions()):
        """Start the auto run; progress arrives on /ws/live as `calibration` messages."""
        if not cal.start_auto(options.cameras, options.floor):
            raise HTTPException(409, 'a calibration run is already going')
        return cal.run

    @app.post('/api/calibration/auto/cancel')
    async def calibration_cancel():
        cal.stop_auto()
        return {'cancelled': True}

    @app.post('/api/calibration/cameras/{cam}')
    async def calibration_camera(cam: str):
        """Calibrate one camera now (the board must be in view)."""
        check_camera(cam)
        return await run_in_threadpool(cal.calibrate, cam)

    @app.post('/api/calibration/cameras/{cam}/pose')
    async def calibration_pose(cam: str, pose: Pose):
        """Fine-tune a camera by hand. Applied at once; saved only with save=true."""
        check_camera(cam)
        return await run_in_threadpool(cal.set_pose, cam, pose.x, pose.y, pose.z,
                                       pose.roll, pose.pitch, pose.yaw, pose.save)

    @app.post('/api/calibration/floor')
    async def calibration_floor():
        """Level the floor (station empty or only the board on it)."""
        return await run_in_threadpool(cal.level_floor)

    @app.post('/api/calibration/board')
    async def calibration_board(options: BoardOptions):
        """Sim only: put the board in the rendered scene, or the pallet back."""
        if not cal.sim:
            raise HTTPException(400, 'only on a simulated station')
        return {'placed': options.placed, 'ok': await run_in_threadpool(cal.place_board, options.placed)}

    @app.get('/api/calibration/cameras/{cam}/preview')
    async def calibration_preview(cam: str, request: Request):
        """MJPEG: the camera's IR image with the detected board drawn. Use it as an <img> src."""
        check_camera(cam)

        async def frames():
            seq = -1
            while not await request.is_disconnected():
                cal.want_preview(cam)
                pv = cal.previews[cam]
                if pv.jpeg is not None and pv.jpeg_seq != seq:
                    seq = pv.jpeg_seq
                    yield (b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + pv.jpeg + b'\r\n')
                await asyncio.sleep(0.05)

        return StreamingResponse(frames(), media_type='multipart/x-mixed-replace; boundary=frame')

    def check_camera(cam):
        if cam not in cal.previews:
            raise HTTPException(404, f'no camera {cam}')

    @app.websocket('/ws/live')
    async def ws_live(ws: WebSocket):
        await gw.live.serve(ws, initial=gw.live_snapshot())

    @app.websocket('/ws/cameras')
    async def ws_cameras(ws: WebSocket):
        """Every camera's points: uint32 index, float32 floor offset (m), slope x, slope y (deg), x, y, z..."""
        await cal.camera_clouds.serve(ws)

    @app.websocket('/ws/cloud')
    async def ws_cloud(ws: WebSocket):
        await gw.cloud.serve(ws)

    if os.path.isdir(gw.frontend_dir):
        app.mount('/', StaticFiles(directory=gw.frontend_dir, html=True), name='frontend')
    return app
