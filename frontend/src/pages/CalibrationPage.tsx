import { useCallback, useEffect, useState } from 'react'
import { calibration } from '../api'
import { AdjustView } from '../components/calibration/AdjustView'
import { AutoCalibration } from '../components/calibration/AutoCalibration'
import { CameraCard } from '../components/calibration/CameraCard'
import { FloorCard } from '../components/calibration/FloorCard'
import { StationStatus } from '../components/calibration/StationStatus'
import { Label } from '../components/ui'
import type { BoardDetection, CalibrationRun, CalibrationState } from '../types'

/** Calibration, like a 3D printer's: one auto run at the top, every step by hand below. */
export function CalibrationPage({ run, detections }: {
  run: CalibrationRun | null
  detections: Record<string, BoardDetection>
}) {
  const [state, setState] = useState<CalibrationState | null>(null)
  const [error, setError] = useState('')
  const [adjusting, setAdjusting] = useState<string | null>(null)
  const refresh = useCallback(() => {
    calibration.state().then(setState, (e: Error) => setError(e.message))
  }, [])

  useEffect(refresh, [refresh])
  useEffect(() => { if (run) refresh() }, [run, refresh]) // a step finished: new saved values

  if (!state) return <p className="text-muted">{error || 'Loading…'}</p>
  const currentRun = run ?? state.run
  const busy = currentRun?.state === 'running'
  const cameras = state.cameras.map((c) => c.camera)
  if (adjusting) {
    return <AdjustView cameras={state.cameras} initial={adjusting}
                       onClose={() => { setAdjusting(null); refresh() }} />
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3.5">
      <div className="grid gap-3.5 lg:grid-cols-[1fr_320px]">
        <AutoCalibration run={currentRun} cameras={cameras} sim={state.sim} />
        <StationStatus state={state} />
      </div>

      <div className="flex items-center justify-between pt-1">
        <Label>Manual calibration</Label>
        {state.sim && <SimBoard placed={state.board_placed} disabled={busy} onDone={refresh} />}
      </div>
      <div className="grid min-h-[420px] flex-1 gap-3.5 md:grid-cols-2 xl:grid-cols-4">
        {state.cameras.map((cam) => (
          <CameraCard key={cam.camera} cam={cam} detection={detections[cam.camera]}
                      offsetMm={state.floor.camera_offset_mm[cam.camera]} busy={busy} onDone={refresh}
                      onAdjust={() => setAdjusting(cam.camera)} />
        ))}
        <FloorCard floor={state.floor} cameras={cameras} busy={busy} onDone={refresh} />
      </div>
    </div>
  )
}

/** Sim only: what a person does by hand at a real station. */
function SimBoard({ placed, disabled, onDone }: { placed: boolean | null; disabled: boolean; onDone: () => void }) {
  const [working, setWorking] = useState(false)
  const toggle = async () => {
    setWorking(true)
    await calibration.placeBoard(!placed).catch(() => undefined)
    setWorking(false)
    onDone()
  }
  return (
    <button onClick={toggle} disabled={disabled || working}
            className="pill cursor-pointer px-3.5 py-1 text-xs text-muted hover:text-fg disabled:opacity-40">
      Simulator: {working ? 'switching…' : placed ? 'remove the board' : 'place the board'}
    </button>
  )
}
