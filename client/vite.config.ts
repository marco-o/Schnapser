import react from '@vitejs/plugin-react';
import {execSync} from 'node:child_process';
import {defineConfig} from 'vite';

// The version shown in the lobby's corner: SCHNAPS_VERSION when set (the
// Docker build passes it, having no .git), else `git describe --tags`.
function version(): string {
  const set = process.env['SCHNAPS_VERSION'];
  if (set) return set;
  try {
    return execSync('git describe --tags --always --dirty', {stdio: ['ignore', 'pipe', 'ignore']})
      .toString()
      .trim();
  } catch {
    return 'dev';
  }
}

// `npm run dev` sends API and WebSocket requests to the site's server.
const SERVER = process.env['SCHNAPS_WEB_SERVER'] ?? 'http://127.0.0.1:8000';

export default defineConfig({
  plugins: [react()],
  define: {__APP_VERSION__: JSON.stringify(version())},
  server: {
    proxy: {
      '/api': {target: SERVER},
      '/ws': {target: SERVER.replace(/^http/, 'ws'), ws: true},
    },
  },
});
