export type Attempt = { provider: string; simulated: boolean; error: string | null; duration_ms: number }
export type Event = {
  id: string; team: string | null; created: number; status: number; error: string | null
  model: string; latency_ms: number; provider: string | null; fallback: boolean
  attempts: Attempt[]; usage: { prompt_tokens: number; completion_tokens: number; total_tokens: number } | null
  trace_id?: string | null; source?: string
}
export type Team = {
  id: string; name: string; key: string; budget: number | null; used: number | null; reserved: number | null
  remaining: number | null; reset: string | null; burst: number | null; per_minute: number | null
  rate_rejections: number | null; budget_rejections: number | null
}
export type Snapshot = {
  summary: {
    total: number; success_rate: number | null; fallbacks: number; average_latency_ms: number | null
    distribution: Record<string, number>; latency_buckets: { label: string; count: number }[]
  }
  providers: { name: string; available: boolean; simulated: boolean }[]
  teams: Team[]; models: { id: string }[]; history: Event[]; source?: string; public_demo?: boolean
}
