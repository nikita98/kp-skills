// Shared helpers for the CLI scripts: ffmpeg/ffprobe/Remotion runners without a shell
// (paths may contain spaces and non-latin characters).
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

export const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');

export const die = (msg) => {
  console.error(`ERROR: ${msg}`);
  process.exit(1);
};

const run = (cmd, args, {quiet = true, cwd} = {}) => {
  const r = spawnSync(cmd, args, {
    cwd,
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 256 * 1024 * 1024,
    stdio: quiet ? 'pipe' : 'inherit',
  });
  if (r.error) die(`${path.basename(cmd)} not started: ${r.error.message}`);
  if (r.status !== 0) {
    const tail = (r.stderr ?? '').split('\n').slice(-15).join('\n');
    die(`${path.basename(cmd)} ${args[0] ?? ''} failed (exit ${r.status})${tail ? `:\n${tail}` : ''}`);
  }
  return r;
};

/** Runs ffmpeg, returns stderr (ffmpeg logs there). */
export const ffmpeg = (args) => run('ffmpeg', ['-hide_banner', '-nostats', ...args]).stderr ?? '';

/** Runs ffprobe, returns stdout. */
export const ffprobe = (args) => run('ffprobe', ['-v', 'error', ...args]).stdout ?? '';

/** Runs the project's Remotion CLI with live output. */
export const remotion = (args) => {
  const cli = path.join(ROOT, 'node_modules', '@remotion', 'cli', 'remotion-cli.js');
  if (!fs.existsSync(cli)) die('Remotion is not installed: run npm install');
  run(process.execPath, [cli, ...args], {quiet: false, cwd: ROOT});
};

/** Number of video frames (packets) in a file. */
export const countFrames = (file) =>
  parseInt(ffprobe(['-select_streams', 'v:0', '-count_packets', '-show_entries', 'stream=nb_read_packets', '-of', 'csv=p=0', file]).trim(), 10);

/** Splits argv into positional arguments and --key value / --key=value / --flag options. */
export const parseArgs = (argv, flags = []) => {
  const opts = {};
  const positional = [];
  for (let k = 0; k < argv.length; k++) {
    const m = argv[k].match(/^--([\w-]+)(?:=(.*))?$/);
    if (!m) positional.push(argv[k]);
    else if (m[2] !== undefined) opts[m[1]] = m[2];
    else if (flags.includes(m[1])) opts[m[1]] = true;
    else opts[m[1]] = argv[++k];
  }
  return {opts, positional};
};

export const tmpDirNear = (file, tag) => {
  const dir = path.join(path.dirname(file), `.${tag}-${process.pid}`);
  fs.mkdirSync(dir, {recursive: true});
  return dir;
};
