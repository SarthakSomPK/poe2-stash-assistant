// npm run test:upstream: POE2_HTC's own engine and optimizer tests, run against the vendored copy.
// Their UI tests (React, jsdom) are not run: we don't ship that UI.
import { defineConfig } from 'vitest/config';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const vendor = fileURLToPath(new URL('../vendor/poe2htc', import.meta.url));
const shipped = JSON.parse(readFileSync(path.join(vendor, 'data/shipped-patch.json'), 'utf8')).patch;
// Upstream's tests open their fixtures relative to the working directory (their repo root).
process.chdir(vendor);

export default defineConfig({
  root: vendor,
  test: {
    include: ['packages/engine/**/*.test.ts', 'packages/optimizer/**/*.test.ts'],
    exclude: ['**/node_modules/**'],
    environment: 'node',
    globals: true,
    testTimeout: 30000,
  },
  resolve: {
    alias: {
      '@': path.join(vendor, 'src'),
      '@shipped': path.join(vendor, 'data/patches', shipped),
    },
  },
});
