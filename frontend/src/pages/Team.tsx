import { useEffect, useState, type FormEvent } from 'react'
import { getBoard, patchStages, STAGES, type Stages, type Team as TeamData } from '../api'
import GdgMark from '../GdgMark'
import './Form.css'

const TEAM_KEY = 'checkin-team'

type Notice = { tone: 'ok' | 'error'; text: string }

export default function Team() {
  const [teams, setTeams] = useState<TeamData[] | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [teamId, setTeamId] = useState(() => localStorage.getItem(TEAM_KEY) ?? '')
  const [draft, setDraft] = useState<Stages | null>(null)
  const [pin, setPin] = useState('')
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)

  useEffect(() => {
    document.title = 'Team check-in · GDGoC Bilkent Mini Hackathon'
    getBoard()
      .then((board) => setTeams(board.teams))
      .catch(() => setLoadFailed(true))
  }, [])

  const team = teams?.find((t) => t.id === teamId)
  const stages = draft ?? team?.stages
  const changed = !!(draft && team && STAGES.some(([key]) => draft[key] !== team.stages[key]))

  const chooseTeam = (id: string) => {
    setTeamId(id)
    localStorage.setItem(TEAM_KEY, id)
    setDraft(null)
    setPin('')
    setNotice(null)
  }

  const toggle = (key: keyof Stages) => {
    if (!stages) return
    setDraft({ ...stages, [key]: !stages[key] })
    setNotice(null)
  }

  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (!team || !draft || !changed) return
    setSaving(true)
    const res = await patchStages(team.id, pin, draft)
    setSaving(false)
    if (res.success) {
      setTeams((all) => all && all.map((t) => (t.id === team.id ? { ...t, stages: draft } : t)))
      setDraft(null)
      setNotice({ tone: 'ok', text: 'Saved. Your row on the board updates within 10 seconds.' })
    } else if (res.status === 401) {
      setNotice({ tone: 'error', text: `Wrong PIN for ${team.name}. Ask an organiser if you've lost it.` })
    } else {
      setNotice({ tone: 'error', text: `Not saved: ${res.message} Try again in a moment.` })
    }
  }

  return (
    <main className="form-page">
      <header className="form-page__head">
        <div className="lockup">
          <GdgMark />
          <span>GDGoC on Bilkent · Mini Hackathon</span>
        </div>
        <h1>Team check-in</h1>
        <p>Mark the milestones your team has reached. They show up on the live board.</p>
      </header>
      <div className="rule" aria-hidden="true" />

      {!teams ? (
        <p className="form-page__state">
          {loadFailed ? "Can't load the team list. Refresh the page to try again." : 'Loading teams…'}
        </p>
      ) : (
        <form className="form-page__form" onSubmit={save}>
          <label className="field">
            <span className="field__label">Team</span>
            <select value={team ? teamId : ''} onChange={(e) => chooseTeam(e.target.value)} required>
              <option value="" disabled>
                Choose your team
              </option>
              {teams.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.name}
                </option>
              ))}
            </select>
          </label>

          {team && stages && (
            <>
              <fieldset className="milestones">
                <legend className="field__label">Milestones</legend>
                {STAGES.map(([key, label], i) => {
                  const finish = key === 'demoReady' || key === 'submitted'
                  return (
                    <label key={key} className={`milestone${finish ? ' milestone--finish' : ''}`}>
                      <input type="checkbox" checked={stages[key]} onChange={() => toggle(key)} />
                      <span className="milestone__box" aria-hidden="true">
                        <svg viewBox="0 0 24 24">
                          <path d="M5 12.5 10 17.5 19 7" />
                        </svg>
                      </span>
                      <span className="milestone__n">{i + 1}</span>
                      <span className="milestone__label">{label}</span>
                    </label>
                  )
                })}
              </fieldset>

              <label className="field">
                <span className="field__label">Team PIN</span>
                <input
                  type="password"
                  inputMode="numeric"
                  autoComplete="off"
                  value={pin}
                  onChange={(e) => {
                    setPin(e.target.value)
                    if (notice?.tone === 'error') setNotice(null)
                  }}
                  aria-invalid={notice?.tone === 'error' || undefined}
                  aria-describedby="checkin-notice"
                  required
                />
              </label>

              <button type="submit" disabled={!changed || saving}>
                {saving ? 'Saving…' : 'Save milestones'}
              </button>

              <p id="checkin-notice" className={`notice notice--${notice?.tone ?? 'hint'}`} role="status">
                {notice?.text ?? (changed ? 'Enter your team PIN to save.' : 'Tick or untick a milestone to make a change.')}
              </p>
            </>
          )}
        </form>
      )}
    </main>
  )
}
