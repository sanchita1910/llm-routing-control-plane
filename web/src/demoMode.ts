export const PUBLIC_DEMO = __ROUTING_PUBLIC_MODE__
export const GRAFANA_URL = __ROUTING_GRAFANA_URL__

export function grafanaTraceUrl(traceId: string) {
  if (PUBLIC_DEMO || !GRAFANA_URL) return null
  const panes = {
    routing: {
      datasource: 'routing-tempo',
      queries: [{ refId: 'A', queryType: 'traceql', query: `{ trace:id = "${traceId}" }` }],
      range: { from: 'now-1h', to: 'now' },
    },
  }
  return `${GRAFANA_URL}/explore?schemaVersion=1&panes=${encodeURIComponent(JSON.stringify(panes))}&orgId=1`
}
