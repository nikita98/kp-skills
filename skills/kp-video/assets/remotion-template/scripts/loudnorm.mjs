#!/usr/bin/env node
// Two-pass loudness normalization of a rendered video (ffmpeg loudnorm, EBU R128).
// Video is copied without re-encoding, audio -> AAC 48 kHz.
//
//   node scripts/loudnorm.mjs <input.mp4> <output.mp4> [--i -14] [--tp -1] [--lra 11] [--bitrate 192k] [--audio <file>]
//
// --audio <file>: take the sound from this file instead of <input> (video still comes from <input>);
// used by remix.mjs to put a new mix onto an already rendered picture.
//
// Paths may contain spaces and non-latin characters (arguments are passed without a shell).
// Prints the measurement, the normalization type and the result of a check pass.
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const die = (msg) => {
  console.error(`ERROR: ${msg}`);
  process.exit(1);
};

const opts = {i: '-14', tp: '-1', lra: '11', bitrate: '192k', audio: null};
const positional = [];
const argv = process.argv.slice(2);
for (let k = 0; k < argv.length; k++) {
  const a = argv[k];
  const m = a.match(/^--(i|tp|lra|bitrate|audio)(?:=(.*))?$/);
  if (m) opts[m[1]] = m[2] ?? argv[++k];
  else if (a === '-h' || a === '--help') {
    console.log('Usage: node scripts/loudnorm.mjs <input.mp4> <output.mp4> [--i -14] [--tp -1] [--lra 11] [--bitrate 192k] [--audio <file>]');
    process.exit(0);
  } else positional.push(a);
}
if (positional.length !== 2) die('need <input> and <output>; see --help');
const [input, output] = positional.map((p) => path.resolve(p));
if (!fs.existsSync(input)) die(`not found: ${input}`);
if (input === output) die('output must differ from input');
const audioSrc = opts.audio ? path.resolve(opts.audio) : input;
if (!fs.existsSync(audioSrc)) die(`not found: ${audioSrc}`);

const ffmpeg = (args) => {
  const r = spawnSync('ffmpeg', ['-hide_banner', '-nostats', ...args], {
    encoding: 'utf8',
    windowsHide: true,
    maxBuffer: 64 * 1024 * 1024,
  });
  if (r.error) die(`ffmpeg not started: ${r.error.message}`);
  if (r.status !== 0) die(`ffmpeg failed:\n${(r.stderr ?? '').split('\n').slice(-15).join('\n')}`);
  return r.stderr ?? '';
};

const lastJson = (text) => {
  const a = text.lastIndexOf('{');
  const b = text.lastIndexOf('}');
  if (a < 0 || b < a) die('loudnorm JSON not found in ffmpeg output');
  return JSON.parse(text.slice(a, b + 1));
};

const target = `I=${opts.i}:TP=${opts.tp}:LRA=${opts.lra}`;

// Pass 1: measure.
const m = lastJson(ffmpeg(['-i', audioSrc, '-vn', '-af', `loudnorm=${target}:print_format=json`, '-f', 'null', '-']));
console.log(`Input:  I ${m.input_i} LUFS, TP ${m.input_tp} dBTP, LRA ${m.input_lra} LU`);

// Pass 2: apply with measured values.
const filter =
  `loudnorm=${target}:measured_I=${m.input_i}:measured_TP=${m.input_tp}:measured_LRA=${m.input_lra}` +
  `:measured_thresh=${m.input_thresh}:offset=${m.target_offset}:linear=true:print_format=json`;
fs.mkdirSync(path.dirname(output), {recursive: true});
const p2 = lastJson(
  ffmpeg([
    '-y', '-i', input,
    ...(opts.audio ? ['-i', audioSrc, '-map', '0:v', '-map', '1:a'] : ['-map', '0:v?', '-map', '0:a']),
    '-c:v', 'copy',
    '-af', filter,
    '-ar', '48000',
    '-c:a', 'aac', '-b:a', opts.bitrate,
    '-movflags', '+faststart',
    output,
  ]),
);
console.log(`Mode:   ${p2.normalization_type} (linear = whole track gain, dynamic = compressor-like)`);

// Check pass: measure the result.
const c = lastJson(ffmpeg(['-i', output, '-vn', '-af', `loudnorm=${target}:print_format=json`, '-f', 'null', '-']));
console.log(`Output: I ${c.input_i} LUFS, TP ${c.input_tp} dBTP, LRA ${c.input_lra} LU`);
console.log(`Saved:  ${output}`);
const okI = Math.abs(parseFloat(c.input_i) - parseFloat(opts.i)) <= 1;
const okTp = parseFloat(c.input_tp) <= parseFloat(opts.tp) + 0.1;
if (!okI || !okTp) {
  console.log(`WARNING: target I ${opts.i} ±1 LUFS, TP <= ${opts.tp} dBTP not reached - check the mix.`);
  process.exitCode = 2;
}
