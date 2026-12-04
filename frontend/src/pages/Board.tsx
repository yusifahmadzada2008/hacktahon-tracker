import { useEffect, useRef, useState } from 'react'
import { getBoard, STAGES, type Board as BoardData, type Team } from '../api'
import GdgMark from '../GdgMark'
import './Board.css'

const POLL_MS = 10_000
const LIT_MS = 8_000
const STALE_MS = 30_000

type Tone = 'blue' | 'green' | 'red' | 'idle'

function teamStatus(t: Team): { label: string; tone: Tone } {
  if (!t.repoCreated) return { label: 'No repo', tone: 'red' }
  const done = STAGES.filter(([key]) => t.stages[key])
  const last = done.at(-1)
  if (!last) return { label: 'Not started', tone: 'idle' }
  return { label: last[1], tone: last[0] === 'demoReady' || last[0] === 'submitted' ? 'green' : 'blue' }
}

const pad = (n: number) => String(n).padStart(2, '0')

function clock(ms: number) {
  const total = Math.max(0, Math.ceil(ms / 1000))
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`
}

// Mono colons are as wide as digits; tighten them so the clock reads as one figure.
const Digits = ({ text }: { text: string }) =>
  text.split(':').flatMap((part, i) => (i ? [<span key={i} className="colon">:</span>, part] : [part]))

function ago(ms: number) {
  const min = Math.floor(ms / 60_000)
  if (min < 1) return 'now'
  if (min < 60) return `${min}m`
  return `${Math.floor(min / 60)}h ${pad(min % 60)}m`
}

const hhmm = (iso: string) =>
  new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })

export default function Board() {
  const [board, setBoard] = useState<BoardData | null>(null)
  const [failed, setFailed] = useState(false)
  const [offset, setOffset] = useState(0) // server clock minus local clock
  const [lastOk, setLastOk] = useState(0)
  const [litAt, setLitAt] = useState<Record<string, number>>({})
  const [now, setNow] = useState(() => Date.now())
  const seen = useRef<Record<string, string>>({})

  useEffect(() => {
    document.title = 'Live board · GDGoC Bilkent Mini Hackathon'
    const tick = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(tick)
  }, [])

  useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const data = await getBoard()
        if (!alive) return
        const t = Date.now()
        const lit: Record<string, number> = {}
        for (const team of data.teams) {
          const sig = JSON.stringify([team.lastCommit?.hash, team.commitCount, team.repoCreated, team.stages])
          if (seen.current[team.id] && seen.current[team.id] !== sig) lit[team.id] = t
          seen.current[team.id] = sig
        }
        setLitAt((prev) => ({ ...prev, ...lit }))
        setOffset(Date.parse(data.event.serverTime) - t)
        setBoard(data)
        setLastOk(t)
        setFailed(false)
      } catch {
        if (alive) setFailed(true)
      }
    }
    load()
    const poll = setInterval(load, POLL_MS)
    return () => {
      alive = false
      clearInterval(poll)
    }
  }, [])

  if (!board) {
    return (
      <main className="board board--empty">
        <p>{failed ? "Can't reach the board server. Retrying every 10 seconds." : 'Connecting to the board…'}</p>
      </main>
    )
  }

  const { event, teams } = board
  const serverNow = now + offset
  const start = Date.parse(event.startTime)
  const end = Date.parse(event.endTime)
  const phase = serverNow < start ? 'before' : serverNow >= end || event.status === 'ENDED' ? 'ended' : 'running'
  const remaining = end - serverNow
  const clockTone = phase !== 'running' ? '' : remaining < 60_000 ? 'red' : remaining < 600_000 ? 'yellow' : ''
  const staleFor = now - lastOk

  return (
    <main className={`board board--${phase}`}>
      <header className="head">
        <div className="head__event">
          <div className="lockup">
            <GdgMark />
            <span>GDGoC on Bilkent</span>
          </div>
          <h1>Mini Hackathon</h1>
          <p className="head__status">
            {phase === 'before' && `Starts ${hhmm(event.startTime)} · ends ${hhmm(event.endTime)}`}
            {phase === 'running' && `Running · cutoff ${hhmm(event.endTime)}`}
            {phase === 'ended' && `Final · commits locked at ${hhmm(event.endTime)}`}
            {(failed || staleFor > STALE_MS) && (
              <span className="stale">Connection lost · last update {Math.round(staleFor / 1000)}s ago</span>
            )}
          </p>
        </div>
        <div className={`clock clock--${clockTone || 'plain'}`}>
          <div className="clock__time">
            {phase === 'ended' ? "Time's up" : <Digits text={clock(phase === 'before' ? start - serverNow : remaining)} />}
          </div>
          {phase !== 'ended' && <div className="clock__label">{phase === 'before' ? 'until start' : 'remaining'}</div>}
        </div>
      </header>
      <div className="rule" aria-hidden="true" />

      <div className="table-wrap" style={{ '--rows': Math.max(teams.length, 1) } as React.CSSProperties}>
        {teams.length === 0 ? (
          <p className="none">No teams registered yet.</p>
        ) : (
          <table>
            <colgroup>
              <col className="c-team" />
              <col className="c-status" />
              <col className="c-progress hide-narrow" />
              <col className="c-commits" />
              <col />
              <col className="c-ago hide-narrow" />
            </colgroup>
            <thead>
              <tr>
                <th>Team</th>
                <th>Status</th>
                <th className="hide-narrow">Progress</th>
                <th className="num">Commits</th>
                <th>Last commit</th>
                <th className="num hide-narrow">{phase === 'ended' ? 'At' : 'Ago'}</th>
              </tr>
            </thead>
            <tbody>
              {teams.map((t) => {
                const status = teamStatus(t)
                const lit = now - (litAt[t.id] ?? 0) < LIT_MS
                const fill = status.tone === 'green' ? 'green' : 'blue'
                return (
                  <tr key={t.id} className={lit ? 'lit' : undefined}>
                    <td>
                      <div className="team">{t.name}</div>
                    </td>
                    <td>
                      <span className={`pill pill--${status.tone}`}>{status.label}</span>
                    </td>
                    <td className="hide-narrow">
                      <div className="stages" role="img" aria-label={`${STAGES.filter(([k]) => t.stages[k]).length} of 6 stages done`}>
                        {STAGES.map(([key, label]) => (
                          <i key={key} title={label} className={t.stages[key] ? `on on--${fill}` : undefined} />
                        ))}
                      </div>
                    </td>
                    <td className="num commits">{t.repoCreated ? t.commitCount : '—'}</td>
                    <td>
                      {t.lastCommit ? (
                        <>
                          <div className="msg">{t.lastCommit.message}</div>
                          <div className="sub">{t.lastCommit.author}</div>
                        </>
                      ) : (
                        <div className="sub">No commits yet</div>
                      )}
                    </td>
                    <td className="num ago hide-narrow">{!t.lastCommit
                        ? '—'
                        : phase === 'ended'
                          ? hhmm(t.lastCommit.timestamp)
                          : ago(serverNow - Date.parse(t.lastCommit.timestamp))}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>
    </main>
  )
}
