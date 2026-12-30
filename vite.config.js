import { cpSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('.', import.meta.url));

function copyGameAssets() {
  return {
    name: 'copy-game-assets',
    apply: 'build',
    closeBundle() {
      const source = resolve(root, 'assets');
      const target = resolve(root, 'dist', 'assets');
      if (existsSync(source)) {
        cpSync(source, target, { recursive: true, dereference: true });
      }
    },
  };
}

export default {
  publicDir: false,
  plugins: [copyGameAssets()],
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    assetsDir: 'vite',
  },
};
