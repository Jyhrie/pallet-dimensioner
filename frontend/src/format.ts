export const mm = (m: number) => Math.round(m * 1000).toLocaleString()

export const lwh = (d: { length: number; width: number; height: number }) =>
  `${mm(d.length)} × ${mm(d.width)} × ${mm(d.height)}`

export const clock = (date: Date) =>
  date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })

/** Rotation about the vertical axis, in degrees, from an (x, y, z, w) quaternion. */
export const yawDeg = ([x, y, z, w]: [number, number, number, number]) =>
  (Math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)) * 180) / Math.PI

/** "just now", "5 min ago", "3 h ago", "2 days ago" from an ISO time. */
export function ago(iso: string | null | undefined): string {
  if (!iso) return 'never'
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return `${Math.floor(s / 86400)} days ago`
}
