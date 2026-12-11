import { Check, Circle, Loader2, Minus, Sparkles, X } from 'lucide-react'
import { useState } from 'react'
import { calibration } from '../../api'
import type { CalibrationRun, RunStep } from '../../types'

const PLAN = (cameras: string[], sim: boolean, doCameras: boolean, doFloor: boolean): RunStep[] => [
  ...(sim ? [{ id: 'board', label: 'Place the board' }] : []),
  ...(doCameras ? cameras.map((c) => ({ id: c, label: `Calibrate ${c}` })) : []),
  ...(doFloor ? [{ id: 'floor', label: 'Level the floor' }] : []),
  ...(sim ? [{ id: 'restore', label: 'Put the pallet back' }] : []),
].map((s) => ({ ...s, state: 'pending' as const, message: '' }))

/** One button that runs everything, with a stepper like a 3D printer's calibration screen. */
export function AutoCalibration({ run, cameras, sim }: { run: CalibrationRun | null; cameras: string[]; sim: boolean }) {
  const [doCameras, setDoCameras] = useState(true)
  const [doFloor, setDoFloor] = useState(true)
  const [error, setError] = useState('')
  const running = run?.state === 'running'
  const steps = run?.steps ?? PLAN(cameras, sim, doCameras, doFloor)
  const finished = steps.filter((s) => s.state !== 'pending' && s.state !== 'running').length
  const current = steps.find((s) => s.state === 'running')

  const start = async () => {
    setError('')
    try {
      await calibration.startAuto(doCameras, doFloor)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <section className="card flex flex-col gap-5 px-6 py-5">
      <div className="flex items-start gap-4">
        <div className="grid size-11 shrink-0 place-items-center rounded-xl bg-accent/15 text-accent">
          <Sparkles size={22} />
        </div>
        <div className="flex-1">
          <h2 className="text-lg font-semibold">Auto calibration</h2>
          <p className="mt-0.5 text-sm text-muted">
            {sim
              ? 'Places the board in the simulated scene, calibrates each camera, then levels the floor.'
              : 'Clear the forks and lay the ChArUco board flat in the middle of the station, fully in view of all cameras.'}
          </p>
        </div>
        {running ? (
          <button onClick={() => calibration.cancelAuto()}
                  className="pill cursor-pointer px-5 py-2.5 font-medium hover:text-error">
            Cancel
          </button>
        ) : (
          <div className="flex items-center gap-4">
            <Toggle label="Cameras" on={doCameras} set={setDoCameras} />
            <Toggle label="Floor" on={doFloor} set={setDoFloor} />
            <button onClick={start} disabled={!doCameras && !doFloor}
                    className="cursor-pointer rounded-[calc(var(--radius)-4px)] bg-accent px-6 py-2.5 font-semibold
                               text-on-accent transition hover:brightness-110 disabled:opacity-40">
              {run ? 'Run again' : 'Start'}
            </button>
          </div>
        )}
      </div>

      <ol className="flex">
        {steps.map((step, i) => (
          <li key={step.id} className="relative flex flex-1 flex-col items-center gap-2 text-center">
            {i > 0 && (
              <span className={`absolute top-4 right-1/2 -z-0 h-0.5 w-full -translate-x-4 ${
                step.state === 'pending' ? 'bg-line' : 'bg-accent'}`} style={{ width: 'calc(100% - 2rem)' }} />
            )}
            <StepIcon state={step.state} />
            <span className={`text-sm ${step.state === 'pending' ? 'text-muted' : 'font-medium'}`}>{step.label}</span>
            <span className={`min-h-8 max-w-44 text-xs leading-4 ${
              step.state === 'failed' ? 'text-error' : 'text-muted'}`}>
              {step.message}
            </span>
          </li>
        ))}
      </ol>

      {(run || error) && (
        <div className="flex items-center gap-4">
          <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-line">
            <div className={`h-full rounded-full transition-all duration-500 ${
              run?.state === 'failed' ? 'bg-error' : run?.state === 'done' ? 'bg-ok' : 'bg-accent'}`}
                 style={{ width: `${(finished / steps.length) * 100}%` }} />
          </div>
          <span className="text-right text-sm whitespace-nowrap text-muted">
            {error || (running ? `${current?.label ?? 'Starting'}…`
              : run?.state === 'done' ? 'Finished' : run?.state === 'cancelled' ? 'Cancelled' : 'Stopped: see the failed step')}
          </span>
        </div>
      )}
    </section>
  )
}

function StepIcon({ state }: { state: RunStep['state'] }) {
  const base = 'relative z-10 grid size-8 place-items-center rounded-full border-2'
  switch (state) {
    case 'running':
      return <span className={`${base} border-accent bg-panel text-accent`}><Loader2 size={16} className="animate-spin" /></span>
    case 'done':
      return <span className={`${base} border-ok bg-ok text-canvas`}><Check size={16} strokeWidth={3} /></span>
    case 'failed':
      return <span className={`${base} border-error bg-error text-canvas`}><X size={16} strokeWidth={3} /></span>
    case 'skipped':
      return <span className={`${base} border-line bg-panel text-muted`}><Minus size={16} /></span>
    default:
      return <span className={`${base} border-line bg-canvas text-muted`}><Circle size={8} fill="currentColor" /></span>
  }
}

function Toggle({ label, on, set }: { label: string; on: boolean; set: (v: boolean) => void }) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm select-none">
      <button type="button" role="switch" aria-checked={on} onClick={() => set(!on)}
              className={`relative h-5 w-9 cursor-pointer rounded-full transition ${on ? 'bg-accent' : 'bg-idle'}`}>
        <span className={`absolute top-0.5 size-4 rounded-full bg-white shadow transition-all ${on ? 'left-4.5' : 'left-0.5'}`} />
      </button>
      {label}
    </label>
  )
}
