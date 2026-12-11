import type { CameraHealth as Health } from '../types'

export function CameraHealth({ cameras }: { cameras: Health[] }) {
  return (
    <section className="panel">
      <h2>Cameras</h2>
      {cameras.length === 0 && <p className="message">No reports yet</p>}
      <ul className="cameras">
        {cameras.map((c) => (
          <li key={c.camera}>
            <span className={`dot ${c.level}`} />
            <span className="name">{c.camera}</span>
            <span className="detail">{c.message}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
