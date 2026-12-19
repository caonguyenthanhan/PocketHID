import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const WEB_ROOT = path.resolve(__dirname, '..');
const SRC_DIR = path.join(WEB_ROOT, 'src');
const ALLOWED_TAURI_FILE = path.normalize(path.join(SRC_DIR, 'lib', 'host.ts'));

const ALLOWED_EXTENSIONS = new Set(['.ts', '.tsx', '.css', '.js', '.mjs', '.jsx']);

function walk(dir) {
  const results = [];
  if (!fs.existsSync(dir)) return results;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...walk(full));
    } else if (ALLOWED_EXTENSIONS.has(path.extname(entry.name))) {
      results.push(full);
    }
  }
  return results;
}

const RULES = [
  {
    id: 'no-gray-scale',
    message: 'Use slate-* neutral tokens instead of gray-*.',
    pattern: /\b(?:bg|text|border|ring|divide|fill|stroke|from|via|to|placeholder|outline|decoration|accent|caret)-gray-\d+\b|\bgray-\d+\b/g,
  },
  {
    id: 'no-oversized-radius',
    message: 'Forbidden border radius (rounded-xl / rounded-2xl / rounded-3xl). Use rounded-lg, rounded-md, rounded, or rounded-full.',
    pattern: /\brounded-(?:xl|2xl|3xl)\b/g,
  },
  {
    id: 'no-event-source',
    message: 'Use fetch() + ReadableStream with X-PocketHID-Service-Token instead of EventSource.',
    pattern: /\bEventSource\b/g,
  },
  {
    id: 'no-focus-ring-offset',
    message: 'Do not use focus:ring-offset-* (use focus:outline-none focus:ring-2 focus:ring-blue-500).',
    pattern: /\bfocus:ring-offset-/g,
  },
  {
    id: 'no-focus-visible',
    message: 'Do not use focus-visible: (use focus:outline-none focus:ring-2 focus:ring-blue-500).',
    pattern: /\bfocus-visible:/g,
  },
  {
    id: 'no-disallowed-shadow',
    message: 'Only shadow-sm and shadow-2xl are allowed (no shadow-md/lg/xl).',
    pattern: /\bshadow-(?:md|lg|xl)\b/g,
  },
  {
    id: 'no-tauri-outside-host',
    message: 'Only src/lib/host.ts may import @tauri-apps/*.',
    pattern: /@tauri-apps\//g,
    allowFile: ALLOWED_TAURI_FILE,
  },
];

const files = walk(SRC_DIR);
if (files.length === 0) {
  console.error('Contract check failed: no source files found under src/.');
  process.exit(1);
}

const violations = [];

for (const filePath of files) {
  const normalized = path.normalize(filePath);
  const relPath = path.relative(WEB_ROOT, filePath).replace(/\\/g, '/');
  const content = fs.readFileSync(filePath, 'utf8');
  const lines = content.split(/\r?\n/);

  for (const rule of RULES) {
    if (rule.allowFile && normalized === rule.allowFile) {
      continue;
    }
    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];
      rule.pattern.lastIndex = 0;
      const match = rule.pattern.exec(line);
      if (match) {
        violations.push(
          `[${rule.id}] ${relPath}:${i + 1} -> "${match[0]}" | ${rule.message}`
        );
      }
    }
  }

  // Also ensure focus:outline-none is paired with focus:ring-2 focus:ring-blue-500 on same line or nearby
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].includes('focus:outline-none')) {
      const windowText = lines.slice(i, Math.min(lines.length, i + 4)).join(' ');
      if (!windowText.includes('focus:ring-2') || !windowText.includes('focus:ring-')) {
        violations.push(
          `[focus-ring-required] ${relPath}:${i + 1} -> focus:outline-none must be paired with focus:ring-2 focus:ring-blue-500`
        );
      }
    }
  }
}

// Verify index.html title has no INS Engineering branding or version number
const indexPath = path.join(WEB_ROOT, 'index.html');
if (fs.existsSync(indexPath)) {
  const html = fs.readFileSync(indexPath, 'utf8');
  const titleMatch = html.match(/<title>(.*?)<\/title>/i);
  const title = titleMatch ? titleMatch[1] : '';
  if (/ins\s*engineering/i.test(title)) {
    violations.push(`[no-ins-branding] index.html -> <title> must not contain INS Engineering ("${title}").`);
  }
  if (/v?\d+\.\d+\.\d+/.test(title)) {
    violations.push(`[no-version-in-title] index.html -> <title> must not include version ("${title}").`);
  }
}

if (violations.length > 0) {
  console.error(`Contract check FAILED (${violations.length} violation${violations.length > 1 ? 's' : ''}):`);
  for (const v of violations) {
    console.error('  ' + v);
  }
  process.exit(1);
}

console.log(`Contract check PASSED (${files.length} files scanned, 0 violations).`);
