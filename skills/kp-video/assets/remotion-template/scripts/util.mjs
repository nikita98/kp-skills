// Shared helpers for the CLI scripts: ffmpeg/ffprobe/Remotion runners without a shell
// (paths may contain spaces and non-latin characters).
import {spawnSync} from 'node:child_process';
import crypto from 'node:crypto';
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

// Ctrl+C on Windows (STATUS_CONTROL_C_EXIT): the user stopped the render, do not start it again.
const STOPPED = [130, 3221225786];

const remotionStatus = (args) => {
  const cli = path.join(ROOT, 'node_modules', '@remotion', 'cli', 'remotion-cli.js');
  if (!fs.existsSync(cli)) die('Remotion is not installed: python <skill>/scripts/shared.py remotion <project>/remotion');
  const r = spawnSync(process.execPath, [cli, ...args], {cwd: ROOT, windowsHide: true, stdio: 'inherit'});
  if (r.error) die(`Remotion not started: ${r.error.message}`);
  if (r.signal || STOPPED.includes(r.status)) die('render stopped');
  return r.status;
};

/**
 * Runs the project's Remotion CLI with live output, on the GPU (--gl=angle) unless gl is 'default'.
 * Failed with angle (no GPU or driver, or the known angle memory leak on long renders,
 * https://www.remotion.dev/docs/gl-options) - runs once more in Chrome's default mode.
 * Returns the mode that worked: 'angle' | 'default', or the caller's own --gl.
 */
export const remotion = (args, {gl = 'angle'} = {}) => {
  const own = args.findIndex((a) => a === '--gl' || a.startsWith('--gl='));
  if (own >= 0) gl = args[own] === '--gl' ? args[own + 1] : args[own].slice(5);
  else if (gl === 'angle') {
    if (remotionStatus([...args, '--gl=angle']) === 0) return 'angle';
    console.log('NOTE: the render with the GPU (--gl=angle) failed, trying once more without it.');
    gl = 'default';
  }
  const status = remotionStatus(own >= 0 || gl === 'default' ? args : [...args, `--gl=${gl}`]);
  if (status !== 0) die(`remotion ${args[0]} failed (exit ${status})`);
  return gl;
};

// The last full render of every composition: patch.mjs draws its pieces in the same mode, so no seam is visible,
// and refuses to patch when the timeline is no longer the one of that render.
const MODES = path.join(ROOT, '.render-modes.json');
const readModes = () => {
  try {
    return JSON.parse(fs.readFileSync(MODES, 'utf8'));
  } catch {
    return {};
  }
};
const compKey = (comp) => comp.replace(/_/g, '-');
/** {gl, timeline} of the last full render; no record - unknown. */
export const renderRecord = (comp) => readModes()[compKey(comp)] ?? {};
export const saveRenderRecord = (comp, gl) =>
  fs.writeFileSync(MODES, JSON.stringify({...readModes(), [compKey(comp)]: {gl, timeline: timelineHash(comp)}}, null, 1) + '\n');

const readPublic = (...rel) => {
  try {
    return JSON.parse(fs.readFileSync(path.join(ROOT, 'public', ...rel), 'utf8').replace(/^\uFEFF/, ''));
  } catch {
    return null;
  }
};
export const registryEntry = (comp) =>
  JSON.parse(fs.readFileSync(path.join(ROOT, 'videos.json'), 'utf8').replace(/^\uFEFF/, '')).find((v) => compKey(v.id) === compKey(comp));

/** Everything that changes the whole video at once: scene times, words, captions, brand. A patch of one scene cannot carry it. */
export const timelineHash = (comp) => {
  const entry = registryEntry(comp);
  if (!entry) return null;
  const sb = readPublic(entry.id, 'storyboard', 'storyboard.json') ?? {};
  const {synced_from, ...brand} = readPublic('_brand', 'brand.json') ?? {};
  const all = [sb.fps, (sb.scenes ?? []).map((s) => [s.id, s.start, s.end]), readPublic(entry.id, 'audio', 'words.json')?.words,
    readPublic(entry.id, 'audio', 'captions.json'), brand, entry.kit];
  return crypto.createHash('sha256').update(JSON.stringify(all)).digest('hex').slice(0, 16);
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
    else opts[m[1]] = opts[m[1]] === undefined ? argv[++k] : `${opts[m[1]]},${argv[++k]}`; // --scene a --scene b
  }
  return {opts, positional};
};

export const tmpDirNear = (file, tag) => {
  const dir = path.join(path.dirname(file), `.${tag}-${process.pid}`);
  fs.mkdirSync(dir, {recursive: true});
  return dir;
};
