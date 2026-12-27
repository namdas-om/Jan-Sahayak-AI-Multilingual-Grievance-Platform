import { spawn, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const rootDir = path.resolve(__dirname, '..');
const frontendDir = path.join(rootDir, 'frontend');
const backendDir = path.join(rootDir, 'backend');
const viteBin = path.join(frontendDir, 'node_modules', 'vite', 'bin', 'vite.js');

const backendPort = process.env.BACKEND_PORT || '8001';
const frontendPort = process.env.FRONTEND_PORT || '5173';
const isWindows = process.platform === 'win32';

function findPython() {
  const candidates = isWindows
    ? [
        path.join(backendDir, '.venv', 'Scripts', 'python.exe'),
        path.join(backendDir, 'venv', 'Scripts', 'python.exe'),
        path.join(rootDir, '.venv', 'Scripts', 'python.exe'),
        path.join(rootDir, 'venv', 'Scripts', 'python.exe'),
        'python',
        'py',
        'python3',
      ]
    : [
        path.join(backendDir, '.venv', 'bin', 'python'),
        path.join(backendDir, 'venv', 'bin', 'python'),
        path.join(rootDir, '.venv', 'bin', 'python'),
        path.join(rootDir, 'venv', 'bin', 'python'),
        'python3',
        'python',
      ];

  for (const candidate of candidates) {
    if (path.isAbsolute(candidate) && !existsSync(candidate)) continue;
    const probe = spawnSync(candidate, ['--version'], { stdio: 'ignore' });
    if (probe.status === 0) return candidate;
  }

  return null;
}

function prefixStream(stream, label, target) {
  let buffer = '';
  stream.on('data', (chunk) => {
    buffer += chunk.toString();
    const lines = buffer.split(/\r?\n/);
    buffer = lines.pop() ?? '';
    for (const line of lines) {
      target.write(`[${label}] ${line}\n`);
    }
  });
  stream.on('end', () => {
    if (buffer.length > 0) {
      target.write(`[${label}] ${buffer}\n`);
    }
  });
}

function killTree(child) {
  if (!child || child.exitCode !== null || child.killed) return;
  if (isWindows && child.pid) {
    spawnSync('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' });
  } else {
    try {
      child.kill('SIGTERM');
    } catch {
      // Ignore already exited processes
    }
  }
}

if (!existsSync(viteBin)) {
  console.error('Frontend dependencies are missing. Run "npm --prefix frontend install" first.');
  process.exit(1);
}

const pythonCmd = findPython();
if (!pythonCmd) {
  console.error('Python 3 was not found on PATH. Install Python 3.10+ to start the backend.');
  process.exit(1);
}

const pythonPath = process.env.PYTHONPATH
  ? `${backendDir}${path.delimiter}${process.env.PYTHONPATH}`
  : backendDir;

console.log('\nStarting JanSahayak AI locally...');
console.log(`  Frontend:     http://localhost:${frontendPort}`);
console.log(`  Backend API:  http://127.0.0.1:${backendPort}`);
console.log(`  Swagger Docs: http://127.0.0.1:${backendPort}/docs\n`);

const backend = spawn(
  pythonCmd,
  ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', backendPort, '--reload', '--reload-dir', backendDir],
  {
    cwd: rootDir,
    env: {
      ...process.env,
      PYTHONPATH: pythonPath,
      PYTHONUNBUFFERED: '1',
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  }
);

const frontend = spawn(
  process.execPath,
  [viteBin, '--port', frontendPort, '--strictPort'],
  {
    cwd: frontendDir,
    env: process.env,
    stdio: ['ignore', 'pipe', 'pipe'],
  }
);

prefixStream(backend.stdout, 'backend', process.stdout);
prefixStream(backend.stderr, 'backend', process.stderr);
prefixStream(frontend.stdout, 'frontend', process.stdout);
prefixStream(frontend.stderr, 'frontend', process.stderr);

let shuttingDown = false;
function shutdown(code = 0) {
  if (shuttingDown) return;
  shuttingDown = true;
  killTree(frontend);
  killTree(backend);
  process.exit(code);
}

process.on('SIGINT', () => shutdown(0));
process.on('SIGTERM', () => shutdown(0));

backend.on('exit', (code) => {
  if (!shuttingDown) {
    console.error(`[backend] exited with code ${code ?? 1}`);
    shutdown(code ?? 1);
  }
});

frontend.on('exit', (code) => {
  if (!shuttingDown) {
    console.error(`[frontend] exited with code ${code ?? 1}`);
    shutdown(code ?? 1);
  }
});

backend.on('error', (err) => {
  console.error(`[backend] failed to start: ${err.message}`);
  shutdown(1);
});

frontend.on('error', (err) => {
  console.error(`[frontend] failed to start: ${err.message}`);
  shutdown(1);
});
