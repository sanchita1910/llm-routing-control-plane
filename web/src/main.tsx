import React, { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Activity, ArrowDownLeft, ArrowRight, AudioLines, Blocks, ChevronDown,
  ChevronRight, CircleHelp, Clock3, Command, Gauge, Globe2, KeyRound,
  LayoutDashboard, Menu, MessageSquareText, MoreHorizontal, Plus, Radio,
  RefreshCw, Search, Send, Settings2, ShieldCheck, Sparkles, Timer,
  TriangleAlert, X, GitBranch, ScanSearch, ShieldAlert,
} from 'lucide-react'
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import './styles.css'
import './observability.css'
import { ObservabilityLab } from './ObservabilityLab'
import { PUBLIC_DEMO, grafanaTraceUrl } from './demoMode'
import { getPublicDashboard, runPublicChat } from './publicDemo'
import type { Attempt, Event, Snapshot, Team } from './types'

const nav = [
  { group: 'PLATFORM', items: [
    { label: 'Overview', icon: LayoutDashboard },
    { label: 'Playground', icon: MessageSquareText },
    { label: 'Failure lab', icon: Radio },
    { label: 'Request inspector', icon: Activity },
    { label: 'Observability lab', icon: ScanSearch },
  ] },
  { group: 'GOVERNANCE', items: [{ label: 'Teams & limits', icon: ShieldCheck }] },
]
const cx = (...names: (string | false | undefined)[]) => names.filter(Boolean).join(' ')
const ago = (timestamp: number) => {
  const seconds = Math.max(0, Math.floor(Date.now() / 1000 - timestamp))
  return seconds < 60 ? `${seconds}s ago` : `${Math.floor(seconds / 60)}m ago`
}
const pretty = (value: number | null) => value == null ? '—' : Math.round(value).toLocaleString()
const formatTokens = (value: number | null) => value == null ? 'N/A' : value.toLocaleString()
const percent = (value: number | null, total: number | null) => value == null || total == null || total === 0 ? 0 : Math.round(value / total * 100)

function App() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [page, setPage] = useState('Overview')
  const [team, setTeam] = useState('studio')
  const [model, setModel] = useState('')
  const [prompt, setPrompt] = useState('Explain how a local LLM gateway can safely route requests between providers in three concise bullet points.')
  const [failure, setFailure] = useState<'429' | '503' | 'timeout'>('503')
  const [sending, setSending] = useState(false)
  const [result, setResult] = useState<Event | null>(null)
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState('')
  const [expanded, setExpanded] = useState<string | null>(null)
  const [search, setSearch] = useState('')
  const [menu, setMenu] = useState(false)
  const [toast, setToast] = useState('')

  const refresh = useCallback(async () => {
    if (PUBLIC_DEMO) {
      setSnapshot(getPublicDashboard() as Snapshot)
      setModel('Browser mock (public demo)')
      return
    }
    try {
      const response = await fetch('/api/demo/dashboard')
      if (!response.ok) throw new Error('Dashboard could not connect to the gateway')
      const data: Snapshot = await response.json()
      setSnapshot(data)
      if (!model && data.models.length) setModel(data.models[0].id)
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : 'Gateway unavailable')
    }
  }, [model])

  useEffect(() => {
    void refresh()
    if (PUBLIC_DEMO) return
    const timer = window.setInterval(refresh, 4000)
    return () => window.clearInterval(timer)
  }, [refresh])
  useEffect(() => {
    if (!toast) return
    const timer = window.setTimeout(() => setToast(''), 2400)
    return () => window.clearTimeout(timer)
  }, [toast])

  const submit = async (simulate: boolean) => {
    if (sending || !prompt.trim()) return
    setSending(true); setError(''); setResult(null); setAnswer('')
    if (PUBLIC_DEMO) {
      try {
        const demo = await runPublicChat({ team, failure: simulate ? failure : null })
        setAnswer(demo.answer); setResult(demo.event as Event); setSnapshot(demo.snapshot as Snapshot)
        setPage(simulate ? 'Failure lab' : 'Playground')
      } catch { setError('Browser simulation did not complete.') }
      finally { setSending(false) }
      return
    }
    const started = performance.now()
    try {
      const response = await fetch('/api/demo/chat', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          model: model || snapshot?.models[0]?.id, team, failure: simulate ? failure : null,
          messages: [{ role: 'user', content: prompt }], max_tokens: 160,
        }),
      })
      const json = await response.json()
      const requestId = response.headers.get('x-request-id') || ''
      if (!response.ok) {
        setError(json.error?.message || 'Request failed')
        setResult({ id: requestId, team, created: Math.floor(Date.now() / 1000), status: response.status,
          error: json.error?.code || 'request_failed', model, latency_ms: performance.now() - started,
          provider: null, fallback: false, attempts: [], usage: null })
      } else {
        setAnswer(json.choices?.[0]?.message?.content || '')
        await new Promise(resolve => window.setTimeout(resolve, 100))
        await refresh()
        const recent = (await (await fetch('/api/demo/dashboard')).json() as Snapshot).history
          .find(event => event.id === requestId)
        if (recent) {
          setResult(recent)
        } else {
          setResult(null)
          if (simulate) setError('The completion returned, but authoritative request history is unavailable. Fallback outcome is unverified.')
          else setError('The completion returned, but request history is temporarily unavailable.')
        }
        setPage(simulate ? 'Failure lab' : 'Playground')
      }
    } catch {
      setError('Gateway is not responding. Start Redis, Ollama and the LLM Routing Control Plane server.')
    } finally {
      setSending(false)
      void refresh()
    }
  }

  const runFailure = async (type = failure) => {
    if (sending || !prompt.trim()) return
    setFailure(type)
    setPage('Failure lab')
    setSending(true)
    setError(''); setResult(null); setAnswer('')
    if (PUBLIC_DEMO) {
      try {
        const demo = await runPublicChat({ team, failure: type })
        setAnswer(demo.answer); setResult(demo.event as Event); setSnapshot(demo.snapshot as Snapshot)
      } catch { setError('Browser simulation did not complete.') }
      finally { setSending(false) }
      return
    }
    try {
      const response = await fetch('/api/demo/chat', {
        method: 'POST', headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          model: model || snapshot?.models[0]?.id, team, failure: type,
          messages: [{ role: 'user', content: prompt }], max_tokens: 160,
        }),
      })
      const json = await response.json()
      const requestId = response.headers.get('x-request-id') || ''
      if (!response.ok) {
        setError(json.error?.message || 'Request failed')
        return
      }
      setAnswer(json.choices?.[0]?.message?.content || '')
      const fresh: Snapshot = await (await fetch('/api/demo/dashboard')).json()
      setSnapshot(fresh)
      const event = fresh.history.find(item => item.id === requestId)
      if (event) setResult(event)
      else {
        setResult(null)
        setError('The completion returned, but authoritative request history is unavailable. Fallback outcome is unverified.')
      }
    } catch {
      setError('Gateway is not responding. Start Redis, Ollama and the LLM Routing Control Plane server.')
    } finally {
      setSending(false)
      void refresh()
    }
  }
  useEffect(() => {
    const shortcut = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key === 'Enter' && (page === 'Playground' || page === 'Failure lab')) {
        event.preventDefault()
        void submit(page === 'Failure lab')
      }
    }
    window.addEventListener('keydown', shortcut)
    return () => window.removeEventListener('keydown', shortcut)
  }, [page, submit])
  const history = snapshot?.history.filter(item =>
    !search || [item.id, item.team, item.provider, item.error, String(item.status)].some(value => value?.toLowerCase().includes(search.toLowerCase())),
  ) || []
  const bars = snapshot?.summary.latency_buckets.map(item => ({ name: item.label, requests: item.count })) || []
  const success = snapshot?.summary.success_rate
  const recent = [...(snapshot?.history || [])].slice(0, 6)
  const selectedTeam = snapshot?.teams.find(item => item.id === team)
  const greeting = new Date().getHours() < 12 ? 'Good morning' : new Date().getHours() < 18 ? 'Good afternoon' : 'Good evening'

  return <div className="shell">
    <aside className={cx('sidebar', menu && 'sidebar-open')}>
      <div className="brand">
        <div className="brand-mark"><AudioLines size={21} strokeWidth={2.5}/></div>
        <span>LLM Routing</span>
        <button className="icon-button sidebar-close" onClick={() => setMenu(false)}><X size={17}/></button>
      </div>
      <div className="workspace">
          <div className="workspace-mark">L</div>
        <div className="workspace-info"><b>Routing Control Plane demo</b><span>{PUBLIC_DEMO ? 'Static public mode' : 'Local environment'}</span></div>
        <ChevronDown size={15} className="muted"/>
      </div>
      <nav>{nav.map(section => <div className="nav-section" key={section.group}>
        <div className="nav-heading">{section.group}<button className="icon-button tiny"><MoreHorizontal size={16}/></button></div>
        {section.items.map(item => <button key={item.label} className={cx('nav-item', page === item.label && 'active')}
          onClick={() => { setPage(item.label); setMenu(false) }}>
          <item.icon size={17} strokeWidth={1.8}/><span>{item.label}</span>
          {item.label === 'Failure lab' && <span className="nav-count">{snapshot?.summary.fallbacks || 0}</span>}
        </button>)}
      </div>)}</nav>
      <div className="sidebar-bottom">
        <button className="nav-item" onClick={() => setToast(PUBLIC_DEMO ? 'API documentation is available in the project repository.' : 'API documentation is available at /docs')}><CircleHelp size={17}/><span>Documentation</span><ArrowDownLeft size={14} className="muted"/></button>
        <div className="profile"><div className="avatar">L</div><div className="profile-info"><b>Demo operator</b><span>{PUBLIC_DEMO ? 'Public portfolio demo' : 'Local workspace'}</span></div><MoreHorizontal size={18} className="muted"/></div>
      </div>
    </aside>

    {menu && <button className="scrim" onClick={() => setMenu(false)} aria-label="Close navigation"/>}
    <main className="main">
      <header className="topbar">
        <div className="crumb"><button className="icon-button menu-toggle" onClick={() => setMenu(true)}><Menu size={19}/></button>
          <span>Workspace</span><ChevronRight size={14}/><b>{page}</b></div>
        <div className="top-actions">
          <div className={cx('live-pill', PUBLIC_DEMO ? 'simulated' : snapshot?.providers.some(provider => provider.name === 'Ollama' && provider.available) ? 'online' : 'offline')}>
            <span className="pulse"/>{PUBLIC_DEMO ? 'Public demo · recorded' : snapshot?.providers.some(provider => provider.name === 'Ollama' && provider.available) ? 'Gateway online' : 'Gateway offline'}
          </div>
          <button className="icon-button refresh-button" onClick={() => { void refresh(); setToast('Metrics refreshed') }} title="Refresh metrics"><RefreshCw size={16}/></button>
          <div className="top-avatar">L</div>
        </div>
      </header>

      <div className="content">
        {error && <div className="alert"><TriangleAlert size={17}/><span>{error}</span><button onClick={() => setError('')}><X size={15}/></button></div>}
        {page === 'Overview' && <Overview snapshot={snapshot} setPage={setPage} greeting={greeting} runFailure={runFailure} recent={recent} bars={bars}/>}
        {(page === 'Playground' || page === 'Failure lab') && <Studio page={page} prompt={prompt} setPrompt={setPrompt}
          team={team} setTeam={setTeam} model={model} setModel={setModel} snapshot={snapshot}
          failure={failure} setFailure={setFailure} sending={sending} result={result} answer={answer}
          runNormal={() => submit(false)} runFailure={runFailure} error={error} setError={setError}/>}
        {page === 'Request inspector' && <Inspector snapshot={snapshot} history={history} search={search} setSearch={setSearch} expanded={expanded} setExpanded={setExpanded}/>}
        {page === 'Teams & limits' && <Teams snapshot={snapshot}/>}
        {page === 'Observability lab' && <ObservabilityLab/>}
      </div>
      <footer className="footer"><span><span className="footer-mark">L</span> LLM Routing Control Plane <span className="footer-version">v1.0.0</span></span>
        <span><span className="footer-dot"/>{PUBLIC_DEMO ? 'Static demo · no private services connected' : 'Running locally on your machine'}</span>{!PUBLIC_DEMO && <button onClick={() => { const url = grafanaTraceUrl(''); if (url) window.open(url.split('/explore')[0], '_blank', 'noopener,noreferrer') }}>Grafana <ArrowRight size={13}/></button>}</footer>
    </main>
    {toast && <div className="toast"><ShieldCheck size={16}/>{toast}</div>}
  </div>
}

function Overview({ snapshot, setPage, greeting, runFailure, recent, bars }: {
  snapshot: Snapshot | null; setPage: (page: string) => void; greeting: string
  runFailure: () => void; recent: Event[]; bars: { name: string; requests: number }[]
}) {
  const stats = snapshot?.summary
  const teams = snapshot?.teams || []
  return <div className="page">
    <div className="welcome-row"><div><div className="eyebrow"><span className="live-dot"/>SYSTEM OVERVIEW</div>
      <h1>{greeting}, operator <span className="wave">✳</span></h1>
      <p className="subheading">{PUBLIC_DEMO ? 'Sanitized historical benchmark measurements with browser-only interactions.' : 'Here’s what’s happening across your local AI gateway.'}</p></div>
      <button className="button secondary" onClick={() => setPage('Request inspector')}><Activity size={15}/> View request logs</button></div>

    <div className="stat-grid">
      <MetricCard label="Total requests" value={pretty(stats?.total ?? 0)} note="Today, UTC" icon={Activity} iconStyle="lavender" trend={stats?.total ? `${stats.total} recorded` : 'Waiting for traffic'}/>
      <MetricCard label="Success rate" value={stats?.success_rate == null ? '—' : `${percent(stats.success_rate, 1)}%`} note="Successful completions" icon={ShieldCheck} iconStyle="green" trend={stats?.total ? `${Math.round(stats.success_rate! * stats.total)} succeeded` : 'No requests yet'}/>
      <MetricCard label="Fallbacks" value={pretty(stats?.fallbacks ?? 0)} note="Automatic recovery" icon={RefreshCw} iconStyle="amber" trend={stats?.fallbacks ? 'Mock → Ollama' : 'No failures simulated'}/>
      <MetricCard label="Avg. latency" value={stats?.average_latency_ms == null ? '—' : `${pretty(stats.average_latency_ms)}`} suffix={stats?.average_latency_ms == null ? '' : 'ms'} note="End-to-end response" icon={Timer} iconStyle="blue" trend="Measured on each request"/>
    </div>

    <div className="overview-grid">
      <section className="panel chart-panel">
        <div className="panel-heading"><div><h2>Request latency</h2><p>{PUBLIC_DEMO ? 'Recorded local benchmark distribution' : 'Observed requests by latency range'}</p></div><div className="select-like"><span className="footer-dot"/> Today <ChevronDown size={13}/></div></div>
        <div className="chart-legend"><span className="legend-dot"/> Recorded requests</div>
        {stats?.total ? <div className="chart"><ResponsiveContainer width="100%" height="100%">
          <AreaChart data={bars} margin={{ top: 16, right: 10, left: -18, bottom: 0 }}>
            <defs><linearGradient id="fillRequests" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#9c87fb" stopOpacity=".28"/><stop offset="95%" stopColor="#9c87fb" stopOpacity="0"/></linearGradient></defs>
            <CartesianGrid vertical={false} stroke="#eceaf2" strokeDasharray="3 4"/>
            <XAxis dataKey="name" tickLine={false} axisLine={false} tick={{ fill: '#93909f', fontSize: 11 }} dy={10}/>
            <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={{ fill: '#93909f', fontSize: 11 }}/>
            <Tooltip contentStyle={{ border: '1px solid #efedf4', borderRadius: 10, fontSize: 12 }} cursor={{ stroke: '#c1b3ff', strokeDasharray: '4 3' }}/>
            <Area type="monotone" dataKey="requests" stroke="#957af0" fill="url(#fillRequests)" strokeWidth={2.5} activeDot={{ r: 5, fill: '#957af0' }}/>
          </AreaChart></ResponsiveContainer></div> : <div className="empty-chart"><div className="empty-chart-icon"><Activity size={20}/></div>
          <b>Your request timeline starts here</b><span>Send a prompt to see real gateway traffic.</span><button onClick={() => setPage('Playground')}>Open the playground <ArrowRight size={14}/></button></div>}
        <div className="chart-foot"><span><span className="mini-dot"/> Actual request data</span><span>{stats?.total || 0} total requests</span></div>
      </section>

      <section className="panel provider-panel">
        <div className="panel-heading"><div><h2>Provider health</h2><p>{PUBLIC_DEMO ? 'Status recorded during the benchmark capture' : 'Live connections and routing targets'}</p></div><Globe2 size={17} className="muted"/></div>
        <div className="provider-list">{snapshot?.providers.map(provider => <div className="provider-row" key={provider.name}>
          <div className={cx('provider-icon', provider.simulated ? 'mock-icon' : 'ollama-icon')}>{provider.simulated ? <Blocks size={17}/> : <Sparkles size={17}/>}</div>
          <div className="provider-meta"><b>{provider.name}{provider.simulated && <span className="sim-chip">SIMULATED</span>}</b>
            <span>{provider.simulated ? 'Deterministic failure injection' : snapshot.models[0]?.id || 'Model not installed'}</span></div>
          <span className={cx('health-status', provider.available ? 'healthy' : provider.simulated ? 'simulated' : 'unhealthy')}><i/>{provider.available ? provider.simulated ? 'Ready' : 'Healthy' : provider.simulated ? 'Ready' : 'Offline'}</span>
        </div>)}</div>
        <div className="provider-foot"><span>Routing strategy</span><b><span className="route-chip">Sequential fallback</span></b></div>
        <div className="provider-foot"><span>Request timeout</span><b>30 seconds</b></div>
      </section>
    </div>

    <div className="lower-grid">
      <section className="panel recent-panel">
        <div className="panel-heading"><div><h2>Recent requests</h2><p>{PUBLIC_DEMO ? 'Sanitized benchmark and browser simulations' : 'Live activity from the gateway'}</p></div>
          <button className="text-link" onClick={() => setPage('Request inspector')}>View all <ArrowRight size={14}/></button></div>
        {recent.length ? <RequestRows events={recent} expanded={null} setExpanded={() => {}}/> :
          <div className="no-requests"><div className="empty-mini"><Clock3 size={19}/></div><b>No requests yet</b><span>Your API activity will appear here.</span></div>}
      </section>
      <section className="panel budget-panel">
        <div className="panel-heading"><div><h2>Team budgets</h2><p>{PUBLIC_DEMO ? 'Quota values are hidden in static mode' : 'Daily token consumption · UTC'}</p></div><button className="icon-button" onClick={() => setPage('Teams & limits')}><ArrowRight size={16}/></button></div>
        {teams.map(item => <div className="budget-row" key={item.id}>
          <div className="budget-label"><span className={cx('team-avatar', item.id)}>{item.name[0]}</span><b>{item.name}</b><span className="budget-used">{item.used == null ? 'N/A' : `${formatTokens(item.used)} / ${formatTokens(item.budget)}`}</span></div>
          {!PUBLIC_DEMO && <div className="progress"><i className={item.id} style={{ width: `${Math.min(100, percent(item.used == null || item.reserved == null ? null : item.used + item.reserved, item.budget))}%` }}/></div>}
          <div className="budget-details"><span>{item.remaining == null ? 'Quota values hidden in public mode' : `${formatTokens(item.remaining)} tokens remaining`}</span><span>{item.rate_rejections == null || item.budget_rejections == null ? 'N/A' : item.rate_rejections + item.budget_rejections ? `${item.rate_rejections + item.budget_rejections} rejections` : 'No rejections'}</span></div>
        </div>)}
        <button className="budget-manage" onClick={() => setPage('Teams & limits')}>Manage team limits <ArrowRight size={14}/></button>
      </section>
    </div>
    <div className="overview-cta"><div className="cta-icon"><Sparkles size={18}/></div><div><b>Ready to test the recovery path?</b><span>Trigger a controlled provider failure and watch LLM Routing Control Plane recover automatically.</span></div>
      <button className="button cta-button" onClick={runFailure}><Radio size={15}/> Open Failure Lab <ArrowRight size={14}/></button></div>
  </div>
}

function MetricCard({ label, value, suffix, note, icon: Icon, iconStyle, trend }: {
  label: string; value: string; suffix?: string; note: string; icon: typeof Activity; iconStyle: string; trend: string
}) {
  return <article className="panel metric-card"><div className="metric-top"><span>{label}</span><span className={cx('metric-icon', iconStyle)}><Icon size={16}/></span></div>
    <div className="metric-value">{value}<small>{suffix}</small></div><span className="metric-note">{note}</span>
    <div className="metric-trend"><span className={iconStyle === 'green' ? 'trend-good' : ''}>{iconStyle === 'green' ? '↗' : '•'}</span>{trend}</div></article>
}

function RequestRows({ events, expanded, setExpanded }: {
  events: Event[]; expanded: string | null; setExpanded: (id: string | null) => void
}) {
  return <div className="request-list">{events.map(event => <div className="request-item" key={event.id}>
    <button className="request-row" onClick={() => setExpanded(expanded === event.id ? null : event.id)}>
      <span className={cx('request-icon', event.status === 200 ? event.fallback ? 'request-fallback' : 'request-success' : 'request-error')}>
        {event.status === 200 ? event.fallback ? <RefreshCw size={14}/> : <MessageSquareText size={14}/> : <TriangleAlert size={14}/>}
      </span>
      <span className="request-main"><b>{event.fallback ? 'Fallback completed' : event.status === 200 ? 'Chat completion' : 'Request rejected'}</b>
        <small><span className={cx('provider-text', event.provider || undefined)}>{event.provider || '—'}</span><span>·</span>{event.model}</small></span>
      <span className={cx('status-code', event.status === 200 ? 'status-ok' : 'status-fail')}>{event.status}</span>
      <span className="request-latency">{pretty(event.latency_ms)} ms</span><span className="request-time">{ago(event.created)}</span>
      {expanded === event.id ? <ChevronDown size={15} className="muted"/> : <ChevronRight size={15} className="muted"/>}
    </button>
    {expanded === event.id && <div className="timeline"><div className="timeline-line"/>
      {event.attempts.length ? event.attempts.map((attempt, index) => <div className="timeline-entry" key={index}>
        <span className={cx('timeline-dot', attempt.error ? 'failed-dot' : 'success-dot')}/>
        <span className="timeline-provider">{attempt.provider}{attempt.simulated && <span className="sim-chip">SIMULATED</span>}</span>
        <span className={attempt.error ? 'timeline-error' : 'timeline-success'}>{attempt.error || 'Completed'}</span>
        <span className="timeline-duration">{pretty(attempt.duration_ms)} ms</span></div>) :
        <div className="timeline-entry"><span className="timeline-dot success-dot"/><span className="timeline-provider">{event.provider || 'Gateway'}</span>
          <span className="timeline-success">{event.error || 'Completed'}</span><span className="timeline-duration">{pretty(event.latency_ms)} ms</span></div>}
      <div className="timeline-usage">{event.usage ? `${formatTokens(event.usage.total_tokens)} tokens` : 'Usage unavailable'} <span>·</span> Request <code>{event.id.slice(0, 12)}</code>{event.trace_id && !PUBLIC_DEMO && grafanaTraceUrl(event.trace_id) && <> <span>·</span> Trace <a href={grafanaTraceUrl(event.trace_id)!} target="_blank" rel="noreferrer"><code>{event.trace_id.slice(0, 16)}</code> <ArrowRight size={10}/></a></>}</div>
    </div>}
  </div>)}</div>
}

function Studio({ page, prompt, setPrompt, team, setTeam, model, setModel, snapshot, failure, setFailure,
  sending, result, answer, runNormal, runFailure, error, setError }: {
  page: string; prompt: string; setPrompt: (text: string) => void; team: string; setTeam: (id: string) => void
  model: string; setModel: (id: string) => void; snapshot: Snapshot | null; failure: '429' | '503' | 'timeout'
  setFailure: (value: '429' | '503' | 'timeout') => void; sending: boolean; result: Event | null; answer: string
  runNormal: () => void; runFailure: (type?: '429' | '503' | 'timeout') => void; error: string; setError: (value: string) => void
}) {
  const lab = page === 'Failure lab'
  const chosenTeam = snapshot?.teams.find(item => item.id === team)
  return <div className="page studio-page">
    <div className="welcome-row"><div><div className="eyebrow"><span className={cx('live-dot', lab && 'amber-live')}/>{lab ? 'CONTROLLED SIMULATION' : 'INTERACTIVE PLAYGROUND'}</div>
      <h1>{lab ? 'Failure lab' : 'LLM playground'} <span className="page-count">{lab ? '02' : '01'}</span></h1>
      <p className="subheading">{PUBLIC_DEMO ? 'Browser-only mock interaction. No prompt leaves this page and no model is called.' : lab ? 'Simulate provider failures and inspect the automatic recovery path.' : 'Send a prompt through your local gateway and inspect the response.'}</p></div>
      <div className="team-picker"><span>DEMO TEAM</span><select value={team} onChange={event => setTeam(event.target.value)}>
        {snapshot?.teams.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select><ChevronDown size={13}/></div></div>
    <div className="studio-grid">
      <div className="panel composer-panel">
        <div className="panel-title"><div className="section-icon"><MessageSquareText size={17}/></div><div><h2>{lab ? 'Failure scenario' : 'New completion'}</h2><p>{PUBLIC_DEMO ? 'The public response is simulated in this browser; prompt text is never transmitted.' : lab ? 'The mock provider is simulated and clearly marked.' : 'Request a real completion from your local model.'}</p></div></div>
        {lab && <div className="scenario-box"><div className="scenario-heading"><div><span className="scenario-live"/><b>Failure injection</b></div><span className="sim-chip">SIMULATED PROVIDER</span></div>
          <p>{PUBLIC_DEMO ? 'Choose a deterministic mock failure, then view the browser-only mock recovery path.' : 'Inject a controlled error at the first provider. The gateway will then route the same request to Ollama.'}</p>
          <div className="failure-options">{(['429', '503', 'timeout'] as const).map(type => <button key={type} className={cx('failure-option', failure === type && 'selected')} onClick={() => setFailure(type)}>
            <span className={cx('failure-option-icon', failure === type && 'selected')}>{type === 'timeout' ? <Clock3 size={15}/> : <TriangleAlert size={15}/>}</span>
            <span><b>{type === 'timeout' ? 'Timeout' : `HTTP ${type}`}</b><small>{type === '429' ? 'Rate limit exceeded' : type === '503' ? 'Provider unavailable' : 'Request deadline simulation'}</small></span>
            <span className={cx('radio-dot', failure === type && 'checked')}/></button>)}</div>
        </div>}
        <label className="form-label" htmlFor="model-select">MODEL</label>
        <div className="select-wrap"><Sparkles size={15}/><select id="model-select" value={PUBLIC_DEMO ? 'public-demo' : model} onChange={event => setModel(event.target.value)}>
          {PUBLIC_DEMO ? <option value="public-demo">Browser mock · no inference</option> : snapshot?.models.map(item => <option key={item.id} value={item.id}>{item.id}</option>)}{!PUBLIC_DEMO && !snapshot?.models.length && <option>Ollama model unavailable</option>}</select><ChevronDown size={14}/></div>
        <label className="form-label prompt-label" htmlFor="prompt">YOUR PROMPT</label>
        <textarea id="prompt" value={prompt} onChange={event => setPrompt(event.target.value)} placeholder="Write a prompt for your local model…" maxLength={4096}/>
        <div className="composer-foot"><span>{prompt.length.toLocaleString()} / 4,096 characters</span><span>Max 160 output tokens</span></div>
        <div className="composer-actions"><span className="local-tag"><span className="footer-dot"/> {PUBLIC_DEMO ? 'Browser-only · no network request' : 'Local inference · no API key'}</span>
          <button className={cx('button', lab ? 'failure-button' : 'primary-button')} onClick={() => lab ? runFailure(failure) : runNormal()} disabled={sending || !prompt.trim()}>
            {sending ? <><span className="spinner"/> Routing…</> : lab ? <><Radio size={15}/> Run failure test <ArrowRight size={14}/></> : <><Send size={14}/> Send prompt <span className="shortcut">⌘ ↵</span></>}</button></div>
      </div>
      <div className="panel response-panel"><div className="response-head"><div className="panel-title"><div className={cx('section-icon', 'response-icon')}><Sparkles size={17}/></div>
          <div><h2>Response</h2><p>{result ? `Received just now · ${result.id.slice(0, 10)}` : 'Your response will appear here.'}</p></div></div>
          {result?.status === 200 && <span className="response-success"><i/> COMPLETED</span>}</div>
        {lab && result ? <div className="route-visual"><div className="route-label">PROVIDER EXECUTION TIMELINE <span>{result.attempts.length} attempts</span></div>
          <div className="route-flow">{result.attempts.map((attempt, index) => <React.Fragment key={index}><div className={cx('route-node', attempt.error ? 'route-failed' : 'route-ok')}>
            <span className="route-node-icon">{attempt.error ? <TriangleAlert size={16}/> : <Sparkles size={16}/>}</span><div><b>{attempt.provider}{attempt.simulated && <span className="sim-chip">SIMULATED</span>}</b>
              <span>{attempt.error ? `Failed · ${attempt.error}` : 'Completed successfully'}</span></div><span className="route-time">{pretty(attempt.duration_ms)} ms</span></div>
            {index < result.attempts.length - 1 && <div className="route-arrow"><span/><ArrowDownLeft size={13}/><span className="route-retry">FALLBACK</span></div>}</React.Fragment>)}
          <div className="route-final"><ShieldCheck size={15}/><span>Final outcome</span><b>{result.provider} completed the request</b><span className="status-code status-ok">200</span></div></div></div> :
          <div className={cx('response-empty', answer && 'has-answer', error && 'has-error')}>
            {!answer && !error ? <><div className="response-empty-icon"><Command size={20}/></div><b>Ready when you are</b><span>Your completion appears here with provider and usage details.</span><div className="response-empty-meta"><span><Timer size={13}/>Latency</span><span><Gauge size={13}/>Token usage</span><span><KeyRound size={13}/>Request ID</span></div></> :
              error ? <><div className="response-error-icon"><TriangleAlert size={18}/></div><b>Request could not complete</b><span>{error}</span></> :
              <div className="answer-copy">{answer}</div>}
          </div>}
        {answer && <div className="answer-box"><div className="answer-header"><b><Sparkles size={14}/> Model output</b><button className="icon-button" onClick={() => navigator.clipboard.writeText(answer).then(() => window.dispatchEvent(new CustomEvent('routing-toast', { detail: 'Response copied' })))} title="Copy response"><Blocks size={15}/></button></div><div>{answer}</div></div>}
        {result?.status === 200 && <div className="metadata-grid"><div><span>PROVIDER</span><b><span className={cx('provider-dot', result.provider || undefined)}/>{result.provider || '—'}{result.fallback && <span className="fallback-inline">fallback</span>}</b></div>
          <div><span>LATENCY</span><b><Timer size={14}/>{pretty(result.latency_ms)} ms</b></div><div><span>TOKENS</span><b><Gauge size={14}/>{result.usage?.total_tokens ?? '—'}</b></div>
          <div><span>REQUEST ID</span><b className="request-code">{result.id.slice(0, 12) || '—'}</b></div></div>}
        {chosenTeam && !PUBLIC_DEMO && <div className="response-budget"><div className="response-budget-heading"><span>TEAM DAILY BUDGET</span><b>{formatTokens(chosenTeam.remaining)} remaining</b></div>
          <div className="progress"><i className={team} style={{ width: `${percent(chosenTeam.used == null || chosenTeam.reserved == null ? null : chosenTeam.used + chosenTeam.reserved, chosenTeam.budget)}%` }}/></div>
          <small>{formatTokens(chosenTeam.used)} used of {formatTokens(chosenTeam.budget)} tokens · resets at UTC midnight</small></div>}
      </div>
    </div>
    <div className="studio-footnote"><ShieldCheck size={15}/><span>{PUBLIC_DEMO ? 'Browser-only simulation · no Redis or live quota checks' : 'Requests are authenticated, rate limited, and accounted against the selected team’s Redis-backed daily quota.'}</span>
      {!PUBLIC_DEMO && <button onClick={() => { const url = grafanaTraceUrl(''); if (url) window.open(url.split('/explore')[0], '_blank', 'noopener,noreferrer') }}>Grafana metrics <ArrowRight size={13}/></button>}</div>
  </div>
}

function Inspector({ snapshot, history, search, setSearch, expanded, setExpanded }: {
  snapshot: Snapshot | null; history: Event[]; search: string; setSearch: (value: string) => void
  expanded: string | null; setExpanded: (id: string | null) => void
}) {
  return <div className="page"><div className="welcome-row"><div><div className="eyebrow"><span className="live-dot"/>REQUEST TELEMETRY</div>
    <h1>Request inspector</h1><p className="subheading">{PUBLIC_DEMO ? 'Sanitized recorded samples and browser-only interactions.' : 'Trace real gateway requests, provider attempts, and outcomes.'}</p></div>
    <div className="inspector-total"><b>{snapshot?.summary.total || 0}</b><span>{PUBLIC_DEMO ? 'recorded samples' : 'requests today · UTC'}</span></div></div>
    <div className="panel inspector-panel"><div className="inspector-toolbar"><div><h2>Gateway activity</h2><p>{PUBLIC_DEMO ? 'Historical samples and this-session browser simulations' : 'Newest request first · refreshes every 4 seconds'}</p></div>
      <label className="search-field"><Search size={15}/><input value={search} onChange={event => setSearch(event.target.value)} placeholder="Search request, team, provider…"/></label></div>
      <div className="table-head"><span>REQUEST</span><span>TEAM</span><span>PROVIDER</span><span>STATUS</span><span>LATENCY</span><span>TIME</span></div>
      {history.length ? <div className="request-list inspector-rows">{history.map(event => <React.Fragment key={event.id}>
        <button className="table-row" onClick={() => setExpanded(expanded === event.id ? null : event.id)}>
          <span className="table-id"><span className={cx('request-icon', event.fallback ? 'request-fallback' : event.status === 200 ? 'request-success' : 'request-error')}>{event.fallback ? <RefreshCw size={13}/> : <MessageSquareText size={13}/>}</span><code>{event.id.slice(0, 13)}</code></span>
          <span className="table-team">{event.team || '—'}</span><span className={cx('table-provider', event.provider || undefined)}>{event.provider || '—'}</span>
          <span className={cx('table-status', event.status === 200 ? 'status-ok' : 'status-fail')}>{event.status}</span>
          <span className="table-latency">{pretty(event.latency_ms)} ms</span><span className="table-time">{ago(event.created)} <ChevronDown size={14}/></span>
        </button>{expanded === event.id && <div className="table-expanded"><div className="expanded-request">
          <span>MODEL</span><b>{event.model}</b><span>USAGE</span><b>{event.usage?.total_tokens ?? '—'} tokens</b><span>OUTCOME</span><b>{event.fallback ? 'Recovered through fallback' : event.error || 'Completed'}</b>
          {event.trace_id && !PUBLIC_DEMO && grafanaTraceUrl(event.trace_id) && <><span>TRACE</span><b><a className="trace-link" href={grafanaTraceUrl(event.trace_id)!} target="_blank" rel="noreferrer">{event.trace_id.slice(0, 16)} <ArrowRight size={11}/></a></b></>}</div>
          <RequestRows events={[event]} expanded={event.id} setExpanded={() => {}}/></div>}</React.Fragment>)}</div> :
        <div className="inspector-empty"><div className="empty-chart-icon"><Activity size={19}/></div><b>{snapshot?.history.length ? 'No matching requests' : 'No gateway requests yet'}</b><span>Send a prompt from the playground to inspect its timeline.</span></div>}
      <div className="table-footer"><span>Showing {history.length} of 200 retained requests</span><span>Prompts and completions are not stored</span></div></div>
  </div>
}

function Teams({ snapshot }: { snapshot: Snapshot | null }) {
  const teams = snapshot?.teams || []
  return <div className="page"><div className="welcome-row"><div><div className="eyebrow"><span className="live-dot"/>ACCESS & GOVERNANCE</div>
    <h1>Teams & limits</h1><p className="subheading">{PUBLIC_DEMO ? 'Fictional team names only; keys, budgets, and private usage are not included.' : 'Independent API credentials and resource budgets for each demo team.'}</p></div>
    <span className="local-only"><KeyRound size={14}/>{PUBLIC_DEMO ? 'Credentials hidden in public demo' : 'Local demo credentials'}</span></div>
    <div className="team-grid">{teams.map(item => <section className="panel team-card" key={item.id}>
      <div className="team-card-heading"><div className={cx('team-avatar large', item.id)}>{item.name[0]}</div><div><h2>{item.name}</h2><span>Fictional demo team · {item.id}</span></div><span className="team-active"><i/>ACTIVE</span></div>
      <div className="key-box"><div><KeyRound size={14}/><code>{PUBLIC_DEMO ? 'Not included' : item.key}</code></div><span className="key-note">{PUBLIC_DEMO ? 'Static public mode has no credentials' : 'Issued locally on first setup'}</span></div>
      <div className="team-budget-heading"><span>DAILY TOKEN BUDGET</span><b>{item.budget == null || item.used == null || item.reserved == null ? 'N/A' : `${percent(item.used + item.reserved, item.budget)}%`}</b></div>
      {!PUBLIC_DEMO && <div className="progress"><i className={item.id} style={{ width: `${percent(item.used == null || item.reserved == null ? null : item.used + item.reserved, item.budget)}%` }}/></div>}
      <div className="team-budget-values"><b>{formatTokens(item.used)} <small>used</small></b><span>{formatTokens(item.remaining)} remaining</span><span>of {formatTokens(item.budget)}</span></div>
      <div className="team-config"><div><span><Gauge size={14}/> Rate limit</span><b>{formatTokens(item.per_minute)} {item.per_minute == null ? '' : 'req / min'} {item.burst == null ? '' : <small>(burst {item.burst})</small>}</b></div>
        <div><span><TriangleAlert size={14}/> Rate rejections</span><b>{formatTokens(item.rate_rejections)}</b></div><div><span><TriangleAlert size={14}/> Budget rejections</span><b>{formatTokens(item.budget_rejections)}</b></div></div>
      <div className="team-card-footer"><span><Clock3 size={13}/>{item.reset ? `Resets ${new Date(item.reset).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', timeZone: 'UTC', timeZoneName: 'short' })}` : 'Reset time N/A'}</span><span><ShieldCheck size={13}/>{PUBLIC_DEMO ? 'Static demo · no Redis' : 'Redis enforced'}</span></div>
    </section>)}</div>
    <div className="governance-note"><div><ShieldCheck size={18}/></div><span><b>Atomic quota enforcement</b>Rate limits and token reservations are checked and updated together in Redis. Usage settles against actual model token counts after successful responses.</span></div>
  </div>
}

function AppWithToast() {
  const [relay, setRelay] = useState('')
  useEffect(() => {
    const listener: EventListener = event => {
      if (event instanceof CustomEvent && typeof event.detail === 'string') setRelay(event.detail)
    }
    window.addEventListener('routing-toast', listener)
    return () => window.removeEventListener('routing-toast', listener)
  }, [])
  return <><App/>{relay && <div className="toast"><ShieldCheck size={16}/>{relay}</div>}</>
}

createRoot(document.getElementById('root')!).render(<React.StrictMode><AppWithToast/></React.StrictMode>)
