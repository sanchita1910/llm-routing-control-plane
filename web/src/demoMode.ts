export const PUBLIC_DEMO = __NEXUS_PUBLIC_MODE__
export const GRAFANA_URL = __NEXUS_GRAFANA_URL__

export function grafanaTraceUrl(traceId: string) {
  if (PUBLIC_DEMO || !GRAFANA_URL) return null
  const panes = {
    nexus: {
      datasource: 'nexus-tempo',
      queries: [{ refId: 'A', queryType: 'traceql', query: `{ trace:id = "${traceId}" }` }],
      range: { from: 'now-1h', to: 'now' },
    },
  }
  return `${GRAFANA_URL}/explore?schemaVersion=1&panes=${encodeURIComponent(JSON.stringify(panes))}&orgId=1`
}
