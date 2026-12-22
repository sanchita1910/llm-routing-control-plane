import React, { useCallback, useEffect, useState } from 'react'
import {
  Activity, AlertTriangle, ArrowRight, BarChart3, Clock3, Database,
  GitBranch, Gauge, RefreshCw, ScanSearch, ShieldAlert, ShieldCheck, Timer,
} from 'lucide-react'
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { PUBLIC_DEMO, grafanaTraceUrl } from './demoMode'
import { getPublicMetrics, findPublicTrace, runPublicOverload, runPublicReliability } from './publicDemo'
import './observability-dashboard.css'

type Tab = 'Live Metrics' | 'Trace Explorer' | 'Overload Lab' | 'Reliability Experiments'
type TraceSpan = { name: string; duration_ms: number; offset_ms: number; status: string; attributes: Record<string, string | number | boolean | null> }
type TraceData = { request_id: string | null; trace_id: string; provider_outcome: string | null; fallback: boolean | null; attempts: any[]; spans: TraceSpan[]; tempo_url?: string; simulated?: boolean; sanitized?: boolean }
const tabs: { label: Tab; icon: React.ComponentType<any> }[] = [
  { label: 'Live Metrics', icon: Activity }, { label: 'Trace Explorer', icon: ScanSearch },
  { label: 'Overload Lab', icon: ShieldAlert }, { label: 'Reliability Experiments', icon: GitBranch },
]
const n = (value: any, decimals = 1) => value == null || !Number.isFinite(Number(value)) ? 'N/A' : Number(value).toLocaleString(undefined, { maximumFractionDigits: decimals })
const ms = (value: any) => value == null || !Number.isFinite(Number(value)) ? 'N/A' : `${n(value, 2)} ms`
const pct = (value: any) => value == null || !Number.isFinite(Number(value)) ? 'N/A' : `${n(Number(value) * 100, 2)}%`
const rows = (items: any[] | undefined) => (items || []).map(item => ({ ...item, value: Number.isFinite(Number(item.value)) ? Number(item.value) : null }))

export function ObservabilityLab() {
  const [tab, setTab] = useState<Tab>('Live Metrics')
  const [selectedWindow, setWindow] = useState(PUBLIC_DEMO ? 'recorded-sample' : '15m')
  const [metrics, setMetrics] = useState<any>(null)
  const [metricsError, setMetricsError] = useState('')
  const [metricsLoading, setMetricsLoading] = useState(false)
  const [status, setStatus] = useState<any>(null)
  const [traceQuery, setTraceQuery] = useState('')
  const [trace, setTrace] = useState<TraceData | null>(null)
  const [traceBusy, setTraceBusy] = useState(false)
  const [traceError, setTraceError] = useState('')
  const [requests, setRequests] = useState(16)
  const [concurrency, setConcurrency] = useState(4)
  const [overload, setOverload] = useState<any>(null)
  const [overloadBusy, setOverloadBusy] = useState(false)
  const [failure, setFailure] = useState<'429' | '503' | 'timeout'>('503')
  const [samples, setSamples] = useState(4)
  const [reliability, setReliability] = useState<any>(null)
  const [reliabilityBusy, setReliabilityBusy] = useState(false)
  const [labError, setLabError] = useState('')

  const loadMetrics = useCallback(async (range = selectedWindow) => {
    setMetricsLoading(true); setMetricsError('')
    try {
      if (PUBLIC_DEMO) { setMetrics(getPublicMetrics()); return }
      const response = await fetch(`/api/demo/observability?window=${encodeURIComponent(range)}`)
      const data = await response.json()
      if (!response.ok || !data.available) throw new Error(data.error?.message || 'Prometheus metrics are unavailable.')
      setMetrics(data)
    } catch (error) {
      setMetrics(null); setMetricsError(error instanceof Error ? error.message : 'Metrics are unavailable.')
    } finally { setMetricsLoading(false) }
  }, [selectedWindow])

  const loadStatus = useCallback(async () => {
    if (PUBLIC_DEMO) { setStatus(null); return }
    try {
      const response = await fetch('/api/demo/labs/status')
      if (!response.ok) throw new Error()
      setStatus(await response.json())
    } catch { setStatus(null) }
  }, [])

  useEffect(() => {
    void loadMetrics(); void loadStatus()
    if (PUBLIC_DEMO) return
    const timer = window.setInterval(() => { void loadMetrics(); void loadStatus() }, 15_000)
    return () => window.clearInterval(timer)
  }, [loadMetrics, loadStatus])

  const searchTrace = async (query = traceQuery) => {
    setTraceBusy(true); setTraceError(''); setTrace(null)
    try {
      if (PUBLIC_DEMO) { setTrace(findPublicTrace(query) as TraceData); return }
      const normalized = query.trim()
      if (!normalized) throw new Error('Enter a request ID or trace ID.')
      for (let attempt = 0; attempt < 20; attempt += 1) {
        const response = await fetch(`/api/demo/traces/${encodeURIComponent(normalized)}`)
        const json = await response.json()
        if (response.ok) { setTrace(json); return }
        if (json.error?.code !== 'trace_not_ready' || attempt === 19) throw new Error(json.error?.message || 'Trace lookup failed.')
        await new Promise(resolve => window.setTimeout(resolve, 250))
      }
    } catch (error) { setTraceError(error instanceof Error ? error.message : 'Trace lookup failed.') }
    finally { setTraceBusy(false) }
  }

  const runOverload = async () => {
    setOverloadBusy(true); setLabError(''); setOverload(null)
    try {
      if (PUBLIC_DEMO) { setOverload(await runPublicOverload(requests, concurrency)); return }
      const response = await fetch('/api/demo/labs/overload', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ requests, concurrency }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error?.message || 'Overload experiment failed.')
      setOverload(data); void loadMetrics(); void loadStatus()
    } catch (error) { setLabError(error instanceof Error ? error.message : 'Overload experiment failed.') }
    finally { setOverloadBusy(false) }
  }

  const runReliability = async () => {
    setReliabilityBusy(true); setLabError(''); setReliability(null)
    try {
      if (PUBLIC_DEMO) { setReliability(await runPublicReliability(samples, failure)); return }
      const response = await fetch('/api/demo/labs/reliability', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ samples, failure }) })
      const data = await response.json()
      if (!response.ok) throw new Error(data.error?.message || 'Reliability experiment failed.')
      setReliability(data); void loadMetrics()
    } catch (error) { setLabError(error instanceof Error ? error.message : 'Reliability experiment failed.') }
    finally { setReliabilityBusy(false) }
  }

  const sampleActive = metrics?.golden_signals?.active_requests
  const capacityText = PUBLIC_DEMO ? 'Historical active capacity: N/A' : `${n(sampleActive, 0)} / ${n(metrics?.capacity?.limit_global, 0)} active`
  const series = metrics?.series || {}
  const latencyBins = metrics?.distributions?.latency_buckets || []
  const statusBins = rows(metrics?.distributions?.status_codes)
  const rejections = rows(metrics?.rejections)
  const latencyProviderData = (metrics?.providers || []).map((item: any) => ({ name: item.provider, attempts: item.attempts, p95_ms: item.p95_ms, availability: item.availability, error_rate: item.error_rate }))

  return <div className="page observability-dashboard">
    <div className="welcome-row"><div><div className="eyebrow"><span className="live-dot"/>{PUBLIC_DEMO ? 'HISTORICAL DATA · BROWSER SIMULATIONS' : 'PROMETHEUS · OPENTELEMETRY · TEMPO'}</div>
      <h1>Observability lab</h1><p className="subheading">{PUBLIC_DEMO ? 'Sanitized benchmark measurements with bounded browser-only experiments.' : 'Four golden signals and execution traces from the local gateway stack.'}</p></div>
      <div className="capacity-pill"><span className="footer-dot"/>{capacityText}</div></div>
    <div className="obs-tabs" role="tablist" aria-label="Observability sections">{tabs.map(({ label, icon: Icon }) => <button key={label} role="tab" aria-selected={tab === label} className={tab === label ? 'selected' : ''} onClick={() => setTab(label)}><Icon size={15}/>{label}</button>)}</div>
    {labError && <div className="alert"><AlertTriangle size={16}/><span>{labError}</span><button onClick={() => setLabError('')}>Dismiss</button></div>}

    {tab === 'Live Metrics' && <section className="obs-tab-content" role="tabpanel" aria-label="Live Metrics">
      <div className="obs-source-row"><div><b>{PUBLIC_DEMO ? 'Sanitized historical benchmark' : metrics?.source || 'Waiting for Prometheus'}</b><span>{PUBLIC_DEMO ? `Captured ${metrics?.captured_at || 'recorded run'} · no local identifiers or private telemetry` : `Refreshes every 15 seconds · source window ${selectedWindow}`}</span></div>
        <label className="obs-window">{PUBLIC_DEMO ? 'Data period' : 'Time range'}<select aria-label="Observability time range" value={selectedWindow} disabled={PUBLIC_DEMO || metricsLoading} onChange={event => { setWindow(event.target.value) }}>
          {PUBLIC_DEMO ? <option value="recorded-sample">Recorded sample (n=20)</option> : <>{['5m','15m','1h','6h','24h'].map(value => <option key={value} value={value}>{value}</option>)}</>}
        </select></label><button className="button secondary obs-refresh" onClick={() => void loadMetrics()} disabled={metricsLoading}><RefreshCw size={14}/>{metricsLoading ? 'Refreshing' : 'Refresh'}</button></div>
      {metricsError && <div className="obs-inline-error">{metricsError}</div>}
      <div className="obs-source-note">{PUBLIC_DEMO ? 'Recorded values are historical measurements. Request rate, active capacity, process metrics, token counts, Redis timing, and Collector counters were not part of this capture and are N/A.' : 'Live gateway values come from Prometheus. Missing scrapes and unobserved series are N/A. Percentiles use Prometheus histogram buckets and are approximate.'}</div>
      <div className="obs-golden-grid">
        <MetricTile title="Latency · avg" value={ms(metrics?.golden_signals?.latency_avg_ms)} detail={`p50 ${ms(metrics?.golden_signals?.latency_p50_ms)} · p95 ${ms(metrics?.golden_signals?.latency_p95_ms)} · p99 ${ms(metrics?.golden_signals?.latency_p99_ms)}`} icon={<Timer size={16}/>} />
        <MetricTile title="Traffic · throughput" value={metrics?.golden_signals?.traffic_rps == null ? 'N/A' : `${n(metrics.golden_signals.traffic_rps, 3)} req/s`} detail={`${n(metrics?.golden_signals?.requests_in_window, 0)} requests in window`} icon={<Activity size={16}/>} />
        <MetricTile title="Errors · rate" value={pct(metrics?.golden_signals?.error_rate)} detail={`Fallback recoveries ${n(metrics?.fallback?.recoveries, 0)} · recovery rate ${pct(metrics?.fallback?.recovery_rate)}`} icon={<AlertTriangle size={16}/>} />
        <MetricTile title="Saturation · active" value={metrics?.golden_signals?.active_requests == null ? 'N/A' : `${n(metrics.golden_signals.active_requests,0)} / ${n(metrics.capacity.limit_global,0)}`} detail={`Gateway capacity ${pct(metrics?.golden_signals?.saturation_ratio)}`} icon={<Gauge size={16}/>} />
      </div>
      <div className="obs-chart-grid">
        <ChartCard title="Request throughput" subtitle={PUBLIC_DEMO ? 'Time series were not captured' : `Requests per second · ${selectedWindow}`}><SeriesChart data={series.traffic} color="#8f78e4" valueLabel="req/s"/></ChartCard>
        <ChartCard title="Latency trend" subtitle={PUBLIC_DEMO ? 'Captured sample distribution shown below' : `p95 gateway latency · ${selectedWindow}`}><SeriesChart data={series.latency_p95} color="#56a588" valueLabel="ms"/></ChartCard>
      </div>
      <div className="obs-chart-grid">
        <ChartCard title="Latency distribution" subtitle="Actual gateway request histogram; bucket counts in selected window"><BucketChart data={latencyBins} labelKey="label"/></ChartCard>
        <ChartCard title="Request status distribution" subtitle={PUBLIC_DEMO ? 'Sanitized benchmark samples' : `Request responses · ${selectedWindow}`}><BucketChart data={statusBins} labelKey="status"/></ChartCard>
      </div>
      <section className="panel obs-metric-panel"><PanelHeading icon={<BarChart3 size={15}/>} title="Provider performance" subtitle="Attempts and outcome ratios use bounded provider labels."/>
        {latencyProviderData.length ? <div className="provider-metrics-table"><div className="provider-metrics-head"><span>PROVIDER</span><span>ATTEMPTS</span><span>AVAILABILITY</span><span>ERROR RATE</span><span>P95 ATTEMPT</span></div>{latencyProviderData.map((provider: any) => <div className="provider-metrics-row" key={provider.name}><b>{provider.name}{provider.name === 'mock' && <small>SIMULATED</small>}</b><span>{n(provider.attempts,0)}</span><span>{pct(provider.availability)}</span><span>{pct(provider.error_rate)}</span><span>{ms(provider.p95_ms)}</span></div>)}</div> : <MetricNA text="No provider attempts were scraped in this window."/>}
      </section>
      <div className="obs-detail-grid">
        <section className="panel obs-metric-panel"><PanelHeading icon={<GitBranch size={15}/>} title="Fallback routing" subtitle="Attempt and successful recovery counters."/><MetricRow label="Fallback attempts" value={n(metrics?.fallback?.attempts,0)}/><MetricRow label="Successful recoveries" value={n(metrics?.fallback?.recoveries,0)}/><MetricRow label="Recovery rate" value={pct(metrics?.fallback?.recovery_rate)}/></section>
        <section className="panel obs-metric-panel"><PanelHeading icon={<Gauge size={15}/>} title="Token usage and inference" subtitle="Ollama-reported token counts and timing fields."/><MetricRow label="Input tokens" value={n(metrics?.tokens?.input,0)}/><MetricRow label="Output tokens" value={n(metrics?.tokens?.output,0)}/><MetricRow label="Inference tokens / second" value={metrics?.tokens?.inference_tokens_per_second == null ? 'N/A' : `${n(metrics.tokens.inference_tokens_per_second,2)} tok/s`}/><MetricRow label="Model loading" value={ms(metrics?.durations?.model_load_ms)}/><MetricRow label="Prompt evaluation" value={ms(metrics?.durations?.prompt_eval_ms)}/><MetricRow label="Generation" value={ms(metrics?.durations?.generation_ms)}/></section>
        <section className="panel obs-metric-panel"><PanelHeading icon={<Clock3 size={15}/>} title="Request duration breakdown" subtitle="Separate averages; provider attempts are nested within a request."/><MetricRow label="Gateway outside provider attempts" value={ms(metrics?.durations?.gateway_overhead_ms)}/>{Object.entries(metrics?.durations?.quota_operations_ms || {}).map(([key, value]) => <MetricRow key={key} label={`Redis quota ${key}`} value={ms(value)}/>) }<div className="obs-mini-caption">Gateway overhead includes quota and framework work; the measurements are not additive span durations.</div></section>
        <section className="panel obs-metric-panel"><PanelHeading icon={<ShieldAlert size={15}/>} title="Rejections" subtitle={`Observed in ${selectedWindow} window.`}/>{rejections.length ? <BucketChart data={rejections} labelKey="reason" horizontal/> : <MetricNA text="No rejection samples in this window."/>}</section>
        <section className="panel obs-metric-panel"><PanelHeading icon={<Gauge size={15}/>} title="Inference capacity" subtitle="Current process gauges; no team IDs are Prometheus labels."/><MetricRow label="Global active / limit" value={`${n(metrics?.capacity?.active_global,0)} / ${n(metrics?.capacity?.limit_global,0)}`}/><MetricRow label="Per-team limit" value={n(metrics?.capacity?.limit_per_team,0)}/>{Object.entries(metrics?.capacity?.active_by_team || {}).map(([key, value]) => <MetricRow key={key} label={`${key} active / per-team limit`} value={`${n(value,0)} / ${n(metrics?.capacity?.limit_per_team,0)}`}/>)}</section>
        <section className="panel obs-metric-panel"><PanelHeading icon={<Activity size={15}/>} title="Gateway process" subtitle="Prometheus process collector; N/A when unavailable."/><MetricRow label="CPU" value={metrics?.process?.cpu_cores == null ? 'N/A' : `${n(metrics.process.cpu_cores,3)} cores`}/><MetricRow label="Resident memory" value={metrics?.process?.memory_bytes == null ? 'N/A' : `${n(metrics.process.memory_bytes / 1048576,1)} MiB`}/><MetricRow label="Uptime" value={metrics?.process?.uptime_seconds == null ? 'N/A' : `${n(metrics.process.uptime_seconds / 3600,1)} hours`}/></section>
        <section className="panel obs-metric-panel"><PanelHeading icon={<Database size={15}/>} title="OpenTelemetry and traces" subtitle="Collector counters are sourced from its Prometheus scrape."/><MetricRow label="Tracing enabled" value={metrics?.telemetry?.tracing_enabled == null ? 'N/A' : metrics.telemetry.tracing_enabled ? 'Yes' : 'No'}/><MetricRow label="Collector spans exported" value={n(metrics?.telemetry?.collector_exported_spans,0)}/><MetricRow label="Collector export failures" value={n(metrics?.telemetry?.collector_failed_spans,0)}/><MetricRow label="Tempo spans ingested" value={n(metrics?.telemetry?.tempo_spans_ingested,0)}/><MetricRow label="Tempo query service" value={metrics?.telemetry?.tempo_ready == null ? 'N/A' : metrics.telemetry.tempo_ready ? 'Ready' : 'Unavailable'}/></section>
      </div>
      {!PUBLIC_DEMO && metrics && <div className="obs-definitions">Sampling: {metrics.definitions?.window} Percentiles: {metrics.definitions?.percentiles} Availability: {metrics.definitions?.availability}</div>}
    </section>}

    {tab === 'Trace Explorer' && <section className="panel obs-tab-content observability-card" role="tabpanel" aria-label="Trace Explorer">
      <div className="obs-heading"><PanelHeading icon={<ScanSearch size={15}/>} title="Trace explorer" subtitle={PUBLIC_DEMO ? 'Browse sanitized, recorded spans. Raw IDs and identifying attributes were removed.' : 'Search a retained request ID or 32-character trace ID in Tempo.'}/>
        {!PUBLIC_DEMO && <a className="text-link" href={grafanaTraceUrl('')?.split('/explore')[0]} target="_blank" rel="noreferrer">Open Grafana <ArrowRight size={13}/></a>}
      </div>
      <form className="trace-search" onSubmit={event => { event.preventDefault(); void searchTrace() }}><label className="search-field"><ScanSearch size={15}/><input aria-label="Request or trace ID" value={traceQuery} onChange={event => setTraceQuery(event.target.value)} placeholder={PUBLIC_DEMO ? 'Choose a sanitized recorded trace below' : 'Paste request ID or 32-character trace ID'}/></label><button className="button primary-button" disabled={traceBusy}>{traceBusy ? 'Loading…' : PUBLIC_DEMO ? 'Load recorded trace' : 'Find trace'}</button></form>
      {PUBLIC_DEMO && <button className="recorded-trace-choice" onClick={() => { void searchTrace('') }}>Load sanitized recorded trace</button>}
      {traceError && <div className="obs-inline-error">{traceError}</div>}
      {trace && <TraceView trace={trace}/>}
      {!trace && !traceError && <MetricNA text={PUBLIC_DEMO ? 'Recorded trace attributes are sanitized and never contact a telemetry service.' : 'Traces appear after the Collector exports them to Tempo.'}/>}
    </section>}

    {tab === 'Overload Lab' && <section className="panel obs-tab-content observability-card" role="tabpanel" aria-label="Overload Lab">
      <div className="obs-heading"><PanelHeading icon={<ShieldAlert size={15}/>} title="Bounded overload experiment" subtitle="Compare admission control against a mock-only control arm."/><span className="sim-chip">NO OLLAMA INFERENCE</span></div>
      <div className="lab-controls"><label>Requests <b>{requests}</b><input aria-label="Overload request count" type="range" min="1" max={PUBLIC_DEMO ? 16 : 48} value={requests} onChange={event => setRequests(Number(event.target.value))}/></label><label>Offered concurrency <b>{concurrency}</b><input aria-label="Offered concurrency" type="range" min="1" max={PUBLIC_DEMO ? 4 : 12} value={concurrency} onChange={event => setConcurrency(Number(event.target.value))}/></label><button className="button primary-button" onClick={runOverload} disabled={overloadBusy}>{overloadBusy ? 'Running…' : 'Run bounded experiment'}</button></div>
      <div className="guardrail-note"><ShieldCheck size={15}/><span>{PUBLIC_DEMO ? 'Client-side only: maximum 16 operations and concurrency 4. No Vercel function, API, local service, or model is contacted.' : 'The local service is bounded to 48 operations and concurrency 12. Its mock control arm never uses Ollama.'}</span><b>{PUBLIC_DEMO ? 'Historical capacity: N/A' : capacityText}</b></div>
      {overload && <ExperimentResult result={overload} kind="overload"/>}
    </section>}

    {tab === 'Reliability Experiments' && <section className="panel obs-tab-content observability-card" role="tabpanel" aria-label="Reliability Experiments">
      <div className="obs-heading"><PanelHeading icon={<GitBranch size={15}/>} title="Fallback reliability" subtitle="Matched simulated failure trials with fallback enabled and disabled."/><span className="sim-chip">SIMULATED FAILURES</span></div>
      <div className="lab-controls reliability-controls"><label>Injected failure<select aria-label="Injected failure" value={failure} onChange={event => setFailure(event.target.value as any)}><option value="429">HTTP 429</option><option value="503">HTTP 503</option><option value="timeout">Timeout</option></select></label><label>Samples per arm <b>{samples}</b><input aria-label="Samples per reliability arm" type="range" min="1" max={PUBLIC_DEMO ? 4 : 8} value={samples} onChange={event => setSamples(Number(event.target.value))}/></label><button className="button primary-button" onClick={runReliability} disabled={reliabilityBusy}>{reliabilityBusy ? 'Measuring…' : 'Compare reliability'}</button></div>
      <div className="guardrail-note"><AlertTriangle size={15}/><span>{PUBLIC_DEMO ? 'Browser-only simulation; maximum 4 samples per arm. Results are labeled simulated and are separate from historical and live metrics.' : 'Deterministic provider failures are simulated locally; no real provider is intentionally failed.'}</span></div>
      {reliability && <ExperimentResult result={reliability} kind="reliability"/>}
    </section>}
  </div>
}

function MetricTile({ title, value, detail, icon }: { title: string; value: string; detail: string; icon: React.ReactNode }) {
  return <article className="panel obs-metric-tile"><div className="obs-tile-icon">{icon}</div><span>{title}</span><b>{value}</b><small>{detail}</small></article>
}
function PanelHeading({ icon, title, subtitle }: { icon: React.ReactNode; title: string; subtitle: string }) {
  return <div className="obs-panel-heading"><div className="obs-section-icon">{icon}</div><div><h2>{title}</h2><p>{subtitle}</p></div></div>
}
function MetricRow({ label, value }: { label: string; value: string }) { return <div className="obs-metric-row"><span>{label}</span><b>{value}</b></div> }
function MetricNA({ text }: { text: string }) { return <div className="obs-na"><span>—</span>{text}</div> }
function ChartCard({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  return <section className="panel obs-chart-card"><div className="obs-chart-heading"><div><h2>{title}</h2><p>{subtitle}</p></div></div>{children}</section>
}
function SeriesChart({ data, color, valueLabel }: { data: any[]; color: string; valueLabel: string }) {
  if (!data?.length) return <MetricNA text="No time series was captured for this range."/>
  return <div className="obs-chart"><ResponsiveContainer width="100%" height="100%"><LineChart data={data} margin={{ top: 10, right: 12, left: -18, bottom: 0 }}><CartesianGrid vertical={false} stroke="#eceaf2" strokeDasharray="3 4"/><XAxis dataKey="time" tickFormatter={value => new Date(value).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })} tickLine={false} axisLine={false} tick={{ fill:'#93909f',fontSize:9 }}/><YAxis tickLine={false} axisLine={false} tick={{ fill:'#93909f',fontSize:9 }}/><Tooltip labelFormatter={value => new Date(Number(value)).toLocaleString()} formatter={value => [`${n(value,2)} ${valueLabel}`, valueLabel]}/><Line type="monotone" dataKey="value" stroke={color} strokeWidth={2} dot={false} connectNulls={false}/></LineChart></ResponsiveContainer></div>
}
function BucketChart({ data, labelKey, horizontal = false }: { data: any[]; labelKey: string; horizontal?: boolean }) {
  if (!data?.length) return <MetricNA text="No samples in the selected period."/>
  const Component: any = horizontal ? BarChart : BarChart
  return <div className="obs-chart obs-bucket-chart"><ResponsiveContainer width="100%" height="100%"><Component data={data} layout={horizontal ? 'vertical' : 'horizontal'} margin={{ top: 8, right: 10, left: horizontal ? 14 : -18, bottom: 0 }}><CartesianGrid horizontal={!horizontal} vertical={horizontal} stroke="#eceaf2" strokeDasharray="3 4"/><XAxis type={horizontal ? 'number' : 'category'} dataKey={horizontal ? undefined : labelKey} tickLine={false} axisLine={false} tick={{ fill:'#93909f',fontSize:8 }} hide={false}/><YAxis type={horizontal ? 'category' : 'number'} dataKey={horizontal ? labelKey : undefined} tickLine={false} axisLine={false} tick={{ fill:'#93909f',fontSize:8 }} width={horizontal ? 95 : 35}/><Tooltip formatter={value => [n(value,0),'requests']}/><Bar dataKey="value" fill="#927be4" radius={[3,3,0,0]}/></Component></ResponsiveContainer></div>
}
function TraceView({ trace }: { trace: TraceData }) {
  const max = Math.max(1, ...trace.spans.map(span => span.offset_ms + span.duration_ms))
  const tempoUrl = !PUBLIC_DEMO && trace.trace_id ? grafanaTraceUrl(trace.trace_id) : null
  return <div className="trace-result"><div className="trace-result-head"><div><span>{trace.sanitized ? 'SANITIZED RECORDED TRACE' : 'TRACE'}</span><code>{trace.sanitized ? 'Identifiers redacted' : trace.trace_id}</code></div>{tempoUrl && <a className="button secondary" href={tempoUrl} target="_blank" rel="noreferrer">View in Tempo <ArrowRight size={13}/></a>}</div>
    <div className="trace-outcome"><b>{trace.provider_outcome || 'Recorded execution'}</b>{trace.sanitized && <span className="sim-chip">HISTORICAL · SANITIZED</span>}</div>
    {trace.attempts?.length > 0 && <div className="attempt-chips">{trace.attempts.map((attempt, index) => <span key={index} className={attempt.error ? 'attempt-failed' : 'attempt-ok'}>{attempt.provider}{attempt.simulated && ' · simulated'}{attempt.error ? ` · ${attempt.error}` : ' · success'} · {n(attempt.duration_ms,2)} ms</span>)}</div>}
    <div className="trace-waterfall-head"><span>SPAN / OPERATION</span><span>EXECUTION WATERFALL</span><span>DURATION</span></div>{trace.spans.map((span, index) => <div className="trace-span-row" key={`${span.name}-${index}`}><div className="trace-span-name"><b>{span.name}</b><small>{String(span.attributes?.['routing.provider'] || span.attributes?.['db.operation.name'] || span.attributes?.['http.route'] || 'instrumented operation')}</small></div><div className="waterfall-track"><i className={span.status.toUpperCase().includes('ERROR') ? 'waterfall-error' : ''} style={{ left: `${Math.min(96, span.offset_ms / max * 96)}%`, width: `${Math.max(2, span.duration_ms / max * 96)}%` }}/></div><span className="trace-span-time">{n(span.duration_ms,2)} ms</span></div>)}
    <div className="obs-mini-caption">Span durations are nested and can overlap. Do not sum them to estimate request wall time.</div>
  </div>
}
function ExperimentResult({ result, kind }: { result: any; kind: 'overload' | 'reliability' }) {
  const arms = kind === 'overload' ? [result.protected, result.unprotected] : [result.fallback_enabled, result.fallback_disabled]
  return <><div className="experiment-meta"><span>{kind === 'overload' ? 'Operations' : 'Failure'} <b>{kind === 'overload' ? result.sample_size : `${result.failure} · simulated`}</b></span><span>Execution <b>{n(result.execution_ms,2)} ms</b></span><span className="sim-chip">{result.simulation}</span></div><div className="experiment-grid">{arms.map((arm: any, index: number) => <article className="experiment-arm" key={index}><div className="experiment-arm-title"><b>{kind === 'overload' ? index === 0 ? 'Protected admission' : 'Bounded mock control' : arm.fallback_enabled ? 'Fallback enabled' : 'Fallback disabled'}</b><span>{kind === 'overload' ? `${arm.mode} · cap ${n(arm.capacity,0)}` : 'Mock provider comparison'}</span></div><div className="arm-stats">{kind === 'overload' ? <><div><small>RECEIVED</small><b>{n(arm.received,0)}</b></div><div><small>ADMITTED</small><b>{n(arm.admitted,0)}</b></div><div><small>COMPLETED</small><b>{n(arm.completed,0)}</b></div><div><small>REJECTED</small><b>{n(arm.rejected,0)}</b></div></> : <><div><small>SUCCESS RATE</small><b>{pct(arm.success_rate)}</b></div><div><small>FAILURES</small><b>{n(arm.failures,0)}</b></div><div><small>RECOVERIES</small><b>{n(arm.recoveries,0)}</b></div><div><small>SAMPLE SIZE</small><b>{n(arm.samples,0)}</b></div></>}</div><div className="arm-detail">{kind === 'overload' ? <><span>Active peak <b>{n(arm.max_active,0)} / {n(arm.capacity,0)}</b></span><span>p50 <b>{ms(arm.p50_ms)}</b></span><span>p95 <b>{ms(arm.p95_ms)}</b></span><span>Recovery <b>{ms(arm.recovery_probe_ms)}</b></span></> : <><span>p50 <b>{ms(arm.p50_ms)}</b></span><span>p95 <b>{ms(arm.p95_ms)}</b></span></>}</div></article>)}</div></>
}
