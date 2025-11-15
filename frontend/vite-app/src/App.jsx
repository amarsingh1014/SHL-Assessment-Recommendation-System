import React, { useState, useEffect, useRef } from 'react'
import axios from 'axios'

const API_URL = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000'

function formatBool(v) {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'boolean') return v ? 'Yes' : 'No'
  const s = String(v).trim().toLowerCase()
  if (['yes','true','1'].includes(s)) return 'Yes'
  if (['no','false','0'].includes(s)) return 'No'
  return String(v)
}

export default function App() {
  const [query, setQuery] = useState('')
  const [k, setK] = useState(5)
  const [rows, setRows] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [sortBy, setSortBy] = useState('relevance')
  const sortTimer = useRef(null)
  // no theme toggle — keep header simple

  async function recommend() {
    setLoading(true)
    setError(null)
    try {
      const resp = await axios.get(`${API_URL}/recommend`, {
        params: { q: query, k }
      })
      let recs = resp.data.recommendations || []
      // sorting
      if (sortBy === 'duration_asc') {
        recs = recs.slice().sort((a,b)=> (a.duration_minutes||Infinity) - (b.duration_minutes||Infinity))
      } else if (sortBy === 'duration_desc') {
        recs = recs.slice().sort((a,b)=> (b.duration_minutes||0) - (a.duration_minutes||0))
      }
      setRows(recs)
    } catch (e) {
      setError(String(e))
    } finally {
      setLoading(false)
    }
  }

  // Auto-run recommend when sort changes (debounced)
  useEffect(() => {
    if (!query || !query.trim()) return
    // debounce so switching sort quickly doesn't spam the backend
    if (sortTimer.current) clearTimeout(sortTimer.current)
    sortTimer.current = setTimeout(() => {
      recommend()
    }, 300)
    return () => {
      if (sortTimer.current) clearTimeout(sortTimer.current)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sortBy])

  // Ctrl/Cmd+Enter => run recommend
  useEffect(() => {
    function onKey(e) {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        if (query && query.trim() && !loading) recommend()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, loading])

  return (
    <div className="container">
      <header className="top">
        <h1>SHL Assessment Recommender</h1>
        <div className="hint">Tip: press <kbd>Ctrl/Cmd</kbd> + <kbd>Enter</kbd> to run</div>
      </header>

      <div className="controls">
        <div className="left">
          <textarea value={query} onChange={e=>setQuery(e.target.value)} placeholder="Enter query or JD URL" />
        </div>
        <aside className="right">
          <label>How many</label>
          <input type="number" min={1} max={50} value={k} onChange={e=>setK(Number(e.target.value))} />

          <label>Sort by</label>
          <select value={sortBy} onChange={e=>setSortBy(e.target.value)}>
            <option value="relevance">Relevance</option>
            <option value="duration_asc">Duration: Short → Long</option>
            <option value="duration_desc">Duration: Long → Short</option>
          </select>

          <button className="primary" onClick={recommend} disabled={loading || !query.trim()}>Recommend</button>
        </aside>
      </div>

      {loading && <div className="status">Loading…</div>}
      {error && <div className="error">{error}</div>}

      <div className="results-header">
        <div className="results-count">{rows.length} result{rows.length === 1 ? '' : 's'}</div>
        <div className="results-info">Sorted: <strong>{sortBy.replace('_',' ')}</strong></div>
      </div>

      <div className="results">
        {rows.map((r, i) => (
          <div className="card" key={i}>
            <div className="card-left-accent" />
            <div className="card-body">
              <div className="card-header">
                <h3>{i+1}. {r.title || r.name || 'Untitled'}</h3>
                <div className="score-badge">{typeof r.score === 'number' ? (r.score.toFixed(2)) : (r.score ?? '—')}</div>
              </div>

              {r.url && <a className="open-link" href={r.url} target="_blank" rel="noreferrer">Open link</a>}

              <p className="summary">{r.test_type_full || r.test_type || '—'} • Duration: {r.duration_minutes ?? '—'} mins • Languages: {r.languages || '—'}</p>

              <div className="meta">
                <div className="meta-col">
                  <div className="meta-title">Job levels</div>
                  <div className="chips">{(r.job_levels || '').split(',').filter(Boolean).map((j, idx)=>(<span className="chip" key={idx}>{j.trim()}</span>)) || '—'}</div>
                </div>

                <div className="meta-col small">
                  <div className="meta-title">Remote testing</div>
                  <div>{formatBool(r.remote_testing)}</div>
                </div>

                <div className="meta-col small">
                  <div className="meta-title">Adaptive IRT</div>
                  <div>{formatBool(r.adaptive_irt)}</div>
                </div>

                <div className="meta-col small">
                  <div className="meta-title">Rank</div>
                  <div>{r.rank ?? i+1}</div>
                </div>
              </div>

              {r.description && <details className="desc"><summary>Description</summary><p>{r.description}</p></details>}
            </div>
          </div>
        ))}
      </div>

    </div>
  )
}
