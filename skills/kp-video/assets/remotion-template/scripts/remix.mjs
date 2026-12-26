#!/usr/bin/env node
// Rebuilds only the sound of a rendered video: music, sfx, voice volumes from storyboard.json.
// Remotion renders the audio track alone with the audioOnly prop (no scenes, avatar, captions),
// then loudnorm.mjs puts it onto the existing picture (video copied without re-encoding).
//
//   node scripts/remix.mjs <composition-id> <video.mp4> <output.mp4>
//
// Before: edit storyboard.json (music, sfx, volumes) or brand kit sounds, then sync.
// The picture must come from the same composition (same duration); any render or final works.
import {spawnSync} from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {ROOT, countFrames, die, ffprobe, remotion, tmpDirNear} from './util.mjs';

const [comp, videoArg, outArg] = process.argv.slice(2);
const video = path.resolve(videoArg);
const output = path.resolve(outArg);
if (!fs.existsSync(video)) die(`not found: ${video}`);
if (video === output) die('output must differ from the input video');

const t0 = Date.now();
const tmp = tmpDirNear(output, 'remix');
process.on('exit', () => fs.rmSync(tmp, {recursive: true, force: true}));

const wav = path.join(tmp, 'audio.wav');
// audioOnly: scenes, avatar and captions are not mounted, only sound components run.
remotion(['render', comp, wav, '--codec=wav', '--props={"audioOnly":true}', '--concurrency=4', '--log=warn']);

const vDur = parseFloat(ffprobe(['-select_streams', 'v:0', '-show_entries', 'format=duration', '-of', 'csv=p=0', video]));
const aDur = parseFloat(ffprobe(['-show_entries', 'format=duration', '-of', 'csv=p=0', wav]));
if (Math.abs(vDur - aDur) > 0.1) {
  die(`durations differ: video ${vDur.toFixed(2)} s, new audio ${aDur.toFixed(2)} s - the timeline changed, use a full render`);
}

const r = spawnSync(process.execPath, [path.join(ROOT, 'scripts', 'loudnorm.mjs'), video, output, '--audio', wav], {stdio: 'inherit', windowsHide: true});
if (r.status !== 0 && r.status !== 2) die('loudnorm failed');
if (countFrames(output) !== countFrames(video)) die('frame count changed - check the output');
console.log(`Remix done in ${((Date.now() - t0) / 1000).toFixed(1)} s`);
if (r.status === 2) process.exitCode = 2;
