import { Grid, OrbitControls } from '@react-three/drei'
import { Canvas } from '@react-three/fiber'
import { ArrowLeft, Eye, EyeOff, Minus, Plus, RotateCcw, Save } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import * as THREE from 'three'
import { calibration, type Pose } from '../../api'
import type { CameraCalibration } from '../../types'
import { useCameraClouds } from '../../useLive'
import { Label } from '../ui'
import { GRADE_TEXT, gradeOffset, gradeSlope, type Grade } from './quality'

const STEPS = { fine: [1, 0.1], medium: [5, 0.5], coarse: [20, 2] } as const   // [mm, degrees]
type Step = keyof typeof STEPS

const AXES: { key: keyof Pose; label: string; linear: boolean }[] = [
  { key: 'x', label: 'X', linear: true }, { key: 'y', label: 'Y', linear: true }, { key: 'z', label: 'Z', linear: true },
  { key: 'roll', label: 'Roll', linear: false }, { key: 'pitch', label: 'Pitch', linear: false },
  { key: 'yaw', label: 'Yaw', linear: false },
]

const themeColor = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()

const poseOf = (c: CameraCalibration): Pose | null =>
  c.position && c.rpy_deg
    ? { x: c.position[0], y: c.position[1], z: c.position[2], roll: c.rpy_deg[0], pitch: c.rpy_deg[1], yaw: c.rpy_deg[2] }
    : null

const same = (a: Pose, b: Pose) => AXES.every(({ key }) => Math.abs(a[key] - b[key]) < 1e-6)

/**
 * Fine-tune camera poses by hand, like a printer's Z-offset: every camera's points in its own
 * colour, nudge x, y, z, roll, pitch, yaw until they line up. Changes apply at once; Save keeps them.
 */
export function AdjustView({ cameras, initial, onClose }: {
  cameras: CameraCalibration[]
  initial: string
  onClose: () => void
}) {
  const [selected, setSelected] = useState(initial)
  const [step, setStep] = useState<Step>('fine')
  const [hidden, setHidden] = useState<Record<string, boolean>>({})
  const [drafts, setDrafts] = useState<Record<string, Pose>>({})
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null)
  const clouds = useCameraClouds()
  const saved = useMemo(() => Object.fromEntries(cameras.map((c) => [c.camera, poseOf(c)])), [cameras])

  const index = cameras.findIndex((c) => c.camera === selected)
  const base = saved[selected]
  const pose = drafts[selected] ?? base
  const dirty = Object.entries(drafts).filter(([cam, p]) => saved[cam] && !same(p, saved[cam]!)).map(([cam]) => cam)

  // apply drafts live, a moment after the last nudge
  const timer = useRef<number>(undefined)
  const apply = (cam: string, p: Pose) => {
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => {
      calibration.pose(cam, p, false).catch((e: Error) => setNote({ ok: false, text: e.message }))
    }, 120)
  }

  // leaving with unsaved changes: put the saved poses back
  const draftsRef = useRef(drafts)
  draftsRef.current = drafts
  useEffect(() => () => {
    for (const [cam, p] of Object.entries(draftsRef.current)) {
      const s = saved[cam]
      if (s && !same(p, s)) calibration.pose(cam, s, false).catch(() => undefined)
    }
  }, [saved])

  if (!pose) {
    return <Shell onClose={onClose}><p className="text-muted">{selected} is not calibrated yet: calibrate it first.</p></Shell>
  }

  const change = (key: keyof Pose, value: number) => {
    const next = { ...pose, [key]: value }
    setDrafts((d) => ({ ...d, [selected]: next }))
    setNote(null)
    apply(selected, next)
  }
  const nudge = (key: keyof Pose, linear: boolean, sign: number) => {
    const [mm, deg] = STEPS[step]
    change(key, Number((pose[key] + sign * (linear ? mm / 1000 : deg)).toFixed(linear ? 4 : 3)))
  }
  const revert = () => {
    if (!base) return
    setDrafts((d) => { const { [selected]: _, ...rest } = d; return rest })
    calibration.pose(selected, base, false).catch(() => undefined)
    setNote(null)
  }
  const save = async () => {
    try {
      const r = await calibration.pose(selected, pose, true)
      setNote({ ok: r.success, text: r.success ? 'Saved. Level the floor again to update the offsets.' : r.message })
      if (r.success) onClose()
    } catch (e) {
      setNote({ ok: false, text: (e as Error).message })
    }
  }

  const offset = clouds[index]?.floorOffset
  const offsetMm = offset == null ? null : offset * 1000
  const slope = clouds[index]?.slope

  return (
    <Shell onClose={onClose} dirty={dirty.length > 0}>
      <section className="card relative min-h-0 overflow-hidden">
        <Canvas frameloop="demand" camera={{ position: [2.8, -2.8, 2.6], fov: 45, near: 0.05, far: 50 }}>
          <Grid rotation={[Math.PI / 2, 0, 0]} args={[6, 6]} cellSize={0.1} sectionSize={0.5}
                cellColor={themeColor('--grid-cell')} sectionColor={themeColor('--grid-section')}
                fadeDistance={12} infiniteGrid />
          {cameras.map((c, i) => !hidden[c.camera] && clouds[i] && (
            <CameraPoints key={c.camera} xyz={clouds[i].xyz} color={themeColor(`--cam-${i}`)}
                          faded={c.camera !== selected} />
          ))}
          {cameras.map((c, i) => {
            const p = drafts[c.camera] ?? saved[c.camera]
            return p && <CameraMarker key={c.camera} pose={p} color={themeColor(`--cam-${i}`)} />
          })}
          <OrbitControls target={[0, 0, 0.5]} enableDamping={false} makeDefault />
        </Canvas>
        <div className="absolute top-3 left-3 flex flex-col gap-1.5">
          {cameras.map((c, i) => (
            <button key={c.camera} onClick={() => setHidden((h) => ({ ...h, [c.camera]: !h[c.camera] }))}
                    className="pill flex cursor-pointer items-center gap-2 px-3 py-1 text-xs">
              <span className="size-2.5 rounded-full" style={{ background: `var(--cam-${i})` }} />
              {c.camera}
              {hidden[c.camera] ? <EyeOff size={13} className="text-muted" /> : <Eye size={13} className="text-muted" />}
            </button>
          ))}
        </div>
        <p className="pill absolute bottom-3 left-3 px-3 py-1 text-xs text-muted">
          Line the coloured clouds up: the floor flat, the load's edges on top of each other
        </p>
      </section>

      <aside className="card flex min-h-0 flex-col gap-5 overflow-y-auto px-5 py-5">
        <div className="pill flex p-[3px]">
          {cameras.map((c, i) => (
            <button key={c.camera} onClick={() => { setSelected(c.camera); setNote(null) }}
                    className={`flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-full py-1.5 text-sm ${
                      c.camera === selected ? 'bg-panel text-fg shadow-(--shadow)' : 'text-muted'}`}>
              <span className="size-2 rounded-full" style={{ background: `var(--cam-${i})` }} />
              {c.camera}{dirty.includes(c.camera) && ' •'}
            </button>
          ))}
        </div>

        <div className="flex flex-col gap-2">
          <span className="text-xs text-muted">This camera's floor against the saved floor, now</span>
          <div className="grid grid-cols-3 gap-2">
            <Reading label="Height" value={offsetMm} unit="mm" digits={1} grade={gradeOffset(offsetMm)} />
            <Reading label="Slope x" value={slope?.[0]} unit="°" digits={2} grade={gradeSlope(slope?.[0])} />
            <Reading label="Slope y" value={slope?.[1]} unit="°" digits={2} grade={gradeSlope(slope?.[1])} />
          </div>
          <span className="text-xs text-muted">
            Bring all three near 0: height with Z, the slopes with roll and pitch.
            {!offsetMm && offsetMm !== 0 && ' (Level the floor once to get a reference.)'}
          </span>
        </div>

        <div className="flex items-center justify-between">
          <Label>Step</Label>
          <div className="pill flex p-[3px] text-xs">
            {(Object.keys(STEPS) as Step[]).map((s) => (
              <button key={s} onClick={() => setStep(s)}
                      className={`cursor-pointer rounded-full px-3 py-1 ${s === step ? 'bg-accent text-on-accent' : 'text-muted'}`}>
                {STEPS[s][0]} mm · {STEPS[s][1]}°
              </button>
            ))}
          </div>
        </div>

        {[AXES.slice(0, 3), AXES.slice(3)].map((group, g) => (
          <div key={g} className="flex flex-col gap-2">
            <Label>{g === 0 ? 'Position (mm)' : 'Rotation (°)'}</Label>
            {group.map(({ key, label, linear }) => {
              const value = linear ? pose[key] * 1000 : pose[key]
              const delta = base ? (linear ? (pose[key] - base[key]) * 1000 : pose[key] - base[key]) : 0
              return (
                <div key={key} className="grid grid-cols-[52px_36px_1fr_36px_64px] items-center gap-2">
                  <span className="text-sm text-muted">{label}</span>
                  <StepButton onClick={() => nudge(key, linear, -1)}><Minus size={15} /></StepButton>
                  <NumberField value={value} digits={linear ? 1 : 2}
                               onCommit={(v) => change(key, linear ? v / 1000 : v)} />
                  <StepButton onClick={() => nudge(key, linear, 1)}><Plus size={15} /></StepButton>
                  <span className={`text-right text-xs tabular-nums ${Math.abs(delta) > 1e-6 ? 'text-accent' : 'text-muted'}`}>
                    {Math.abs(delta) > 1e-6 ? `${delta > 0 ? '+' : ''}${delta.toFixed(linear ? 1 : 2)}` : '±0'}
                  </span>
                </div>
              )
            })}
          </div>
        ))}

        <div className="mt-auto flex flex-col gap-2">
          {note && <p className={`text-xs ${note.ok ? 'text-ok' : 'text-error'}`}>{note.text}</p>}
          <div className="grid grid-cols-2 gap-2">
            <button onClick={revert} disabled={!dirty.includes(selected)}
                    className="pill flex cursor-pointer items-center justify-center gap-2 rounded-[calc(var(--radius)-4px)]! py-2.5 font-medium disabled:cursor-default disabled:opacity-40">
              <RotateCcw size={15} /> Revert
            </button>
            <button onClick={save} disabled={!dirty.includes(selected)}
                    className="flex cursor-pointer items-center justify-center gap-2 rounded-[calc(var(--radius)-4px)] bg-accent py-2.5 font-semibold text-on-accent transition hover:brightness-110 disabled:cursor-default disabled:opacity-40">
              <Save size={15} /> Save
            </button>
          </div>
        </div>
      </aside>
    </Shell>
  )
}

function Shell({ children, onClose, dirty }: { children: React.ReactNode; onClose: () => void; dirty?: boolean }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3.5">
      <div className="flex items-center gap-3">
        <button onClick={onClose} className="pill flex cursor-pointer items-center gap-2 px-3.5 py-1.5 text-sm text-muted hover:text-fg">
          <ArrowLeft size={15} /> Calibration
        </button>
        <h2 className="font-semibold">Adjust camera poses</h2>
        {dirty && <span className="text-xs text-warn">Unsaved changes are undone when you leave</span>}
      </div>
      <div className="grid min-h-0 flex-1 gap-3.5 lg:grid-cols-[1fr_400px]">{children}</div>
    </div>
  )
}

function Reading({ label, value, unit, digits, grade }: {
  label: string; value: number | null | undefined; unit: string; digits: number; grade: Grade
}) {
  return (
    <div className="rounded-lg border border-line px-3 py-2">
      <div className="text-xs text-muted">{label}</div>
      <div className={`text-lg font-semibold tabular-nums ${GRADE_TEXT[grade]}`}>
        {value == null ? '–' : `${value > 0 ? '+' : ''}${value.toFixed(digits)}`}
        <span className="ml-0.5 text-xs font-normal">{unit}</span>
      </div>
    </div>
  )
}

function StepButton({ onClick, children }: { onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick}
            className="pill grid size-9 cursor-pointer place-items-center rounded-lg! transition hover:brightness-125 active:scale-95">
      {children}
    </button>
  )
}

/** Type a value; applied on Enter or when leaving the field. */
function NumberField({ value, digits, onCommit }: { value: number; digits: number; onCommit: (v: number) => void }) {
  const [text, setText] = useState(value.toFixed(digits))
  useEffect(() => setText(value.toFixed(digits)), [value, digits])
  const commit = () => {
    const v = Number(text)
    if (Number.isFinite(v) && Math.abs(v - value) > 1e-9) onCommit(v)
    else setText(value.toFixed(digits))
  }
  return (
    <input value={text} onChange={(e) => setText(e.target.value)} onBlur={commit}
           onKeyDown={(e) => e.key === 'Enter' && (e.target as HTMLInputElement).blur()}
           inputMode="decimal"
           className="h-9 w-full rounded-lg border border-line bg-canvas px-3 text-right tabular-nums outline-none focus:border-accent" />
  )
}

function CameraPoints({ xyz, color, faded }: { xyz: Float32Array; color: string; faded: boolean }) {
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(xyz, 3))
    return g
  }, [xyz])
  return (
    <points geometry={geometry}>
      <pointsMaterial size={faded ? 0.012 : 0.018} color={color} transparent opacity={faded ? 0.35 : 1} depthWrite={!faded} />
    </points>
  )
}

/** The camera itself: a small body and an arrow along its view (link x axis). */
function CameraMarker({ pose, color }: { pose: Pose; color: string }) {
  const rad = THREE.MathUtils.degToRad
  const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(rad(pose.roll), rad(pose.pitch), rad(pose.yaw), 'ZYX'))
  return (
    <group position={[pose.x, pose.y, pose.z]} quaternion={q}>
      <mesh>
        <boxGeometry args={[0.08, 0.12, 0.06]} />
        <meshBasicMaterial color={color} />
      </mesh>
      <arrowHelper args={[new THREE.Vector3(1, 0, 0), new THREE.Vector3(0, 0, 0), 0.35, color, 0.08, 0.05]} />
    </group>
  )
}
