#!/usr/bin/env node
// Rebuilds only the sound of a rendered video: music, sfx, voice volumes from storyboard.json.
// Remotion renders the audio track alone with the audioOnly prop (no scenes, avatar, captions),
// then loudnorm.mjs puts it onto the existing picture (video copied without re-encoding).
//
//   node scripts/remix.mjs <composition-id> <video.mp4> <output.mp4> [--i -14] [--tp -1] [--concurrency 4]
//
// Before: edit storyboard.json (music, sfx, volumes) or brand kit sounds, then `npm run sync`.
// The picture must come from the same composition (same duration); any render or final works.
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {countFrames, die, ffprobe, parseArgs, remotion, tmpDirNear} from './util.mjs';

const {opts, positional} = parseArgs(process.argv.slice(2), ['help']);
if (opts.help || positional.length !== 3) {
  console.log('Usage: node scripts/remix.mjs <composition-id> <video.mp4> <output.mp4> [--i -14] [--tp -1] [--concurrency 4]');
  process.exit(opts.help ? 0 : 1);
}
const [comp, videoArg, outArg] = positional;
const video = path.resolve(videoArg);
const output = path.resolve(outArg);
if (!fs.existsSync(video)) die(`not found: ${video}`);
if (video === output) die('output must differ from the input video');

const t0 = Date.now();
const tmp = tmpDirNear(output, 'remix');
process.on('exit', () => fs.rmSync(tmp, {recursive: true, force: true}));

const wav = path.join(tmp, 'audio.wav');
// audioOnly: scenes, avatar and captions are not mounted, only sound components run.
remotion(['render', comp, wav, '--codec=wav', '--props={"audioOnly":true}', `--concurrency=${opts.concurrency ?? 4}`, '--log=warn']);

const vDur = parseFloat(ffprobe(['-select_streams', 'v:0', '-show_entries', 'format=duration', '-of', 'csv=p=0', video]));
const aDur = parseFloat(ffprobe(['-show_entries', 'format=duration', '-of', 'csv=p=0', wav]));
if (Math.abs(vDur - aDur) > 0.1) {
  die(`durations differ: video ${vDur.toFixed(2)} s, new audio ${aDur.toFixed(2)} s - the timeline changed, use a full render`);
}

const loud = path.join(path.dirname(fileURLToPath(import.meta.url)), 'loudnorm.mjs');
const extra = [];
if (opts.i) extra.push('--i', opts.i);
if (opts.tp) extra.push('--tp', opts.tp);
const r = spawnSync(process.execPath, [loud, video, output, '--audio', wav, ...extra], {stdio: 'inherit', windowsHide: true});
if (r.status !== 0 && r.status !== 2) die('loudnorm failed');
if (countFrames(output) !== countFrames(video)) die('frame count changed - check the output');
console.log(`Remix done in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
if (r.status === 2) process.exitCode = 2;
