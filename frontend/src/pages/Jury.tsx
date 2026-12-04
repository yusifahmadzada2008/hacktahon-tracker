import { useEffect, useState, type FormEvent } from 'react'
import { CRITERIA, getBoard, postScore, type JuryScore, type Team } from '../api'
import GdgMark from '../GdgMark'
import './Form.css'

const NAME_KEY = 'jury-name'
const SCORED_KEY = 'jury-scored'

type Criterion = (typeof CRITERIA)[number][0]
type Notice = { tone: 'ok' | 'error'; text: string }

const emptyScores = (): Record<Criterion, string> => ({ workingProduct: '', creativity: '', presentation: '' })

export default function Jury() {
  const [teams, setTeams] = useState<Team[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [juryName, setJuryName] = useState(() => localStorage.getItem(NAME_KEY) ?? '')
  const [teamId, setTeamId] = useState('')
  const [scores, setScores] = useState(emptyScores)
  // This device's own record of submitted teams; the contract has no endpoint to read them back.
  const [scored, setScored] = useState<string[]>(() => JSON.parse(localStorage.getItem(SCORED_KEY) ?? '[]'))
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)
  // Bumped after each submit so the score inputs remount and drop :user-invalid.
  const [round, setRound] = useState(0)

  useEffect(() => {
    document.title = 'Jury scoring · GDGoC Bilkent Mini Hackathon'
    getBoard()
      .then((board) => setTeams(board.teams))
      .catch(() => setLoadFailed(true))
  }, [])

  const team = teams?.find((t) => t.id === teamId)
  const filled = CRITERIA.every(([key]) => scores[key] !== '')
  const total = CRITERIA.reduce((sum, [key]) => sum + (Number(scores[key]) || 0), 0)

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    if (!team) return
    const name = juryName.trim()
    const score: JuryScore = {
      teamId: team.id,
      juryName: name,
      workingProduct: Number(scores.workingProduct),
      creativity: Number(scores.creativity),
      presentation: Number(scores.presentation),
    }
    setSaving(true)
    const res = await postScore(score)
    setSaving(false)
    if (!res.success) {
      setNotice({ tone: 'error', text: `Not saved: ${res.message} Your scores are still here; try again.` })
      return
    }
    localStorage.setItem(NAME_KEY, name)
    const next = scored.includes(team.id) ? scored : [...scored, team.id]
    localStorage.setItem(SCORED_KEY, JSON.stringify(next))
    setScored(next)
    setTeamId('')
    setScores(emptyScores())
    setRound((r) => r + 1)
    setNotice({ tone: 'ok', text: `Saved ${team.name}: ${total} / 70. Pick the next team.` })
  }

  return (
    <main className="form-page">
      <header className="form-page__head">
        <div className="lockup">
          <GdgMark />
          <span>GDGoC on Bilkent · Mini Hackathon</span>
        </div>
        <h1>Jury scoring</h1>
        <p>Score each team after its demo. Code quality and process points are added automatically.</p>
      </header>
      <div className="rule" aria-hidden="true" />

      {!teams ? (
        <p className="form-page__state">
          {loadFailed ? "Can't load the team list. Refresh the page to try again." : 'Loading teams…'}
        </p>
      ) : (
        <form className="form-page__form" onSubmit={submit}>
          <label className="field">
            <span className="field__label">Your name</span>
            <input
              type="text"
              autoComplete="name"
              value={juryName}
              onChange={(e) => setJuryName(e.target.value)}
              placeholder="e.g. Ayşe Kaya"
              required
            />
          </label>

          <label className="field">
            <span className="field__label">Team</span>
            <select
              value={teamId}
              onChange={(e) => {
                setTeamId(e.target.value)
                setNotice(null)
              }}
              required
            >
              <option value="" disabled>
                Choose a team
              </option>
              {teams.map((t) => (
                <option key={t.id} value={t.id}>
                  {scored.includes(t.id) ? `${t.name} · scored` : t.name}
                </option>
              ))}
            </select>
            {team && scored.includes(team.id) && (
              <span className="field__hint">You already scored this team. Submitting again sends a second score.</span>
            )}
          </label>

          <fieldset key={round} className="scores">
            <legend className="field__label">Scores</legend>
            {CRITERIA.map(([key, label, max, hint]) => (
              <label key={key} className="score">
                <span className="score__text">
                  <span className="score__label">{label}</span>
                  <span className="score__hint">{hint}</span>
                </span>
                <span className="score__entry">
                  <input
                    type="number"
                    inputMode="numeric"
                    min={0}
                    max={max}
                    step={1}
                    value={scores[key]}
                    onChange={(e) => setScores({ ...scores, [key]: e.target.value })}
                    required
                  />
                  <span className="score__max">/ {max}</span>
                </span>
              </label>
            ))}
            <div className="score score--total" aria-live="polite">
              <span className="score__label">Jury total</span>
              <span className="score__entry">
                <span className="score__sum">{total}</span>
                <span className="score__max">/ 70</span>
              </span>
            </div>
          </fieldset>

          <button type="submit" disabled={!team || !filled || saving}>
            {saving ? 'Saving…' : 'Submit score'}
          </button>

          <p className={`notice notice--${notice?.tone ?? 'hint'}`} role="status">
            {notice?.text ?? (team ? '' : 'Choose a team to start scoring.')}
          </p>
        </form>
      )}
    </main>
  )
}
