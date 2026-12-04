import { useEffect, useState, type CSSProperties, type FormEvent } from 'react'
import { getLeaderboard, type Leaderboard as LeaderboardData } from '../api'
import GdgMark from '../GdgMark'
import './Board.css'
import './Leaderboard.css'

const POLL_MS = 15_000
// Session only: a projector laptop shouldn't keep the key after the browser closes.
const KEY_STORE = 'admin-key'

const pts = (n: number) => n.toFixed(1)

export default function Leaderboard() {
  const [data, setData] = useState<LeaderboardData | null>(null)
  const [failed, setFailed] = useState(false)
  const [adminKey, setAdminKey] = useState(() => sessionStorage.getItem(KEY_STORE) ?? '')
  const [keyInput, setKeyInput] = useState('')
  const [wrongKey, setWrongKey] = useState(false)

  useEffect(() => {
    document.title = 'Final standings · GDGoC Bilkent Mini Hackathon'
  }, [])

  useEffect(() => {
    let alive = true
    const load = async () => {
      try {
        const { status, data } = await getLeaderboard(adminKey)
        if (!alive) return
        if (adminKey && (status === 401 || status === 403 || (data && !data.isVisible))) {
          sessionStorage.removeItem(KEY_STORE)
          setWrongKey(true)
          setAdminKey('')
        }
        if (data) setData(data)
        setFailed(!data)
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
  }, [adminKey])

  const unlock = (e: FormEvent) => {
    e.preventDefault()
    const key = keyInput.trim()
    sessionStorage.setItem(KEY_STORE, key)
    setWrongKey(false)
    setKeyInput('')
    setAdminKey(key)
  }

  const rankings = [...(data?.rankings ?? [])].sort((a, b) => a.rank - b.rank || b.totalScore - a.totalScore)
  const visible = !!data?.isVisible

  return (
    <main className="board standings">
      <header className="head">
        <div className="head__event">
          <div className="lockup">
            <GdgMark />
            <span>GDGoC on Bilkent · Mini Hackathon</span>
          </div>
          <h1>Final standings</h1>
          <p className="head__status">
            Jury 70 · Code quality 20 · Process 10
            {failed && <span className="stale">Can't reach the server · retrying</span>}
          </p>
        </div>
      </header>
      <div className="rule" aria-hidden="true" />

      {!data ? (
        <p className="none">{failed ? "Can't load the standings. Retrying every 15 seconds." : 'Loading standings…'}</p>
      ) : !visible ? (
        <section className="locked">
          <svg className="locked__icon" viewBox="0 0 24 24" aria-hidden="true">
            <rect x="4.5" y="10.5" width="15" height="10" rx="1.5" />
            <path d="M8 10.5V7.5a4 4 0 0 1 8 0v3" />
          </svg>
          <h2>Standings are hidden</h2>
          <p>They'll be revealed at the closing ceremony.</p>
          <form className="locked__form" onSubmit={unlock}>
            <label className="locked__label" htmlFor="admin-key">
              Admin key
            </label>
            <div className="locked__row">
              <input
                id="admin-key"
                type="password"
                autoComplete="off"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                aria-invalid={wrongKey || undefined}
                aria-describedby="admin-key-msg"
                required
              />
              <button type="submit">Reveal</button>
            </div>
            <p id="admin-key-msg" className="locked__msg" role="status">
              {wrongKey ? 'That admin key was not accepted.' : ''}
            </p>
          </form>
        </section>
      ) : rankings.length === 0 ? (
        <p className="none">No scores yet.</p>
      ) : (
        <div className="table-wrap" style={{ '--rows': rankings.length } as CSSProperties}>
          <table>
            <colgroup>
              <col className="c-rank" />
              <col />
              <col className="c-score" />
              <col className="c-score" />
              <col className="c-score" />
              <col className="c-total" />
            </colgroup>
            <thead>
              <tr>
                <th className="num">Rank</th>
                <th>Team</th>
                <th className="num">Jury /70</th>
                <th className="num">Quality /20</th>
                <th className="num">Process /10</th>
                <th className="num">Total</th>
              </tr>
            </thead>
            <tbody>
              {rankings.map((r, i) => (
                <tr
                  key={r.teamId}
                  className={i === 0 ? 'winner' : undefined}
                  style={{ '--i': i + 1 } as CSSProperties}
                >
                  <td className="num lb-rank">{r.rank}</td>
                  <td>
                    <div className="team">{r.teamName}</div>
                  </td>
                  <td className="num lb-score">{pts(r.juryScore)}</td>
                  <td className="num lb-score">{pts(r.qualityScore)}</td>
                  <td className="num lb-score">{pts(r.processScore)}</td>
                  <td className="num lb-total">{pts(r.totalScore)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </main>
  )
}
