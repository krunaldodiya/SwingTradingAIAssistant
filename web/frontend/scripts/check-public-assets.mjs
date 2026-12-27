import { readdirSync, readFileSync, statSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const scriptDir = dirname(fileURLToPath(import.meta.url));
const distDir = resolve(scriptDir, '..', 'dist');
const manifestPath = join(distDir, '.vite', 'manifest.json');

const protectedMarkers = [
  'NORTHSTAR',
  'CANOPYLAB',
  'SILVERTRAIL',
  'KINETICORE',
  'MONSOONFIN',
  'AGRIWAVE',
  'URBANGRID',
  'ORBITPHARM',
  'RIVERSTEEL',
  'BLUEHARBOR',
  'SUNPEAK',
  'GREENLOOM',
  'IRONVALE',
  'METROFAB',
  'LUMENPORT',
  'INE000',
  'fixture.invalid',
  'storage_root_sha256',
  'SwingTradingAIAssistantData',
  'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa',
  'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb',
  'cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc',
  'dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd',
  'eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee',
];

function walk(directory) {
  return readdirSync(directory).flatMap((name) => {
    const path = join(directory, name);
    return statSync(path).isDirectory() ? walk(path) : [path];
  });
}

const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
const entry = manifest['src/main.tsx'];
if (!entry || typeof entry.file !== 'string') {
  throw new Error('Vite manifest is missing the src/main.tsx entry');
}
for (const asset of [entry.file, ...(entry.css ?? []), ...(entry.assets ?? [])]) {
  const path = join(distDir, asset);
  if (!statSync(path).isFile()) {
    throw new Error(`Manifest asset is missing: ${asset}`);
  }
}

const files = walk(distDir);
const sourceMaps = files.filter((path) => path.endsWith('.map'));
if (sourceMaps.length > 0) {
  throw new Error(`Public build contains source maps: ${sourceMaps.join(', ')}`);
}

const textExtensions = /\.(?:js|mjs|css|html|json|svg|txt)$/i;
let inspected = 0;
for (const path of files) {
  if (!textExtensions.test(path)) {
    continue;
  }
  inspected += 1;
  const content = readFileSync(path, 'utf8');
  for (const marker of protectedMarkers) {
    if (content.includes(marker)) {
      throw new Error(
        `Public build asset ${relative(distDir, path)} contains protected marker ${marker}`,
      );
    }
  }
}

console.log(`Public asset audit passed: ${inspected} text assets, no retained fixture content.`);
