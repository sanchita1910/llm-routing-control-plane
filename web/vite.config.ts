import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'ROUTING_')
  const publicDemo = mode === 'public'
  return {
    plugins: [react(), tailwindcss()],
    define: {
      __ROUTING_PUBLIC_MODE__: JSON.stringify(publicDemo),
      __ROUTING_GRAFANA_URL__: JSON.stringify(publicDemo ? '' : env.ROUTING_GRAFANA_URL || ''),
    },
    build: { sourcemap: false, outDir: publicDemo ? 'dist-public' : 'dist' },
    ...(publicDemo ? {} : {
      server: {
        host: '127.0.0.1',
        proxy: {
          '/api': {
            target: 'http://127.0.0.1:28000',
            changeOrigin: true,
            configure(proxy) {
              proxy.on('proxyReq', (outgoing, request) => {
                if (request.headers.origin === `http://${request.headers.host}`) {
                  outgoing.setHeader('origin', 'http://127.0.0.1:28000')
                }
              })
            },
          },
        },
      },
    }),
  }
})
