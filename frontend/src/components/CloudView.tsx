import { Edges, Grid, OrbitControls } from '@react-three/drei'
import { Canvas } from '@react-three/fiber'
import { useMemo } from 'react'
import * as THREE from 'three'
import { useCloud } from '../useLive'
import type { Dimensions } from '../types'

// The station is z-up (ROS); three.js is told the same, so no axis swapping anywhere.
THREE.Object3D.DEFAULT_UP.set(0, 0, 1)

/** A colour from the active theme (themes.css). */
const themeColor = (name: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim()

function Points({ xyz }: { xyz: Float32Array }) {
  const geometry = useMemo(() => {
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(xyz, 3))
    const low = new THREE.Color(themeColor('--point-low'))
    const high = new THREE.Color(themeColor('--point-high'))
    const colors = new Float32Array(xyz.length)
    const c = new THREE.Color()
    for (let i = 0; i < xyz.length; i += 3) {
      c.lerpColors(low, high, Math.min(Math.max(xyz[i + 2] / 2, 0), 1)) // by height, 0..2 m
      colors.set([c.r, c.g, c.b], i)
    }
    g.setAttribute('color', new THREE.BufferAttribute(colors, 3))
    return g
  }, [xyz])
  return (
    <points geometry={geometry}>
      <pointsMaterial size={0.018} vertexColors />
    </points>
  )
}

function LoadBox({ live }: { live: Dimensions }) {
  const [x, y, z, w] = live.orientation
  const color = themeColor(live.stable ? '--ok' : '--warn')
  return (
    <mesh position={live.position} quaternion={new THREE.Quaternion(x, y, z, w)}
          scale={[live.length, live.width, live.height]}>
      <boxGeometry />
      <meshBasicMaterial color={color} transparent opacity={0.12} depthWrite={false} />
      <Edges color={color} />
    </mesh>
  )
}

export function CloudView({ live }: { live: Dimensions | null }) {
  const xyz = useCloud()
  return (
    <section className="card h-full min-h-72 overflow-hidden">
      <Canvas frameloop="demand" camera={{ position: [2.6, -2.6, 2.4], fov: 45, near: 0.05, far: 50 }}>
        <Grid rotation={[Math.PI / 2, 0, 0]} args={[6, 6]} cellSize={0.1} sectionSize={0.5}
              cellColor={themeColor('--grid-cell')} sectionColor={themeColor('--grid-section')}
              fadeDistance={12} infiniteGrid />
        {xyz && <Points xyz={xyz} />}
        {live?.status === 'ok' && <LoadBox live={live} />}
        <axesHelper args={[0.3]} />
        <OrbitControls target={[0, 0, 0.6]} enableDamping={false} makeDefault />
      </Canvas>
    </section>
  )
}
