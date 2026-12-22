import recorded from './data/public-demo.json'

type PublicInput = { model?: string; team?: string; failure?: string | null }
const fixture = recorded as any
let interactions: any[] = []
let serial = 0

export function getPublicDashboard() {
  return structuredClone({
    ...fixture.dashboard,
    history: [...interactions, ...fixture.dashboard.history].slice(0, 200),
    source: fixture.label,
    public_demo: true,
  })
}

export function getPublicMetrics() {
  const result = structuredClone(fixture.observability)
  const samples = result.distributions.latency_samples_ms as number[]
  const limits = [5, 10, 25, 50, 75, 100, 250, 500, 750, 1000, 2500, 5000, 7500, 10000]
  let cumulative = 0
  result.distributions.latency_buckets = limits.map(limit => {
    const current = samples.filter(value => value <= limit).length
    const row = { label: `≤${limit} ms`, value: current - cumulative }
    cumulative = current
    return row
  })
  result.distributions.latency_buckets.push({ label: '∞', value: samples.length - cumulative })
  result.captured_at = fixture.captured_at
  return result
}

export function findPublicTrace(query: string) {
  const value = query.trim().toLowerCase()
  const traces = fixture.traces as any[]
  const trace = traces.find(item => item.trace_id.toLowerCase() === value || item.request_id.toLowerCase() === value)
    || (!value ? traces[0] : undefined)
  if (!trace) throw new Error('No sanitized recorded trace matches that identifier.')
  return structuredClone(trace)
}

function sleep(ms: number) { return new Promise(resolve => window.setTimeout(resolve, ms)) }

export async function runPublicChat(input: PublicInput) {
  const started = performance.now()
  await sleep(18)
  serial += 1
  const failure = input.failure || null
  const event = {
    id: `public-demo-${String(serial).padStart(3, '0')}`,
    team: input.team || null,
    created: Math.floor(Date.now() / 1000),
    status: 200,
    error: null,
    model: 'Browser mock (public demo)',
    latency_ms: Math.round((performance.now() - started) * 100) / 100,
    provider: 'Browser mock',
    fallback: Boolean(failure),
    attempts: failure ? [
      { provider: 'Mock failure injection', simulated: true, error: failure === 'timeout' ? 'timeout' : `http_${failure}`, duration_ms: 1 },
      { provider: 'Browser mock recovery', simulated: true, error: null, duration_ms: Math.round((performance.now() - started) * 100) / 100 },
    ] : [{ provider: 'Browser mock', simulated: true, error: null, duration_ms: Math.round((performance.now() - started) * 100) / 100 }],
    usage: null,
    trace_id: null,
    source: 'interactive browser simulation',
  }
  interactions = [event, ...interactions].slice(0, 20)
  return {
    event,
    answer: 'Public demo mode is running a bounded browser simulation. Your prompt stayed in this browser tab; no model inference or network request was made.',
    snapshot: getPublicDashboard(),
  }
}

function nearestRank(values: number[], q: number) {
  if (!values.length) return null
  const sorted = [...values].sort((a, b) => a - b)
  return Math.round(sorted[Math.max(0, Math.ceil(sorted.length * q) - 1)] * 100) / 100
}

export async function runPublicOverload(requests: number, offeredConcurrency: number) {
  const count = Math.min(16, Math.max(1, Math.floor(requests)))
  const concurrency = Math.min(4, Math.max(1, Math.floor(offeredConcurrency)))
  const runArm = async (protectedMode: boolean) => {
    const cap = protectedMode ? Math.min(2, concurrency) : concurrency
    const mode = protectedMode ? 'protected' : 'mock_unprotected'
    let admitted = 0
    let rejected = 0
    let maxActive = 0
    const latencies: number[] = []
    for (let offset = 0; offset < count; offset += concurrency) {
      const offered = Math.min(concurrency, count - offset)
      const accepted = protectedMode ? Math.min(cap, offered) : offered
      admitted += accepted
      rejected += offered - accepted
      maxActive = Math.max(maxActive, accepted)
      const started = performance.now()
      await sleep(4)
      for (let i = 0; i < accepted; i += 1) latencies.push(Math.max(0.01, performance.now() - started))
    }
    const probeStart = performance.now()
    await sleep(4)
    const probeMs = performance.now() - probeStart
    return {
      mode, received: count, admitted, completed: admitted, rejected,
      rejection_categories: { concurrency: rejected }, capacity: cap, max_active: maxActive,
      p50_ms: nearestRank(latencies, .5), p95_ms: nearestRank(latencies, .95),
      recovery_probe_admitted: true, recovery_probe_ms: probeMs,
      latencies_ms: latencies,
    }
  }
  const start = performance.now()
  const protectedArm = await runArm(true)
  const unprotectedArm = await runArm(false)
  return {
    experiment: 'overload', simulation: 'bounded browser-only mock; no server requests or model inference',
    sample_size: count, offered_concurrency: concurrency, execution_ms: performance.now() - start,
    rejection_counts: {}, gateway_capacity: { active: null, global: null, per_team: null },
    protected: protectedArm, unprotected: unprotectedArm,
  }
}

export async function runPublicReliability(samples: number, failure: string) {
  const count = Math.min(4, Math.max(1, Math.floor(samples)))
  const measure = async (fallbackEnabled: boolean) => {
    const latencies: number[] = []
    for (let i = 0; i < count; i += 1) {
      const started = performance.now()
      await sleep(failure === 'timeout' ? 8 : 3)
      if (fallbackEnabled) await sleep(3)
      latencies.push(performance.now() - started)
    }
    const successes = fallbackEnabled ? count : 0
    return {
      fallback_enabled: fallbackEnabled, samples: count,
      successes, failures: count - successes, recoveries: successes,
      success_rate: successes / count,
      p50_ms: nearestRank(latencies, .5), p95_ms: nearestRank(latencies, .95), latencies_ms: latencies,
    }
  }
  const started = performance.now()
  const fallback_enabled = await measure(true)
  const fallback_disabled = await measure(false)
  return {
    experiment: 'reliability', simulation: 'bounded browser-only mock providers; no server requests or model inference',
    failure, sample_size_per_arm: count, execution_ms: performance.now() - started,
    fallback_enabled, fallback_disabled,
  }
}

export const publicFixtureMetadata = { label: fixture.label, captured_at: fixture.captured_at, source: fixture.source, traces: fixture.traces }
